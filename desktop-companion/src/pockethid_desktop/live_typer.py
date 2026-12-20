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

from pockethid_desktop.win32_system import get_foreground_window_hwnd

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
        max_backspaces: int = MAX_LIVE_BACKSPACES,
    ) -> None:
        self._lock = threading.Lock()
        self._get_hwnd = get_hwnd
        self._max_backspaces = max(0, int(max_backspaces))
        self._active_text: str = ""
        self._active_hwnd: int = 0
        self.last_commit_skipped_reason: str = ""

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

    def plan_partial(
        self,
        partial_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan an incremental live-type revision for a partial STT hypothesis.

        Returns ``(backspaces, insert_text)`` to send via ``replace_text()``.
        Never backspaces into a newly focused window if the foreground HWND changed,
        and never exceeds ``max_backspaces``.
        """
        raw = "" if partial_text is None else str(partial_text)
        nfc = unicodedata.normalize("NFC", raw)
        collapsed = _NEWLINES_RE.sub(" ", nfc)
        cur_hwnd = self._resolve_hwnd(hwnd)

        with self._lock:
            # Window-Switch Safety Guard: never backspace or inject the rest of
            # an utterance into a different window (or when focus is lost).
            if (
                self._active_text
                and self._active_hwnd != 0
                and cur_hwnd != self._active_hwnd
            ):
                self._active_text = ""
                self._active_hwnd = 0
                self.last_commit_skipped_reason = "window_switched"
                return 0, ""

            clean_new = collapsed.lstrip()
            if len(clean_new) > MAX_LIVE_PARTIAL_CHARS:
                clean_new = clean_new[:MAX_LIVE_PARTIAL_CHARS]

            backspaces, insert_text = compute_lcp_diff(self._active_text, clean_new)
            if backspaces > self._max_backspaces:
                self._active_text = ""
                self._active_hwnd = 0
                return 0, ""

            self._active_text = clean_new
            if not clean_new:
                self._active_hwnd = 0
            elif cur_hwnd != 0:
                self._active_hwnd = cur_hwnd

            return backspaces, insert_text

    def plan_commit(
        self,
        final_text: str,
        *,
        hwnd: int | None = None,
    ) -> tuple[int, str]:
        """Plan the final commit diff and clear active live-typed state.

        Preserves newlines and trailing spaces in ``final_text``. Obeys both the
        window-switch guard and ``max_backspaces`` cap so commits never corrupt
        unrelated editor content.
        """
        raw = "" if final_text is None else str(final_text)
        final_nfc = unicodedata.normalize("NFC", raw)
        cur_hwnd = self._resolve_hwnd(hwnd)

        with self._lock:
            window_switched = bool(
                self._active_text
                and self._active_hwnd != 0
                and cur_hwnd != self._active_hwnd
            )
            if window_switched:
                # Never dump the final text into a different window after partial live-typing.
                self._active_text = ""
                self._active_hwnd = 0
                self.last_commit_skipped_reason = "window_switched"
                return 0, ""

            backspaces, insert_text = compute_lcp_diff(self._active_text, final_nfc)
            if backspaces > self._max_backspaces:
                # Never append a duplicate copy when the live-typed prefix exceeds max_backspaces.
                # Caller keeps final_nfc in transcript history so the user can Copy safely.
                self._active_text = ""
                self._active_hwnd = 0
                self.last_commit_skipped_reason = "diff_too_large"
                return 0, ""

            self.last_commit_skipped_reason = ""
            self._active_text = ""
            self._active_hwnd = 0
            return backspaces, insert_text

    def plan_erase(self, *, hwnd: int | None = None) -> int:
        """Plan backspace count to erase currently active live-typed text.

        Used on explicit cancellation or when executing a standalone voice
        command (e.g. "xóa từ") whose spoken phrase was partially live-typed.
        Returns ``0`` if the user has already switched foreground windows.
        """
        cur_hwnd = self._resolve_hwnd(hwnd)

        with self._lock:
            if not self._active_text:
                self._active_hwnd = 0
                return 0

            if (
                self._active_hwnd != 0
                and cur_hwnd != self._active_hwnd
            ):
                self._active_text = ""
                self._active_hwnd = 0
                return 0

            backspaces = min(len(self._active_text), self._max_backspaces)
            self._active_text = ""
            self._active_hwnd = 0
            return backspaces

    def reset(self) -> None:
        """Clear internal tracking state without emitting any backspaces."""
        with self._lock:
            self._active_text = ""
            self._active_hwnd = 0
