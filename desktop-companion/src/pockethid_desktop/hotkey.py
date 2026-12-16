"""Windows global hotkey parser and Win32 RegisterHotKey listener.

Uses a lightweight dedicated message-pump thread calling ``RegisterHotKey`` /
``GetMessageW`` / ``UnregisterHotKey`` (requires zero administrator privileges
and introduces zero low-level keyboard hook latency).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import logging
import sys
import threading
from typing import Callable

logger = logging.getLogger(__name__)

# Win32 RegisterHotKey modifier bitmasks
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000

_MODIFIER_ALIASES: dict[str, tuple[int, str]] = {
    "ctrl": (MOD_CONTROL, "ctrl"),
    "control": (MOD_CONTROL, "ctrl"),
    "alt": (MOD_ALT, "alt"),
    "shift": (MOD_SHIFT, "shift"),
    "win": (MOD_WIN, "win"),
    "windows": (MOD_WIN, "win"),
    "super": (MOD_WIN, "win"),
    "meta": (MOD_WIN, "win"),
}

_MODIFIER_ORDER: tuple[tuple[int, str], ...] = (
    (MOD_CONTROL, "ctrl"),
    (MOD_ALT, "alt"),
    (MOD_SHIFT, "shift"),
    (MOD_WIN, "win"),
)

_NAMED_VKS: dict[str, tuple[int, str]] = {
    "space": (0x20, "space"),
    "spacebar": (0x20, "space"),
    "enter": (0x0D, "enter"),
    "return": (0x0D, "enter"),
    "tab": (0x09, "tab"),
    "escape": (0x1B, "escape"),
    "esc": (0x1B, "escape"),
    "backspace": (0x08, "backspace"),
    "back": (0x08, "backspace"),
    "delete": (0x2E, "delete"),
    "del": (0x2E, "delete"),
    "insert": (0x2D, "insert"),
    "ins": (0x2D, "insert"),
    "home": (0x24, "home"),
    "end": (0x23, "end"),
    "pageup": (0x21, "pageup"),
    "pgup": (0x21, "pageup"),
    "pagedown": (0x22, "pagedown"),
    "pgdn": (0x22, "pagedown"),
    "left": (0x25, "left"),
    "up": (0x26, "up"),
    "right": (0x27, "right"),
    "down": (0x28, "down"),
    "pause": (0x13, "pause"),
    "capslock": (0x14, "capslock"),
    "scrolllock": (0x91, "scrolllock"),
}


@dataclass(frozen=True)
class HotkeySpec:
    """Parsed Win32 global hotkey specification."""

    modifiers: int
    vk: int
    canonical: str


def _parse_key_token(token: str) -> tuple[int, str]:
    if token in _NAMED_VKS:
        return _NAMED_VKS[token]

    # Single ASCII letter A-Z
    if len(token) == 1 and "a" <= token <= "z":
        return ord(token.upper()), token

    # Single ASCII digit 0-9
    if len(token) == 1 and "0" <= token <= "9":
        return ord(token), token

    # Function keys F1..F24 (0x70..0x87)
    if token.startswith("f") and token[1:].isdigit():
        fn_num = int(token[1:])
        if 1 <= fn_num <= 24:
            return 0x6F + fn_num, f"f{fn_num}"

    raise ValueError(f"Unsupported hotkey key token: {token!r}.")


def parse_hotkey(hotkey_str: str, *, no_repeat: bool = True) -> HotkeySpec:
    """Parse a human-readable hotkey string into Win32 modifier mask and VK code.

    Examples:
        - ``"ctrl+alt+space"`` -> ``MOD_CONTROL | MOD_ALT | MOD_NOREPEAT``, ``0x20``
        - ``"ctrl+shift+space"`` -> ``MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT``, ``0x20``
        - ``"f13"`` -> ``MOD_NOREPEAT``, ``0x7C``

    Args:
        hotkey_str: Plus-separated hotkey string.
        no_repeat: Whether to include ``MOD_NOREPEAT`` so holding the key does not
            repeatedly re-fire ``WM_HOTKEY``.

    Returns:
        Validated ``HotkeySpec`` instance.

    Raises:
        ValueError: If the hotkey string is empty, contains invalid tokens, has
            multiple primary keys, or has no primary key.
    """
    if not isinstance(hotkey_str, str) or not hotkey_str.strip():
        raise ValueError("Hotkey string must be a non-empty string.")

    raw_tokens = [part.strip().lower() for part in hotkey_str.split("+")]
    if any(not tok for tok in raw_tokens):
        raise ValueError(f"Malformed hotkey string: {hotkey_str!r}.")

    mod_mask = 0
    primary_vk: int | None = None
    primary_name: str = ""

    for token in raw_tokens:
        if token in _MODIFIER_ALIASES:
            bit, _canonical = _MODIFIER_ALIASES[token]
            mod_mask |= bit
        else:
            vk, key_name = _parse_key_token(token)
            if primary_vk is not None:
                raise ValueError(
                    f"Hotkey {hotkey_str!r} specifies more than one primary key."
                )
            primary_vk = vk
            primary_name = key_name

    if primary_vk is None:
        raise ValueError(
            f"Hotkey {hotkey_str!r} must include a primary key (not only modifiers)."
        )

    canonical_parts = [name for bit, name in _MODIFIER_ORDER if mod_mask & bit]
    canonical_parts.append(primary_name)

    final_modifiers = mod_mask | (MOD_NOREPEAT if no_repeat else 0)
    return HotkeySpec(
        modifiers=final_modifiers,
        vk=primary_vk,
        canonical="+".join(canonical_parts),
    )


class GlobalHotkeyListener:
    """Windows global hotkey listener backed by ``RegisterHotKey`` on a message thread."""

    def __init__(
        self,
        hotkey: str,
        callback: Callable[[], None],
        *,
        hotkey_id: int = 1,
    ) -> None:
        """Initialize the global hotkey listener and validate ``hotkey`` immediately.

        Args:
            hotkey: Hotkey expression such as ``"ctrl+alt+space"`` or ``"f13"``.
            callback: Callable invoked when the hotkey is triggered.
            hotkey_id: Win32 integer identifier for this hotkey registration.
        """
        self._spec: HotkeySpec = parse_hotkey(hotkey)
        self._callback = callback
        self._hotkey_id = hotkey_id

        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._win_thread_id: int | None = None
        self._running = False

    @property
    def spec(self) -> HotkeySpec:
        """Return the parsed ``HotkeySpec``."""
        return self._spec

    @property
    def is_running(self) -> bool:
        """Return True while the Win32 hotkey message thread is active."""
        with self._lock:
            return self._running

    def start(self, *, startup_timeout_s: float = 3.0) -> None:
        """Start the dedicated Win32 message-pump thread and register the hotkey.

        Raises:
            RuntimeError: On non-Windows platforms or if ``RegisterHotKey`` fails.
        """
        if sys.platform != "win32":
            raise RuntimeError(
                "GlobalHotkeyListener requires Windows (win32) for RegisterHotKey."
            )

        with self._lock:
            if self._running:
                return

            ready_event = threading.Event()
            error_holder: list[BaseException] = []

            def _pump_thread() -> None:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

                kernel32.GetCurrentThreadId.restype = wintypes.DWORD
                user32.PeekMessageW.argtypes = (
                    ctypes.POINTER(wintypes.MSG),
                    wintypes.HWND,
                    wintypes.UINT,
                    wintypes.UINT,
                    wintypes.UINT,
                )
                user32.PeekMessageW.restype = wintypes.BOOL
                user32.RegisterHotKey.argtypes = (
                    wintypes.HWND,
                    ctypes.c_int,
                    wintypes.UINT,
                    wintypes.UINT,
                )
                user32.RegisterHotKey.restype = wintypes.BOOL
                user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
                user32.UnregisterHotKey.restype = wintypes.BOOL
                user32.GetMessageW.argtypes = (
                    ctypes.POINTER(wintypes.MSG),
                    wintypes.HWND,
                    wintypes.UINT,
                    wintypes.UINT,
                )
                user32.GetMessageW.restype = wintypes.BOOL

                msg = wintypes.MSG()
                # Force creation of this thread's Win32 message queue before signaling ready.
                user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)
                self._win_thread_id = int(kernel32.GetCurrentThreadId())

                if not user32.RegisterHotKey(
                    None, self._hotkey_id, self._spec.modifiers, self._spec.vk
                ):
                    err_code = ctypes.get_last_error()
                    error_holder.append(
                        RuntimeError(
                            f"Failed to register global hotkey '{self._spec.canonical}' "
                            f"(WinError {err_code}). It may already be in use."
                        )
                    )
                    ready_event.set()
                    return

                ready_event.set()
                try:
                    while True:
                        ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                        if ret == 0 or ret == -1:
                            break
                        if (
                            msg.message == WM_HOTKEY
                            and int(msg.wParam) == self._hotkey_id
                        ):
                            self._dispatch_callback()
                finally:
                    user32.UnregisterHotKey(None, self._hotkey_id)
                    with self._lock:
                        self._running = False
                        self._win_thread_id = None

            thread = threading.Thread(
                target=_pump_thread,
                name=f"pockethid-hotkey-{self._spec.canonical}",
                daemon=True,
            )
            self._thread = thread
            thread.start()

            if not ready_event.wait(timeout=startup_timeout_s):
                raise RuntimeError("Timed out starting Win32 hotkey listener thread.")
            if error_holder:
                self._thread = None
                raise error_holder[0]

            self._running = True
            logger.info("Registered global hotkey: %s", self._spec.canonical)

    def _dispatch_callback(self) -> None:
        try:
            self._callback()
        except Exception:
            logger.exception("Unhandled error inside global hotkey callback")

    def stop(self, *, join_timeout_s: float = 2.0) -> None:
        """Post ``WM_QUIT`` to the message-pump thread and unregister the hotkey."""
        with self._lock:
            thread = self._thread
            win_tid = self._win_thread_id
            self._thread = None
            self._running = False

        if sys.platform == "win32" and win_tid is not None:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostThreadMessageW.argtypes = (
                wintypes.DWORD,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            )
            user32.PostThreadMessageW.restype = wintypes.BOOL
            user32.PostThreadMessageW(win_tid, WM_QUIT, 0, 0)

        if thread is not None and thread.is_alive():
            thread.join(timeout=join_timeout_s)
            logger.info("Stopped global hotkey listener: %s", self._spec.canonical)

    def update_hotkey(self, new_hotkey: str) -> None:
        """Replace the active global hotkey cleanly."""
        new_spec = parse_hotkey(new_hotkey)
        was_running = self.is_running
        if was_running:
            self.stop()
        self._spec = new_spec
        if was_running:
            self.start()
