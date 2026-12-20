"""True In-Place Live-Type Diff Engine for PocketHID Desktop Companion (v2.3.0).

Computes minimal Unicode NFC longest-common-prefix (LCP) backspace + insert diffs
so partial speech recognition hypotheses can be typed directly at the user's
blinking cursor and seamlessly revised or committed in place — with strict
foreground-window (HWND) and maximum-backspace safety guards.
"""

from __future__ import annotations

import re
import threading
from typing import Callable
import unicodedata

from pockethid_desktop.win32_system import (
    get_foreground_focus_token,
    get_foreground_window_hwnd,
)

MAX_LIVE_BACKSPACES: int = 120
MAX_LIVE_PARTIAL_CHARS: int = 500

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
        max_backspaces: int = MAX_LIVE_BACKSPACES,
    ) -> None:
        self._lock = threading.Lock()
        self._get_hwnd = get_hwnd
        self._get_focus_token = (
            get_focus_token
            if get_focus_token is not None
            else (get_foreground_focus_token if get_hwnd is get_foreground_window_hwnd else None)
        )
        self._max_backspaces = max(0, int(max_backspaces))
        self._active_text: str = ""
        self._active_hwnd: int = 0
        self._active_focus_hwnd: int = 0
        self._active_caret_hwnd: int = 0
        self._active_caret_top: int | None = None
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
    def active_text(self) -> str:
        """Exact NFC text currently live-typed at the active cursor."""
        with self._lock:
            return self._active_text

    @property
    def has_active_text(self) -> bool:
        """Return ``True`` if there is uncommitted live-typed text at the cursor."""
        with self._lock:
            return bool(self._active_text)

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
                if isinstance(tok, tuple) and len(tok) == 4:
                    return (int(tok[0]), int(tok[1]), int(tok[2]), int(tok[3]))
            except Exception:
                pass
        return (self._resolve_hwnd(hwnd), 0, 0, 0)

    def _clear_active_locked(self) -> None:
        self._active_text = ""
        self._active_hwnd = 0
        self._active_focus_hwnd = 0
        self._active_caret_hwnd = 0
        self._active_caret_top = None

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

    def plan_partial(
        self,
        partial_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan an incremental live-type revision for a partial STT hypothesis.

        Returns ``(backspaces, insert_text)`` to send via ``replace_text()``.
        Never backspaces into a newly focused window, different input field, or
        moved caret line, and never exceeds ``max_backspaces``.
        """
        raw = "" if partial_text is None else str(partial_text)
        nfc = unicodedata.normalize("NFC", raw)
        collapsed = _NEWLINES_RE.sub(" ", nfc)
        cur_hwnd, cur_focus, cur_caret, cur_top = self._resolve_focus_token(hwnd)

        with self._lock:
            # Session latch: once target drifted/lost in this session, block ALL
            # further partials and final commit until reset() starts a new session.
            if self._session_blocked_reason:
                self.last_commit_skipped_reason = self._session_blocked_reason
                return 0, ""

            # Window / Focus / Caret Safety Guard: fail closed on switch or lost focus;
            # never backspace or inject the rest of an utterance into a different target.
            if self._focus_drifted_locked(cur_hwnd, cur_focus, cur_caret, cur_top):
                reason = (
                    "window_switched"
                    if (self._active_hwnd != 0 and cur_hwnd != self._active_hwnd)
                    else "focus_changed"
                )
                self._clear_active_locked()
                self._session_blocked_reason = reason
                self.last_commit_skipped_reason = reason
                return 0, ""

            clean_new = collapsed.lstrip()
            if len(clean_new) > MAX_LIVE_PARTIAL_CHARS:
                clean_new = clean_new[:MAX_LIVE_PARTIAL_CHARS]

            backspaces, insert_text = compute_lcp_diff(self._active_text, clean_new)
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

            return backspaces, insert_text

    def plan_commit(
        self,
        final_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan the final commit diff and clear active live-typed state.

        Preserves newlines and trailing spaces in ``final_text``. Obeys window,
        child focus, caret line drift, and ``max_backspaces`` guards so commits
        never corrupt unrelated text or append duplicate copies.
        """
        raw = "" if final_text is None else str(final_text)
        final_nfc = unicodedata.normalize("NFC", raw)
        cur_hwnd, cur_focus, cur_caret, cur_top = self._resolve_focus_token(hwnd)

        with self._lock:
            if self._session_blocked_reason:
                reason = self._session_blocked_reason
                self._clear_active_locked()
                self._session_blocked_reason = ""
                self.last_commit_skipped_reason = reason
                return 0, ""

            if self._active_text and self._focus_drifted_locked(cur_hwnd, cur_focus, cur_caret, cur_top):
                reason = (
                    "window_switched"
                    if (self._active_hwnd != 0 and cur_hwnd != self._active_hwnd)
                    else "focus_changed"
                )
                self._clear_active_locked()
                self._session_blocked_reason = ""
                self.last_commit_skipped_reason = reason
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
        Returns ``0`` if window, child focus, or caret line changed.
        """
        cur_hwnd, cur_focus, cur_caret, cur_top = self._resolve_focus_token(hwnd)

        with self._lock:
            if self._session_blocked_reason:
                self._clear_active_locked()
                return 0

            if not self._active_text:
                self._clear_active_locked()
                return 0

            if self._focus_drifted_locked(cur_hwnd, cur_focus, cur_caret, cur_top):
                reason = (
                    "window_switched"
                    if (self._active_hwnd != 0 and cur_hwnd != self._active_hwnd)
                    else "focus_changed"
                )
                self._clear_active_locked()
                self._session_blocked_reason = reason
                self.last_commit_skipped_reason = reason
                return 0

            backspaces = min(len(self._active_text), self._max_backspaces)
            self._clear_active_locked()
            return backspaces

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
