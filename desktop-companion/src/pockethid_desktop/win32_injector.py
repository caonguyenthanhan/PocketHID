"""Win32 SendInput Unicode text and virtual-key command injector.

Injects full Vietnamese Unicode text directly into the focused Windows window via
``SendInput`` + ``KEYEVENTF_UNICODE`` without ever touching the user's clipboard.
Safe to import on non-Windows platforms; Windows APIs are only invoked at runtime.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import time
from typing import Protocol, Sequence, runtime_checkable

from pockethid_desktop.voice_commands import VoiceCommand

# Win32 SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

# Win32 mouse event constants
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120

VALID_MOUSE_ACTIONS: frozenset[str] = frozenset(
    {
        "",
        "left_click",
        "double_click",
        "right_click",
        "middle_click",
        "left_down",
        "left_up",
    }
)

# Virtual-key codes
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21  # Page Up
VK_NEXT = 0x22   # Page Down
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_SNAPSHOT = 0x2C  # Print Screen
VK_INSERT = 0x2D
VK_DELETE = 0x2E
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_Z = 0x5A
VK_LWIN = 0x5B
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_OEM_PLUS = 0xBB
VK_OEM_COMMA = 0xBC
VK_OEM_MINUS = 0xBD
VK_OEM_PERIOD = 0xBE

MODIFIER_KEYS: frozenset[str] = frozenset({"ctrl", "alt", "shift", "win"})

_EXTENDED_VKS: frozenset[int] = frozenset(
    {
        VK_LWIN,
        VK_PRIOR,
        VK_NEXT,
        VK_END,
        VK_HOME,
        VK_LEFT,
        VK_UP,
        VK_RIGHT,
        VK_DOWN,
        VK_SNAPSHOT,
        VK_INSERT,
        VK_DELETE,
    }
)

SUPPORTED_HOTKEY_VK: dict[str, int] = {
    "ctrl": VK_CONTROL,
    "alt": VK_MENU,
    "shift": VK_SHIFT,
    "win": VK_LWIN,
    "backspace": VK_BACK,
    "tab": VK_TAB,
    "enter": VK_RETURN,
    "escape": VK_ESCAPE,
    "space": VK_SPACE,
    "pageup": VK_PRIOR,
    "pagedown": VK_NEXT,
    "end": VK_END,
    "home": VK_HOME,
    "left": VK_LEFT,
    "up": VK_UP,
    "right": VK_RIGHT,
    "down": VK_DOWN,
    "printscreen": VK_SNAPSHOT,
    "insert": VK_INSERT,
    "delete": VK_DELETE,
    "volume_mute": VK_VOLUME_MUTE,
    "volume_down": VK_VOLUME_DOWN,
    "volume_up": VK_VOLUME_UP,
    "media_next": VK_MEDIA_NEXT_TRACK,
    "media_prev": VK_MEDIA_PREV_TRACK,
    "media_play_pause": VK_MEDIA_PLAY_PAUSE,
    "plus": VK_OEM_PLUS,
    "comma": VK_OEM_COMMA,
    "minus": VK_OEM_MINUS,
    "period": VK_OEM_PERIOD,
    **{chr(ord("a") + i): 0x41 + i for i in range(26)},
    **{str(i): 0x30 + i for i in range(10)},
    **{f"f{i}": 0x70 + (i - 1) for i in range(1, 13)},
}

_KEY_DISPLAY_LABELS: dict[str, str] = {
    "ctrl": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "win": "Win",
    "enter": "Enter",
    "tab": "Tab",
    "escape": "Esc",
    "space": "Space",
    "backspace": "Backspace",
    "delete": "Delete",
    "insert": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "PgUp",
    "pagedown": "PgDn",
    "left": "←",
    "right": "→",
    "up": "↑",
    "down": "↓",
    "printscreen": "PrtSc",
    "plus": "+",
    "minus": "-",
    "period": ".",
    "comma": ",",
    "volume_up": "Vol+",
    "volume_down": "Vol-",
    "volume_mute": "Mute",
    "media_play_pause": "Play/Pause",
    "media_next": "Next",
    "media_prev": "Prev",
}

ULONG_PTR = (
    ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
)


class MOUSEINPUT(ctypes.Structure):
    """Win32 MOUSEINPUT structure (required in INPUT union for exact ABI sizing)."""

    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    """Win32 KEYBDINPUT structure for virtual key or Unicode scan events."""

    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    """Win32 HARDWAREINPUT structure."""

    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    """Win32 INPUT structure matching Windows x86 (28B) and x64 (40B) ABI."""

    _anonymous_ = ("_union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_union", _INPUT_UNION),
    ]


@runtime_checkable
class TextInjector(Protocol):
    """Protocol for injecting Unicode text and keyboard commands into the OS."""

    def inject_text(self, text: str) -> None:
        """Type Unicode text into the currently focused window."""
        ...

    def execute_command(self, cmd: VoiceCommand) -> None:
        """Execute a discrete keyboard command in the currently focused window."""
        ...


_COMMAND_VK_MAP: dict[VoiceCommand, tuple[tuple[int, ...], int]] = {
    VoiceCommand.ENTER: ((), VK_RETURN),
    VoiceCommand.BACKSPACE: ((), VK_BACK),
    VoiceCommand.DELETE_WORD: ((VK_CONTROL,), VK_BACK),
    VoiceCommand.SELECT_ALL: ((VK_CONTROL,), VK_A),
    VoiceCommand.COPY: ((VK_CONTROL,), VK_C),
    VoiceCommand.PASTE: ((VK_CONTROL,), VK_V),
    VoiceCommand.UNDO: ((VK_CONTROL,), VK_Z),
    VoiceCommand.TAB: ((), VK_TAB),
    VoiceCommand.ESCAPE: ((), VK_ESCAPE),
}


def command_to_vk_chord(cmd: VoiceCommand) -> tuple[tuple[int, ...], int]:
    """Return ``(modifier_vks, primary_vk)`` for a ``VoiceCommand``.

    Args:
        cmd: Voice command enum value.

    Returns:
        Tuple of modifier virtual key codes and the primary virtual key code.
    """
    if cmd not in _COMMAND_VK_MAP:
        raise ValueError(f"Unsupported VoiceCommand: {cmd!r}")
    return _COMMAND_VK_MAP[cmd]


def utf16_code_units(text: str) -> list[int]:
    """Convert a Python string into a sequence of unsigned 16-bit UTF-16 code units.

    Properly preserves Vietnamese diacritics (BMP) and emoji/supplementary plane
    characters (surrogate pairs) for Win32 ``KEYEVENTF_UNICODE``.

    Args:
        text: Input Unicode text.

    Returns:
        List of integers in ``0..0xFFFF``.
    """
    encoded = text.encode("utf-16-le")
    return [
        int.from_bytes(encoded[i : i + 2], byteorder="little", signed=False)
        for i in range(0, len(encoded), 2)
    ]


def _make_vk_input(vk: int, *, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
    if key_up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def normalize_key_name(key: str) -> str:
    """Normalize a canonical hotkey name or common synonym to a ``SUPPORTED_HOTKEY_VK`` key."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Key name must be a non-empty string.")
    k = key.strip().lower().replace("-", "_").replace(" ", "_")
    synonyms = {
        "control": "ctrl",
        "lctrl": "ctrl",
        "rctrl": "ctrl",
        "windows": "win",
        "window": "win",
        "lwin": "win",
        "meta": "win",
        "super": "win",
        "esc": "escape",
        "return": "enter",
        "del": "delete",
        "bs": "backspace",
        "pgup": "pageup",
        "pgdn": "pagedown",
        "prtsc": "printscreen",
        "+": "plus",
        "=": "plus",
        "-": "minus",
        ".": "period",
        ",": "comma",
    }
    resolved = synonyms.get(k, k)
    if resolved not in SUPPORTED_HOTKEY_VK:
        raise ValueError(f"Unsupported key name: {key!r}")
    return resolved


def format_hotkey_label(keys: Sequence[str]) -> str:
    """Format a normalized hotkey sequence into a clean user-facing badge (e.g. ``Win + V``)."""
    parts: list[str] = []
    for raw in keys:
        k = normalize_key_name(raw)
        if k in _KEY_DISPLAY_LABELS:
            parts.append(_KEY_DISPLAY_LABELS[k])
        else:
            parts.append(k.upper())
    return " + ".join(parts)


def build_hotkey_inputs(keys: Sequence[str]) -> list[INPUT]:
    """Build Win32 ``INPUT`` keyboard events for an arbitrary safe key chord (e.g. ``Win+V``)."""
    if not keys:
        raise ValueError("keys must contain at least one key.")
    normalized = [normalize_key_name(k) for k in keys]
    if len(normalized) > 4:
        raise ValueError(f"Too many keys in single hotkey chord ({len(normalized)} > 4).")

    mod_order = {"ctrl": 0, "win": 1, "alt": 2, "shift": 3}
    mods: list[str] = []
    primaries: list[str] = []
    for k in normalized:
        if k in MODIFIER_KEYS:
            if k not in mods:
                mods.append(k)
        else:
            primaries.append(k)
    mods.sort(key=lambda m: mod_order[m])

    if not primaries:
        # Single modifier tap (e.g. ["win"])
        primaries = [mods.pop()]

    events: list[INPUT] = []
    for m in mods:
        events.append(_make_vk_input(SUPPORTED_HOTKEY_VK[m], key_up=False))
    for p in primaries:
        events.append(_make_vk_input(SUPPORTED_HOTKEY_VK[p], key_up=False))
        events.append(_make_vk_input(SUPPORTED_HOTKEY_VK[p], key_up=True))
    for m in reversed(mods):
        events.append(_make_vk_input(SUPPORTED_HOTKEY_VK[m], key_up=True))
    return events


def _make_unicode_input(code_unit: int, *, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if key_up else 0)
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def build_text_inputs(text: str) -> list[INPUT]:
    """Build Win32 ``INPUT`` keyboard events to type ``text`` without clipboard usage.

    Newlines (``\\n`` / ``\\r\\n``) are emitted as ``VK_RETURN`` presses for maximum
    compatibility across browsers, chat apps, and editors.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    events: list[INPUT] = []
    for ch in normalized:
        if ch == "\n":
            events.append(_make_vk_input(VK_RETURN, key_up=False))
            events.append(_make_vk_input(VK_RETURN, key_up=True))
        elif ch == "\t":
            events.append(_make_vk_input(VK_TAB, key_up=False))
            events.append(_make_vk_input(VK_TAB, key_up=True))
        else:
            for unit in utf16_code_units(ch):
                events.append(_make_unicode_input(unit, key_up=False))
                events.append(_make_unicode_input(unit, key_up=True))
    return events


def build_command_inputs(cmd: VoiceCommand) -> list[INPUT]:
    """Build Win32 ``INPUT`` keyboard events for a ``VoiceCommand`` chord."""
    modifiers, primary_vk = command_to_vk_chord(cmd)
    events: list[INPUT] = []
    for mod_vk in modifiers:
        events.append(_make_vk_input(mod_vk, key_up=False))
    events.append(_make_vk_input(primary_vk, key_up=False))
    events.append(_make_vk_input(primary_vk, key_up=True))
    for mod_vk in reversed(modifiers):
        events.append(_make_vk_input(mod_vk, key_up=True))
    return events


def build_replace_inputs(backspaces: int, text: str) -> list[INPUT]:
    """Build an atomic sequence of ``VK_BACK`` deletes followed by Unicode text events.

    Emitting backspaces and replacement characters in one contiguous ``INPUT`` list
    lets Windows process live-typing revisions atomically with zero visible flicker.
    """
    if not isinstance(text, str):
        raise TypeError(f"text must be str, got {type(text).__name__}.")
    count = max(0, int(backspaces))
    events: list[INPUT] = []
    for _ in range(count):
        events.append(_make_vk_input(VK_BACK, key_up=False))
        events.append(_make_vk_input(VK_BACK, key_up=True))
    if text:
        events.extend(build_text_inputs(text))
    return events


def _make_mouse_input(
    flags: int,
    *,
    dx: int = 0,
    dy: int = 0,
    mouse_data: int = 0,
) -> INPUT:
    return INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(
            dx=dx,
            dy=dy,
            mouseData=mouse_data & 0xFFFFFFFF,
            dwFlags=flags,
            time=0,
            dwExtraInfo=0,
        ),
    )


_MOUSE_ACTION_FLAGS: dict[str, tuple[int, ...]] = {
    "": (),
    "left_click": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "double_click": (
        MOUSEEVENTF_LEFTDOWN,
        MOUSEEVENTF_LEFTUP,
        MOUSEEVENTF_LEFTDOWN,
        MOUSEEVENTF_LEFTUP,
    ),
    "right_click": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle_click": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    "left_down": (MOUSEEVENTF_LEFTDOWN,),
    "left_up": (MOUSEEVENTF_LEFTUP,),
}


def build_mouse_inputs(
    *,
    dx: int = 0,
    dy: int = 0,
    wheel: int = 0,
    action: str = "",
) -> list[INPUT]:
    """Build Win32 ``INPUT`` mouse events for relative move, wheel scroll, and clicks.

    ``dx`` and ``dy`` are clamped to ``-500..500`` and ``wheel`` to ``-1200..1200``.
    Raises ``ValueError`` if ``action`` is not in ``VALID_MOUSE_ACTIONS``.
    """
    if not isinstance(action, str):
        raise ValueError(f"Unsupported mouse action: {action!r}")
    norm_action = action.strip().lower()
    if norm_action not in VALID_MOUSE_ACTIONS:
        raise ValueError(f"Unsupported mouse action: {action!r}")

    clamped_dx = max(-500, min(500, int(dx)))
    clamped_dy = max(-500, min(500, int(dy)))
    clamped_wheel = max(-1200, min(1200, int(wheel)))

    events: list[INPUT] = []
    if clamped_dx != 0 or clamped_dy != 0:
        events.append(
            _make_mouse_input(MOUSEEVENTF_MOVE, dx=clamped_dx, dy=clamped_dy)
        )
    if clamped_wheel != 0:
        events.append(
            _make_mouse_input(MOUSEEVENTF_WHEEL, mouse_data=clamped_wheel)
        )
    for flag in _MOUSE_ACTION_FLAGS[norm_action]:
        events.append(_make_mouse_input(flag))
    return events


class Win32TextInjector:
    """Windows ``SendInput`` injector for Vietnamese Unicode text and key commands."""

    def __init__(
        self,
        *,
        batch_size: int = 64,
        inter_batch_delay_s: float = 0.002,
    ) -> None:
        """Configure the Win32 ``SendInput`` injector.

        Args:
            batch_size: Maximum number of ``INPUT`` events per ``SendInput`` call.
            inter_batch_delay_s: Small pause between chunks so heavy UI apps do not
                drop rapid Unicode input bursts.
        """
        if batch_size < 2:
            raise ValueError("batch_size must be >= 2.")
        if inter_batch_delay_s < 0:
            raise ValueError("inter_batch_delay_s must be >= 0.")
        self.batch_size = batch_size
        self.inter_batch_delay_s = inter_batch_delay_s

    def _send_events(self, events: list[INPUT]) -> None:
        if not events:
            return
        if sys.platform != "win32":
            raise RuntimeError(
                "Win32TextInjector requires Windows (win32) to call SendInput."
            )

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        send_input = user32.SendInput
        send_input.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
        send_input.restype = wintypes.UINT

        input_size = ctypes.sizeof(INPUT)
        for offset in range(0, len(events), self.batch_size):
            chunk = events[offset : offset + self.batch_size]
            array_type = INPUT * len(chunk)
            c_array = array_type(*chunk)
            sent = send_input(len(chunk), c_array, input_size)
            if sent != len(chunk):
                err_code = ctypes.get_last_error()
                raise RuntimeError(
                    f"Win32 SendInput sent {sent}/{len(chunk)} events "
                    f"(WinError {err_code})."
                )
            if self.inter_batch_delay_s > 0 and offset + self.batch_size < len(events):
                time.sleep(self.inter_batch_delay_s)

    def inject_text(self, text: str) -> None:
        """Inject arbitrary UTF-8 / Vietnamese Unicode text via ``KEYEVENTF_UNICODE``.

        Does not read or overwrite the Windows clipboard.

        Args:
            text: Text string to type into the currently focused window.
        """
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")
        if not text:
            return
        self._send_events(build_text_inputs(text))

    def execute_command(self, cmd: VoiceCommand) -> None:
        """Send virtual-key chord for ``cmd`` to the currently focused window.

        Args:
            cmd: Voice command enum value.
        """
        self._send_events(build_command_inputs(cmd))

    def inject_hotkey(self, keys: Sequence[str]) -> None:
        """Send an arbitrary validated virtual-key chord (e.g. ``('win', 'v')``)."""
        self._send_events(build_hotkey_inputs(keys))

    def replace_text(self, backspaces: int, text: str) -> None:
        """Atomically delete ``backspaces`` characters and type ``text`` via ``SendInput``."""
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")
        self._send_events(build_replace_inputs(backspaces, text))

    def inject_mouse(
        self,
        *,
        dx: int = 0,
        dy: int = 0,
        wheel: int = 0,
        action: str = "",
    ) -> None:
        """Inject relative mouse movement, wheel scroll, and/or button actions."""
        self._send_events(
            build_mouse_inputs(dx=dx, dy=dy, wheel=wheel, action=action)
        )
