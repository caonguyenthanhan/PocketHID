"""True In-Place Live-Type Diff Engine for PocketHID Desktop Companion (v2.3.0).

Computes minimal Unicode NFC longest-common-prefix (LCP) backspace + insert diffs
so partial speech recognition hypotheses can be typed directly at the user's
blinking cursor and seamlessly revised or committed in place — with strict
foreground-window (HWND) and maximum-backspace safety guards.
"""

from __future__ import annotations

import hashlib
import re
import threading
from typing import Callable
import unicodedata

from pockethid_desktop.win32_system import (
    get_foreground_edit_tail_digest,
    get_foreground_focus_token,
    get_foreground_region_token,
    get_foreground_window_hwnd,
)

MAX_LIVE_BACKSPACES: int = 120
MAX_LIVE_PARTIAL_CHARS: int = 500

RegionToken = tuple[int, int, int, int, int, int, int, int]
TailDigestFn = Callable[[int, int, int, int], str | None]


def _utf16_len(text: str) -> int:
    """Return UTF-16 code-unit length matching Win32 ``EM_GETSEL`` offsets."""
    return len(text.encode("utf-16-le")) // 2


def _tail_digest(text: str) -> str:
    """Return SHA-256 hex digest of NFC text without retaining plaintext."""
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()

_NEWLINES_RE = re.compile(r"[\r\n]+")

_STATUS_PLACEHOLDER_PREFIXES: tuple[str, ...] = (
    "🔒",
    "⏳",
    "⏹",
    "🎙",
    "⚡",
    "📱",
    "⚠",
    "🛑",
    "✓",
    "❌",
    "ĐT:",
)

_STATUS_PLACEHOLDER_SUBSTRINGS: tuple[str, ...] = (
    "đang thu âm (khóa",
    "đang thu lệnh agent (khóa",
    "streaming mic (lock",
    "streaming agent (locked",
)


def is_status_placeholder(text: str) -> bool:
    """Return True if ``text`` is a UI status indicator rather than spoken dictation.

    Prevents lock-screen or processing banner strings (such as
    ``"🔒 Đang thu âm (khóa màn hình)..."`` sent by Android v2.0–v2.3.0) from
    ever being live-typed into the user's active document.
    """
    if not isinstance(text, str):
        return True
    clean = unicodedata.normalize("NFC", text).strip()
    if not clean:
        return True
    if clean.startswith(_STATUS_PLACEHOLDER_PREFIXES):
        return True
    lower = clean.lower()
    return any(marker in lower for marker in _STATUS_PLACEHOLDER_SUBSTRINGS)


def compute_lcp_diff(old: str, new: str) -> tuple[int, str]:
    """Return ``(backspaces, insert_text)`` to transform ``old`` into ``new``.

    Both strings are normalized to Unicode ``NFC`` so precomposed Vietnamese
    diacritics count as exactly 1 codepoint = 1 Backspace keystroke.
    """
    old_nfc = unicodedata.normalize("NFC", old or "")
    new_nfc = unicodedata.normalize("NFC", new or "")
    limit = min(len(old_nfc), len(new_nfc))
    lcp = 0
    while lcp < limit and old_nfc[lcp] == new_nfc[lcp]:
        lcp += 1
    return len(old_nfc) - lcp, new_nfc[lcp:]


class InPlaceLiveTyper:
    """Thread-safe state machine planning minimal live-typing diffs at the cursor."""

    def __init__(
        self,
        *,
        get_hwnd: Callable[[], int] = get_foreground_window_hwnd,
        get_focus_token: Callable[[], tuple[int, int, int, int]] | None = None,
        get_region_token: Callable[[], RegionToken] | None = None,
        get_tail_digest: TailDigestFn | None = None,
        require_region_proof: bool = False,
        max_backspaces: int = MAX_LIVE_BACKSPACES,
    ) -> None:
        self._lock = threading.Lock()
        self._get_hwnd = get_hwnd
        self._get_focus_token = (
            get_focus_token
            if get_focus_token is not None
            else (get_foreground_focus_token if get_hwnd is get_foreground_window_hwnd else None)
        )
        self._get_region_token = (
            get_region_token
            if get_region_token is not None
            else (
                get_foreground_region_token
                if (get_focus_token is None and get_hwnd is get_foreground_window_hwnd)
                else None
            )
        )
        self._get_tail_digest: TailDigestFn | None = (
            get_tail_digest
            if get_tail_digest is not None
            else (
                get_foreground_edit_tail_digest
                if (get_focus_token is None and get_hwnd is get_foreground_window_hwnd)
                else None
            )
        )
        self._require_region_proof = bool(require_region_proof)
        self._max_backspaces = max(0, int(max_backspaces))
        self._active_text: str = ""
        self._active_hwnd: int = 0
        self._active_focus_hwnd: int = 0
        self._active_caret_hwnd: int = 0
        self._active_caret_top: int | None = None
        self._active_caret_left: int | None = None
        self._active_caret_right: int | None = None
        self._active_has_region: bool = False
        self._expected_sel: int | None = None
        self._post_inject_verified: bool = False
        self._committed_prefix: str = ""
        self._session_blocked_reason: str = ""
        self.last_commit_skipped_reason: str = ""

    @property
    def session_blocked_reason(self) -> str:
        """Non-empty if this live-type session latched shut due to target drift/loss."""
        with self._lock:
            return self._session_blocked_reason

    @property
    def active_focus_token(self) -> tuple[int, int, int, int]:
        """Return the active ``(top_hwnd, focus_hwnd, caret_hwnd, caret_top)`` binding."""
        with self._lock:
            return (
                self._active_hwnd,
                self._active_focus_hwnd,
                self._active_caret_hwnd,
                self._active_caret_top or 0,
            )

    @property
    def active_region_snapshot(self) -> dict[str, int | bool | str | None]:
        """Return exact ownership + digest snapshot for stale-partial guards after early ``idle``."""
        with self._lock:
            return {
                "has_region": self._active_has_region,
                "hwnd": self._active_hwnd,
                "focus_hwnd": self._active_focus_hwnd,
                "caret_hwnd": self._active_caret_hwnd,
                "caret_top": self._active_caret_top,
                "caret_left": self._active_caret_left,
                "caret_right": self._active_caret_right,
                "expected_sel": self._expected_sel,
                "post_verified": self._post_inject_verified,
                "text_digest": _tail_digest(self._active_text) if self._active_text else "",
                "text_u16_len": _utf16_len(self._active_text) if self._active_text else 0,
            }

    @property
    def active_text(self) -> str:
        """Exact NFC text currently live-typed at the active cursor."""
        with self._lock:
            return self._active_text

    @property
    def has_active_text(self) -> bool:
        """Return ``True`` if there is uncommitted live-typed text at the cursor."""
        with self._lock:
            return bool(self._active_text)

    @staticmethod
    def _has_valid_region_proof(reg: RegionToken) -> bool:
        top_hwnd, _focus_hwnd, caret_hwnd, _ctop, _cleft, _cright, sel_start, sel_end = reg
        return top_hwnd != 0 and caret_hwnd != 0 and sel_start >= 0 and sel_end >= 0

    def _resolve_hwnd(self, hwnd: int | None) -> int:
        if hwnd is not None:
            return int(hwnd)
        try:
            return int(self._get_hwnd() or 0)
        except Exception:
            return 0

    def _resolve_focus_token(self, hwnd: int | None) -> tuple[int, int, int, int]:
        if hwnd is not None:
            return (int(hwnd), 0, 0, 0)
        if self._get_focus_token is not None:
            try:
                tok = self._get_focus_token()
                if isinstance(tok, tuple) and len(tok) >= 4:
                    return (int(tok[0]), int(tok[1]), int(tok[2]), int(tok[3]))
            except Exception:
                pass
        return (self._resolve_hwnd(hwnd), 0, 0, 0)

    def _resolve_region_token(self, hwnd: int | None) -> RegionToken:
        if hwnd is not None:
            return (int(hwnd), 0, 0, 0, 0, 0, -1, -1)
        if self._get_region_token is not None:
            try:
                reg = self._get_region_token()
                if isinstance(reg, tuple) and len(reg) >= 8:
                    return tuple(int(v) for v in reg[:8])  # type: ignore[return-value]
            except Exception:
                pass
        h, f, c, top = self._resolve_focus_token(hwnd)
        return (h, f, c, top, 0, 0, -1, -1)

    def _clear_active_locked(self) -> None:
        self._active_text = ""
        self._active_hwnd = 0
        self._active_focus_hwnd = 0
        self._active_caret_hwnd = 0
        self._active_caret_top = None
        self._active_caret_left = None
        self._active_caret_right = None
        self._active_has_region = False
        self._expected_sel = None
        self._post_inject_verified = False
        self._committed_prefix = ""

    def _focus_drifted_locked(self, cur_hwnd: int, cur_focus: int, cur_caret: int, cur_top: int) -> bool:
        if not self._active_text:
            return False
        if self._active_hwnd != 0 and cur_hwnd != self._active_hwnd:
            return True
        if self._active_focus_hwnd != 0 and (cur_focus == 0 or cur_focus != self._active_focus_hwnd):
            return True
        if self._active_caret_hwnd != 0 and (cur_caret == 0 or cur_caret != self._active_caret_hwnd):
            return True
        # Caret jumped vertically (different line in same control) while live partial has no newline
        if (
            self._active_caret_hwnd != 0
            and cur_caret == self._active_caret_hwnd
            and self._active_caret_top is not None
            and cur_top != self._active_caret_top
            and "\n" not in self._active_text
        ):
            return True
        return False

    @staticmethod
    def region_drift_reason_for_snapshot(
        snapshot: dict[str, int | bool | str | None] | None,
        reg: RegionToken,
        *,
        active_text: str = "",
        get_tail_digest: TailDigestFn | None = None,
    ) -> str:
        """Return drift reason if ``reg`` or tail digest no longer proves ownership."""
        if not snapshot or not snapshot.get("has_region"):
            return ""
        cur_hwnd, cur_focus, cur_caret, cur_top, cur_left, cur_right, sel_start, sel_end = reg
        b_hwnd = int(snapshot.get("hwnd") or 0)
        b_focus = int(snapshot.get("focus_hwnd") or 0)
        b_caret = int(snapshot.get("caret_hwnd") or 0)
        b_top = snapshot.get("caret_top")
        b_left = snapshot.get("caret_left")
        b_right = snapshot.get("caret_right")
        expected_sel = snapshot.get("expected_sel")
        post_verified = bool(snapshot.get("post_verified"))

        if b_hwnd != 0 and cur_hwnd != b_hwnd:
            return "window_switched"
        if b_focus != 0 and (cur_focus == 0 or cur_focus != b_focus):
            return "focus_changed"
        if b_caret != 0 and (cur_caret == 0 or cur_caret != b_caret):
            return "focus_changed"
        if b_top is not None and cur_top != int(b_top) and "\n" not in active_text:
            return "focus_changed"
        if sel_start < 0 or sel_end < 0:
            return "region_unverified"
        if sel_start != sel_end:
            return "selection_changed"
        if expected_sel is not None and sel_start != int(expected_sel):
            return "external_edit" if sel_start > int(expected_sel) else "caret_moved"
        if post_verified and "\n" not in active_text:
            if b_left is not None and cur_left != int(b_left):
                return "caret_moved"
            if b_right is not None and cur_right != int(b_right):
                return "caret_moved"
        expected_digest = str(snapshot.get("text_digest") or "")
        u16_len = int(snapshot.get("text_u16_len") or 0)
        if not expected_digest and active_text:
            expected_digest = _tail_digest(active_text)
            u16_len = _utf16_len(active_text)
        if expected_digest and u16_len > 0:
            if get_tail_digest is None:
                return "content_unverified"
            try:
                actual_digest = get_tail_digest(cur_hwnd, cur_focus, sel_start, u16_len)
            except Exception:
                actual_digest = None
            if not actual_digest:
                return "content_unverified"
            if actual_digest != expected_digest:
                return "external_edit"
        return ""

    def _region_drift_reason_locked(self, reg: RegionToken) -> str:
        if not self._active_text:
            return ""
        cur_hwnd, cur_focus, cur_caret, cur_top, cur_left, cur_right, sel_start, sel_end = reg
        if self._focus_drifted_locked(cur_hwnd, cur_focus, cur_caret, cur_top):
            return (
                "window_switched"
                if (self._active_hwnd != 0 and cur_hwnd != self._active_hwnd)
                else "focus_changed"
            )
        if self._active_has_region:
            if sel_start < 0 or sel_end < 0:
                return "region_unverified"
            if sel_start != sel_end:
                return "selection_changed"
            if self._expected_sel is not None and sel_start != self._expected_sel:
                return "external_edit" if sel_start > self._expected_sel else "caret_moved"
            if self._post_inject_verified and "\n" not in self._active_text:
                if self._active_caret_left is not None and cur_left != self._active_caret_left:
                    return "caret_moved"
                if self._active_caret_right is not None and cur_right != self._active_caret_right:
                    return "caret_moved"
            if self._require_region_proof or self._get_tail_digest is not None:
                if self._get_tail_digest is None:
                    return "content_unverified"
                try:
                    actual_digest = self._get_tail_digest(
                        cur_hwnd,
                        cur_focus,
                        sel_start,
                        _utf16_len(self._active_text),
                    )
                except Exception:
                    actual_digest = None
                if not actual_digest:
                    return "content_unverified"
                if actual_digest != _tail_digest(self._active_text):
                    return "external_edit"
        elif self._require_region_proof:
            return "region_unverified"
        return ""

    def record_post_inject(self, *, hwnd: int | None = None) -> None:
        """Capture post-injection caret coordinates and verify tail digest after inject."""
        reg = self._resolve_region_token(hwnd)
        cur_hwnd, cur_focus, cur_caret, cur_top, cur_left, cur_right, sel_start, sel_end = reg
        with self._lock:
            if not self._active_text or not self._active_has_region:
                return
            if self._active_hwnd != 0 and cur_hwnd != self._active_hwnd:
                self._clear_active_locked()
                self._session_blocked_reason = "window_switched"
                self.last_commit_skipped_reason = "window_switched"
                return
            if self._active_focus_hwnd != 0 and cur_focus != self._active_focus_hwnd:
                self._clear_active_locked()
                self._session_blocked_reason = "focus_changed"
                self.last_commit_skipped_reason = "focus_changed"
                return
            if self._active_caret_hwnd != 0 and cur_caret != self._active_caret_hwnd:
                self._clear_active_locked()
                self._session_blocked_reason = "focus_changed"
                self.last_commit_skipped_reason = "focus_changed"
                return
            if (
                sel_start >= 0
                and sel_end >= 0
                and sel_start == sel_end
                and self._expected_sel is not None
                and sel_start == self._expected_sel
            ):
                if self._get_tail_digest is not None:
                    try:
                        actual_digest = self._get_tail_digest(
                            cur_hwnd,
                            cur_focus,
                            sel_start,
                            _utf16_len(self._active_text),
                        )
                    except Exception:
                        actual_digest = None
                    if actual_digest is not None and actual_digest != _tail_digest(self._active_text):
                        self._clear_active_locked()
                        self._session_blocked_reason = "external_edit"
                        self.last_commit_skipped_reason = "external_edit"
                        return
                self._active_caret_top = cur_top
                self._active_caret_left = cur_left
                self._active_caret_right = cur_right
                self._post_inject_verified = True

    def plan_partial(
        self,
        partial_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan an incremental live-type revision for a partial STT hypothesis.

        Returns ``(backspaces, insert_text)`` to send via ``replace_text()``.
        Never backspaces into a newly focused window, different input field,
        moved caret (vertical or horizontal), active selection, or unverifiable
        editor region when ``require_region_proof`` is enabled.
        """
        raw = "" if partial_text is None else str(partial_text)
        nfc = unicodedata.normalize("NFC", raw)
        collapsed = _NEWLINES_RE.sub(" ", nfc)
        reg = self._resolve_region_token(hwnd)
        cur_hwnd, cur_focus, cur_caret, cur_top, _cur_left, _cur_right, sel_start, sel_end = reg

        with self._lock:
            # Session latch: once target drifted/lost in this session, block ALL
            # further partials and final commit until reset() starts a new session.
            if self._session_blocked_reason:
                self.last_commit_skipped_reason = self._session_blocked_reason
                return 0, ""

            if not self._active_text:
                if self._require_region_proof and hwnd is None:
                    if not self._has_valid_region_proof(reg):
                        # Nothing was written to editor: keep Pill Live Caption working
                        # and leave the session unblocked so final inserts ONCE safely.
                        self.last_commit_skipped_reason = "region_unverified"
                        return 0, ""
                    if sel_start != sel_end:
                        self.last_commit_skipped_reason = "selection_changed"
                        return 0, ""
                    if self._get_tail_digest is None:
                        self.last_commit_skipped_reason = "content_unverified"
                        return 0, ""
                    try:
                        cap_digest = self._get_tail_digest(cur_hwnd, cur_focus, sel_start, 0)
                    except Exception:
                        cap_digest = None
                    if cap_digest is None:
                        self.last_commit_skipped_reason = "content_unverified"
                        return 0, ""
            else:
                drift = self._region_drift_reason_locked(reg)
                if drift:
                    self._clear_active_locked()
                    self._session_blocked_reason = drift
                    self.last_commit_skipped_reason = drift
                    return 0, ""

            clean_new = collapsed.lstrip()
            if len(clean_new) > MAX_LIVE_PARTIAL_CHARS:
                clean_new = clean_new[:MAX_LIVE_PARTIAL_CHARS]

            old_nfc = unicodedata.normalize("NFC", self._active_text or "")
            backspaces, insert_text = compute_lcp_diff(old_nfc, clean_new)
            # Local Agreement guard: never backspace past a stabilized committed prefix.
            if self._committed_prefix:
                min_keep = min(len(old_nfc), len(unicodedata.normalize("NFC", self._committed_prefix)))
                max_allowed_bs = max(0, len(old_nfc) - min_keep)
                if backspaces > max_allowed_bs:
                    backspaces = max_allowed_bs
                    insert_text = clean_new[min_keep:] if clean_new.startswith(old_nfc[:min_keep]) else ""
            if backspaces > self._max_backspaces:
                self._clear_active_locked()
                self._session_blocked_reason = "diff_too_large"
                self.last_commit_skipped_reason = "diff_too_large"
                return 0, ""

            self._active_text = clean_new
            if not clean_new:
                self._clear_active_locked()
            else:
                if cur_hwnd != 0:
                    self._active_hwnd = cur_hwnd
                if cur_focus != 0:
                    self._active_focus_hwnd = cur_focus
                if cur_caret != 0:
                    self._active_caret_hwnd = cur_caret
                    self._active_caret_top = cur_top
                if self._has_valid_region_proof(reg):
                    removed_suffix = old_nfc[len(old_nfc) - backspaces :] if backspaces > 0 else ""
                    self._active_has_region = True
                    self._expected_sel = sel_start - _utf16_len(removed_suffix) + _utf16_len(insert_text)
                    self._post_inject_verified = False

            return backspaces, insert_text

    def plan_commit(
        self,
        final_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan the final commit diff and clear active live-typed state.

        Preserves newlines and trailing spaces in ``final_text``. Obeys window,
        child focus, caret line/column drift, selection, region-ownership, and
        ``max_backspaces`` guards so commits never corrupt unrelated text or
        append duplicate copies.
        """
        raw = "" if final_text is None else str(final_text)
        final_nfc = unicodedata.normalize("NFC", raw)
        reg = self._resolve_region_token(hwnd)

        with self._lock:
            if self._session_blocked_reason:
                reason = self._session_blocked_reason
                self._clear_active_locked()
                self._session_blocked_reason = ""
                self.last_commit_skipped_reason = reason
                return 0, ""

            if self._active_text:
                drift = self._region_drift_reason_locked(reg)
                if drift:
                    self._clear_active_locked()
                    self._session_blocked_reason = ""
                    self.last_commit_skipped_reason = drift
                    return 0, ""

            backspaces, insert_text = compute_lcp_diff(self._active_text, final_nfc)
            if backspaces > self._max_backspaces:
                # Never append a duplicate copy when the live-typed prefix exceeds max_backspaces.
                # Caller keeps final_nfc in transcript history so the user can Copy safely.
                self._clear_active_locked()
                self._session_blocked_reason = ""
                self.last_commit_skipped_reason = "diff_too_large"
                return 0, ""

            self.last_commit_skipped_reason = ""
            self._clear_active_locked()
            self._session_blocked_reason = ""
            return backspaces, insert_text

    def plan_erase(self, *, hwnd: int | None = None) -> int:
        """Plan backspace count to erase currently active live-typed text.

        Used on explicit cancellation or when executing a standalone voice
        command (e.g. "xóa từ") whose spoken phrase was partially live-typed.
        Returns ``0`` if window, child focus, caret, selection, or region changed.
        """
        reg = self._resolve_region_token(hwnd)

        with self._lock:
            if self._session_blocked_reason:
                self._clear_active_locked()
                return 0

            if not self._active_text:
                self._clear_active_locked()
                return 0

            drift = self._region_drift_reason_locked(reg)
            if drift:
                self._clear_active_locked()
                self._session_blocked_reason = drift
                self.last_commit_skipped_reason = drift
                return 0

            backspaces = min(len(self._active_text), self._max_backspaces)
            self._clear_active_locked()
            return backspaces

    def lock_committed_prefix(self, prefix: str) -> None:
        """Lock a Local Agreement prefix so subsequent partials never backspace through it."""
        clean = unicodedata.normalize("NFC", prefix or "")
        with self._lock:
            if not clean:
                return
            if len(clean) >= len(self._committed_prefix):
                self._committed_prefix = clean

    def set_require_region_proof(self, enabled: bool) -> None:
        """Enable or relax strict Win32 Edit proof for the active session.

        When ``False`` (user explicitly opted in to Live-Type on Chrome/VS Code/Zalo/IDE),
        unverifiable apps fall back to HWND/focus/line + ``max_backspaces`` guards while
        classic Win32 ``Edit``/``RichEdit`` controls still enforce full ``EM_GETSEL`` and
        SHA-256 tail-digest verification whenever available.
        """
        with self._lock:
            self._require_region_proof = bool(enabled)

    def invalidate_session(self, reason: str = "external_edit") -> None:
        """Latch session shut and forget uncommitted partial without emitting backspaces."""
        with self._lock:
            self._clear_active_locked()
            self._session_blocked_reason = reason
            self.last_commit_skipped_reason = reason

    def reset(self) -> None:
        """Clear internal tracking state and session latch without emitting backspaces."""
        with self._lock:
            self._clear_active_locked()
            self._session_blocked_reason = ""
            self.last_commit_skipped_reason = ""
