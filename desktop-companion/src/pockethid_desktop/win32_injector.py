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
from typing import Protocol, runtime_checkable

from pockethid_desktop.voice_commands import VoiceCommand

# Win32 SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

# Virtual-key codes
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_ESCAPE = 0x1B
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_Z = 0x5A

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
    flags = KEYEVENTF_KEYUP if key_up else 0
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
    )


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
