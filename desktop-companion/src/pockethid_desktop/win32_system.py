"""Windows system integration helpers for PocketHID Desktop Companion.

Provides:
- Per-user Windows startup auto-start management via ``winreg``
  (``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``) with an
  injectable registry adapter for deterministic unit tests.
- Local primary Windows Bluetooth adapter MAC discovery via
  ``BluetoothAPIs.dll`` (``BluetoothFindFirstRadio`` / ``BluetoothGetRadioInfo``).
- PC display name resolution and frozen/source asset path lookup.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import logging
from pathlib import Path
import socket
import sys
from typing import Any, Protocol, Sequence, runtime_checkable
import unicodedata

logger = logging.getLogger(__name__)

STARTUP_REG_SUBKEY: str = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_REG_VALUE_NAME: str = "PocketHIDDesktop"

_BLUETOOTH_MAX_NAME_SIZE: int = 248
_ERROR_SUCCESS: int = 0


@runtime_checkable
class StartupRegistryAdapter(Protocol):
    """Minimal registry interface for dependency-injected startup tests."""

    def get_value(self, subkey: str, value_name: str) -> str | None:
        """Read a string value from HKCU, or return None if absent."""
        ...

    def set_value(self, subkey: str, value_name: str, value: str) -> None:
        """Write a REG_SZ string value under HKCU."""
        ...

    def delete_value(self, subkey: str, value_name: str) -> None:
        """Delete a value under HKCU (no-op if already absent)."""
        ...


class _WinRegStartupAdapter:
    """Production ``StartupRegistryAdapter`` backed by Windows ``winreg`` (HKCU)."""

    def get_value(self, subkey: str, value_name: str) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ
            ) as key:
                value, _reg_type = winreg.QueryValueEx(key, value_name)
                return str(value) if value is not None else None
        except FileNotFoundError:
            return None

    def set_value(self, subkey: str, value_name: str, value: str) -> None:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value)

    def delete_value(self, subkey: str, value_name: str) -> None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, value_name)
        except FileNotFoundError:
            return


def get_startup_command(exe_path: str | None = None) -> str:
    """Build the Windows Run registry command string for PocketHID Desktop.

    Args:
        exe_path: Optional explicit executable path override.

    Returns:
        Quoted command string pointing either to the packaged ``.exe`` or
        ``"<python>" -m pockethid_desktop`` when running from source.
    """
    if exe_path is not None:
        clean_exe = exe_path.strip().strip('"')
        if not clean_exe:
            raise ValueError("exe_path must not be blank when provided.")
        return f'"{clean_exe}"'

    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        if exe.name.lower() == "pockethid-service.exe":
            # When running as the bundled Tauri sidecar inside `service/`, register
            # the parent Tauri GUI executable instead of the headless service binary.
            shell_exe = exe.parent.parent / "PocketHID-Desktop.exe"
            if shell_exe.is_file():
                return f'"{shell_exe}"'
        return f'"{sys.executable}"'
    return f'"{sys.executable}" -m pockethid_desktop'


def is_startup_enabled(
    *,
    value_name: str = STARTUP_REG_VALUE_NAME,
    registry: StartupRegistryAdapter | None = None,
) -> bool:
    """Return True if PocketHID Desktop is registered in HKCU Run auto-start.

    Safely returns ``False`` on non-Windows platforms or registry read errors.
    """
    if registry is None:
        if sys.platform != "win32":
            return False
        registry = _WinRegStartupAdapter()

    try:
        current = registry.get_value(STARTUP_REG_SUBKEY, value_name)
    except OSError:
        logger.debug("Failed to query Windows startup registry entry", exc_info=True)
        return False
    return bool(current and current.strip())


def set_startup_enabled(
    enabled: bool,
    *,
    exe_path: str | None = None,
    value_name: str = STARTUP_REG_VALUE_NAME,
    registry: StartupRegistryAdapter | None = None,
) -> bool:
    """Enable or disable per-user Windows auto-start in HKCU Run.

    Args:
        enabled: ``True`` to register auto-start, ``False`` to remove it.
        exe_path: Optional executable path override when enabling.
        value_name: Registry value name (default ``"PocketHIDDesktop"``).
        registry: Optional injectable registry adapter for unit tests.

    Returns:
        ``True`` if the registry update succeeded, ``False`` on non-Windows or
        when the registry write/delete failed.
    """
    if registry is None:
        if sys.platform != "win32":
            return False
        registry = _WinRegStartupAdapter()

    try:
        if enabled:
            cmd = get_startup_command(exe_path=exe_path)
            registry.set_value(STARTUP_REG_SUBKEY, value_name, cmd)
        else:
            registry.delete_value(STARTUP_REG_SUBKEY, value_name)
        return True
    except OSError:
        logger.warning(
            "Failed to update Windows startup registry entry (enabled=%s)",
            enabled,
            exc_info=True,
        )
        return False


def format_bt_mac_bytes(rg_bytes: bytes | Sequence[int]) -> str:
    """Format little-endian 6-byte Windows ``BLUETOOTH_ADDRESS.rgBytes`` as MAC.

    Reverses byte order ``[5..0]`` into canonical uppercase colon-separated
    ``"AA:BB:CC:DD:EE:FF"``. Returns ``""`` if length != 6, any byte is outside
    ``0..255``, or all 6 bytes are zero.
    """
    try:
        values = list(rg_bytes)
    except TypeError:
        return ""
    if len(values) != 6:
        return ""

    cleaned: list[int] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, int):
            return ""
        if not (0 <= item <= 255):
            return ""
        cleaned.append(item)

    if all(b == 0 for b in cleaned):
        return ""

    return ":".join(f"{b:02X}" for b in reversed(cleaned))


class _BLUETOOTH_FIND_RADIO_PARAMS(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD)]


class _BLUETOOTH_ADDRESS(ctypes.Union):
    _fields_ = [
        ("ullLong", ctypes.c_uint64),
        ("rgBytes", ctypes.c_ubyte * 6),
    ]


class _BLUETOOTH_RADIO_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("address", _BLUETOOTH_ADDRESS),
        ("szName", ctypes.c_wchar * _BLUETOOTH_MAX_NAME_SIZE),
        ("ulClassofDevice", wintypes.ULONG),
        ("lmpSubversion", wintypes.USHORT),
        ("manufacturer", wintypes.USHORT),
    ]


def get_local_bluetooth_mac() -> str:
    """Read the primary local Windows Bluetooth adapter MAC via ``BluetoothAPIs.dll``.

    Returns canonical uppercase ``"AA:BB:CC:DD:EE:FF"`` on success, or ``""``
    safely on non-Windows platforms, missing adapters, or any Win32 API error.
    """
    if sys.platform != "win32":
        return ""

    h_find: int | None = None
    h_radio = wintypes.HANDLE()
    bt_api: ctypes.WinDLL | None = None
    kernel32: ctypes.WinDLL | None = None

    try:
        bt_api = ctypes.WinDLL("BluetoothAPIs.dll", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        bt_api.BluetoothFindFirstRadio.argtypes = (
            ctypes.POINTER(_BLUETOOTH_FIND_RADIO_PARAMS),
            ctypes.POINTER(wintypes.HANDLE),
        )
        bt_api.BluetoothFindFirstRadio.restype = ctypes.c_void_p

        bt_api.BluetoothGetRadioInfo.argtypes = (
            wintypes.HANDLE,
            ctypes.POINTER(_BLUETOOTH_RADIO_INFO),
        )
        bt_api.BluetoothGetRadioInfo.restype = wintypes.DWORD

        bt_api.BluetoothFindRadioClose.argtypes = (ctypes.c_void_p,)
        bt_api.BluetoothFindRadioClose.restype = wintypes.BOOL

        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL

        params = _BLUETOOTH_FIND_RADIO_PARAMS(
            dwSize=ctypes.sizeof(_BLUETOOTH_FIND_RADIO_PARAMS)
        )
        h_find = bt_api.BluetoothFindFirstRadio(
            ctypes.byref(params), ctypes.byref(h_radio)
        )
        if not h_find or not h_radio.value:
            return ""

        radio_info = _BLUETOOTH_RADIO_INFO()
        radio_info.dwSize = ctypes.sizeof(_BLUETOOTH_RADIO_INFO)
        rc = int(bt_api.BluetoothGetRadioInfo(h_radio, ctypes.byref(radio_info)))
        if rc != _ERROR_SUCCESS:
            logger.debug("BluetoothGetRadioInfo failed with code %d", rc)
            return ""

        return format_bt_mac_bytes(bytes(radio_info.address.rgBytes))
    except Exception:
        logger.debug("Local Bluetooth MAC discovery failed", exc_info=True)
        return ""
    finally:
        if h_radio.value and kernel32 is not None:
            try:
                kernel32.CloseHandle(h_radio)
            except Exception:
                pass
        if h_find and bt_api is not None:
            try:
                bt_api.BluetoothFindRadioClose(h_find)
            except Exception:
                pass


def get_pc_display_name() -> str:
    """Return a clean human-readable display name for this Windows PC."""
    try:
        name = socket.gethostname().strip()
    except OSError:
        name = ""
    return name or "PocketHID PC"


def get_foreground_window_hwnd() -> int:
    """Return the Win32 HWND of the current active foreground window.

    Safely returns ``0`` on non-Windows platforms, when no window is focused,
    or on any Win32 API error.
    """
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        return int(hwnd or 0)
    except Exception:
        logger.debug("Failed to read foreground window HWND", exc_info=True)
        return 0


class _CaretRect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", _CaretRect),
    ]


def get_foreground_focus_token() -> tuple[int, int, int, int]:
    """Return ``(top_hwnd, focus_hwnd, caret_hwnd, caret_top)`` for focus/caret guards.

    Detects switching input controls or moving the caret to another line inside
    the same top-level window when Win32 exposes child focus / caret metadata.
    Returns ``(0, 0, 0, 0)`` on non-Windows or if unavailable.
    """
    if sys.platform != "win32":
        return (0, 0, 0, 0)
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return (0, 0, 0, 0)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        if not tid:
            return (int(hwnd), 0, 0, 0)
        info = _GuiThreadInfo()
        info.cbSize = ctypes.sizeof(_GuiThreadInfo)
        user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(_GuiThreadInfo))
        user32.GetGUIThreadInfo.restype = wintypes.BOOL
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return (int(hwnd), 0, 0, 0)
        return (
            int(hwnd),
            int(info.hwndFocus or 0),
            int(info.hwndCaret or 0),
            int(info.rcCaret.top),
        )
    except Exception:
        logger.debug("Failed to read foreground focus token", exc_info=True)
        return (0, 0, 0, 0)


_GWL_STYLE: int = -16
_ES_PASSWORD: int = 0x0020
_EM_GETSEL: int = 0x00B0
_EM_GETLINE: int = 0x00C4
_EM_LINEINDEX: int = 0x00BB
_EM_LINELENGTH: int = 0x00C1
_EM_LINEFROMCHAR: int = 0x00C9
_WM_GETTEXT: int = 0x000D
_WM_GETTEXTLENGTH: int = 0x000E
_SMTO_ABORTIFHUNG: int = 0x0002
_MAX_EDIT_TAIL_U16: int = 1024
_MAX_EDIT_LINE_U16: int = 4096
_MAX_RICHEDIT_TEXT_U16: int = 65536


def _get_win32_edit_class(user32: Any, hwnd: int) -> str:
    """Return lowercased class name for non-password Win32 Edit/RichEdit controls, else ''."""
    if not hwnd:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        user32.GetClassNameW.restype = ctypes.c_int
        copied = int(user32.GetClassNameW(hwnd, buf, 64))
        if copied <= 0:
            return ""
        cls_lower = buf.value.strip().lower()
        if cls_lower != "edit" and not cls_lower.startswith("richedit"):
            return ""
        user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetWindowLongW.restype = ctypes.c_long
        style = int(user32.GetWindowLongW(hwnd, _GWL_STYLE))
        if (style & _ES_PASSWORD) != 0:
            return ""
        return cls_lower
    except Exception:
        return ""


def _is_non_password_win32_edit(user32: Any, hwnd: int) -> bool:
    """Return True only for classic non-password Win32 Edit/RichEdit controls."""
    return bool(_get_win32_edit_class(user32, hwnd))


def get_foreground_edit_tail_digest(
    expected_hwnd: int,
    expected_focus: int,
    sel_end_u16: int,
    u16_count: int,
) -> str | None:
    """Return SHA-256 hex digest of the NFC tail slice ending at ``sel_end_u16``.

    Uses only Windows-marshaled messages (``EM_GETLINE`` on classic ``Edit``,
    bounded ``WM_GETTEXT`` on ``RichEdit``) on non-password controls — never
    uses cross-process raw pointers, never logs or stores plaintext, and returns
    ``None`` whenever exact text content cannot be verified (fail closed).
    """
    if sys.platform != "win32":
        return None
    if not expected_hwnd or not expected_focus:
        return None
    if u16_count < 0 or u16_count > _MAX_EDIT_TAIL_U16 or sel_end_u16 < u16_count:
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = int(user32.GetForegroundWindow() or 0)
        if hwnd != int(expected_hwnd):
            return None
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        if not tid:
            return None
        info = _GuiThreadInfo()
        info.cbSize = ctypes.sizeof(_GuiThreadInfo)
        user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(_GuiThreadInfo))
        user32.GetGUIThreadInfo.restype = wintypes.BOOL
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return None
        focus_hwnd = int(info.hwndFocus or 0)
        if focus_hwnd != int(expected_focus):
            return None
        cls_lower = _get_win32_edit_class(user32, focus_hwnd)
        if not cls_lower:
            return None
        if u16_count == 0:
            return hashlib.sha256(b"").hexdigest()

        user32.SendMessageTimeoutW.argtypes = (
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        )
        user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

        def _send(msg: int, wparam: int, lparam: int) -> tuple[bool, int]:
            res = ctypes.c_size_t(0)
            ok = user32.SendMessageTimeoutW(
                focus_hwnd, msg, wparam, lparam, _SMTO_ABORTIFHUNG, 50, ctypes.byref(res)
            )
            return bool(ok), int(res.value)

        if cls_lower == "edit":
            ok, line_idx = _send(_EM_LINEFROMCHAR, sel_end_u16, 0)
            if not ok:
                return None
            ok, line_start = _send(_EM_LINEINDEX, line_idx, 0)
            if not ok or line_start < 0 or sel_end_u16 < line_start:
                return None
            offset_in_line = sel_end_u16 - line_start
            if offset_in_line < u16_count or offset_in_line > _MAX_EDIT_LINE_U16:
                return None
            ok, line_len = _send(_EM_LINELENGTH, sel_end_u16, 0)
            if not ok or line_len > _MAX_EDIT_LINE_U16:
                return None
            cap = max(offset_in_line, line_len) + 2
            buf = ctypes.create_unicode_buffer(cap)
            ctypes.cast(buf, ctypes.POINTER(wintypes.WORD))[0] = min(cap, 65535)
            ok, copied = _send(_EM_GETLINE, line_idx, ctypes.addressof(buf))
            if not ok or copied < offset_in_line:
                return None
            line_u16 = "".join(buf[:copied]).encode("utf-16-le")
            end_b = offset_in_line * 2
            start_b = end_b - u16_count * 2
            if start_b < 0 or end_b > len(line_u16):
                return None
            tail_str = line_u16[start_b:end_b].decode("utf-16-le", errors="strict")
        else:
            ok, total_len = _send(_WM_GETTEXTLENGTH, 0, 0)
            if not ok or total_len < sel_end_u16 or total_len > _MAX_RICHEDIT_TEXT_U16:
                return None
            cap = total_len + 2
            buf = ctypes.create_unicode_buffer(cap)
            ok, copied = _send(_WM_GETTEXT, cap, ctypes.addressof(buf))
            if not ok or copied < sel_end_u16:
                return None
            all_u16 = "".join(buf[:copied]).encode("utf-16-le")
            end_b = sel_end_u16 * 2
            start_b = end_b - u16_count * 2
            if start_b < 0 or end_b > len(all_u16):
                return None
            tail_str = all_u16[start_b:end_b].decode("utf-16-le", errors="strict")

        tail_nfc = unicodedata.normalize("NFC", tail_str)
        return hashlib.sha256(tail_nfc.encode("utf-8")).hexdigest()
    except Exception:
        logger.debug("Failed to read foreground edit tail digest", exc_info=True)
        return None


def get_foreground_region_token() -> tuple[int, int, int, int, int, int, int, int]:
    """Return ``(top_hwnd, focus_hwnd, caret_hwnd, caret_top, caret_left, caret_right, sel_start, sel_end)``.

    Extends ``get_foreground_focus_token()`` with horizontal caret coordinates
    (``rcCaret.left``, ``rcCaret.right``) and integer-only ``EM_GETSEL`` offsets
    on classic non-password Win32 ``Edit``/``RichEdit`` controls (never reads text).
    When exact selection offsets cannot be verified (e.g. Chromium/Electron/custom
    editors), ``sel_start`` and ``sel_end`` are ``-1`` so experimental Live-Type
    fails closed instead of emitting unsafe Backspaces.
    """
    if sys.platform != "win32":
        return (0, 0, 0, 0, 0, 0, -1, -1)
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return (0, 0, 0, 0, 0, 0, -1, -1)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        if not tid:
            return (int(hwnd), 0, 0, 0, 0, 0, -1, -1)
        info = _GuiThreadInfo()
        info.cbSize = ctypes.sizeof(_GuiThreadInfo)
        user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(_GuiThreadInfo))
        user32.GetGUIThreadInfo.restype = wintypes.BOOL
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return (int(hwnd), 0, 0, 0, 0, 0, -1, -1)
        focus_hwnd = int(info.hwndFocus or 0)
        caret_hwnd = int(info.hwndCaret or 0)
        sel_start = -1
        sel_end = -1
        if focus_hwnd and _is_non_password_win32_edit(user32, focus_hwnd):
            start_val = wintypes.DWORD(0)
            end_val = wintypes.DWORD(0)
            result = ctypes.c_size_t(0)
            user32.SendMessageTimeoutW.argtypes = (
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
                wintypes.UINT,
                wintypes.UINT,
                ctypes.POINTER(ctypes.c_size_t),
            )
            user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
            ok = user32.SendMessageTimeoutW(
                focus_hwnd,
                _EM_GETSEL,
                ctypes.addressof(start_val),
                ctypes.addressof(end_val),
                _SMTO_ABORTIFHUNG,
                50,
                ctypes.byref(result),
            )
            if ok:
                sel_start = int(start_val.value)
                sel_end = int(end_val.value)
        return (
            int(hwnd),
            focus_hwnd,
            caret_hwnd,
            int(info.rcCaret.top),
            int(info.rcCaret.left),
            int(info.rcCaret.right),
            sel_start,
            sel_end,
        )
    except Exception:
        logger.debug("Failed to read foreground region token", exc_info=True)
        return (0, 0, 0, 0, 0, 0, -1, -1)


def get_foreground_window_title(max_chars: int = 64) -> str:
    """Return the title of the current active foreground window (local-only, 0 MB).

    Used by ``DomainContextWindow`` to give the local Tiny LLM lightweight
    context about the app being typed into (e.g. ``"VS Code"``, ``"Zalo"``,
    ``"Chrome"``). Safely returns ``""`` on non-Windows platforms or API errors.
    """
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""

        user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""

        buf_len = min(length + 1, 256)
        buf = ctypes.create_unicode_buffer(buf_len)
        user32.GetWindowTextW.argtypes = (
            wintypes.HWND,
            wintypes.LPWSTR,
            ctypes.c_int,
        )
        user32.GetWindowTextW.restype = ctypes.c_int
        copied = int(user32.GetWindowTextW(hwnd, buf, buf_len))
        if copied <= 0:
            return ""
        title = " ".join(buf.value.strip().split())
        if max_chars > 0 and len(title) > max_chars:
            return title[: max_chars - 1].rstrip() + "…"
        return title
    except Exception:
        logger.debug("Failed to read foreground window title", exc_info=True)
        return ""


_NON_TEXT_SHELL_CLASSES: frozenset[str] = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
    }
)


def get_foreground_window_class() -> str:
    """Return the Win32 window class name of the active foreground window (or ``""``)."""
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW.argtypes = (
            wintypes.HWND,
            wintypes.LPWSTR,
            ctypes.c_int,
        )
        user32.GetClassNameW.restype = ctypes.c_int
        copied = int(user32.GetClassNameW(hwnd, buf, 128))
        return buf.value.strip() if copied > 0 else ""
    except Exception:
        logger.debug("Failed to read foreground window class", exc_info=True)
        return ""


def is_non_text_shell_window(window_class: str | None = None) -> bool:
    """Return True if the foreground window is Windows Desktop/Taskbar (no text field).

    Used to guard long dictations from typing stray letters into Desktop icons
    and instead preserve them cleanly in ``TranscriptHistory`` + clipboard fallback.
    """
    if window_class is None:
        if sys.platform != "win32":
            return False
        hwnd = get_foreground_window_hwnd()
        if hwnd == 0:
            return True
        cls_name = get_foreground_window_class()
    else:
        cls_name = window_class.strip()
    return cls_name in _NON_TEXT_SHELL_CLASSES


def resolve_asset_path(relative_path: str) -> Path:
    """Resolve an asset path (e.g. ``"assets/pockethid.ico"``) in frozen or source mode."""
    clean_rel = Path(relative_path)
    if clean_rel.is_absolute():
        return clean_rel

    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / clean_rel)
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / clean_rel)
        candidates.append(exe_dir / "_internal" / clean_rel)

    # Source tree: desktop-companion/src/pockethid_desktop/win32_system.py -> parents[2]
    source_root = Path(__file__).resolve().parents[2]
    candidates.append(source_root / clean_rel)

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else clean_rel


# ---------------------------------------------------------------------------
# Hardware Telemetry Helpers (stdlib ctypes only, zero extra dependencies)
# ---------------------------------------------------------------------------


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def get_process_memory_mb() -> float:
    """Return current process working-set RAM usage in MB via Win32 PSAPI/Kernel32.

    Safely returns ``0.0`` on non-Windows platforms or API errors.
    """
    if sys.platform != "win32":
        return 0.0
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = ()
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        h_proc = kernel32.GetCurrentProcess()

        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)

        get_mem_info = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if get_mem_info is None:
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            get_mem_info = psapi.GetProcessMemoryInfo

        get_mem_info.argtypes = (
            wintypes.HANDLE,
            ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        )
        get_mem_info.restype = wintypes.BOOL

        ok = bool(get_mem_info(h_proc, ctypes.byref(counters), counters.cb))
        if not ok:
            return 0.0
        return round(float(counters.WorkingSetSize) / (1024.0 * 1024.0), 1)
    except Exception:
        logger.debug("Failed to read process memory info", exc_info=True)
        return 0.0


def get_system_memory_info() -> dict[str, float]:
    """Return system physical RAM usage via Win32 ``GlobalMemoryStatusEx``.

    Returns ``{"total_gb": float, "used_gb": float, "used_pct": float}`` with
    zeros on non-Windows platforms or API errors.
    """
    fallback = {"total_gb": 0.0, "used_gb": 0.0, "used_pct": 0.0}
    if sys.platform != "win32":
        return fallback
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(_MEMORYSTATUSEX),)
        kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL

        status = _MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return fallback

        total_bytes = int(status.ullTotalPhys)
        avail_bytes = int(status.ullAvailPhys)
        used_bytes = max(0, total_bytes - avail_bytes)
        gb_div = float(1024 ** 3)
        total_gb = round(total_bytes / gb_div, 2)
        used_gb = round(used_bytes / gb_div, 2)
        used_pct = (
            round((used_bytes / float(total_bytes)) * 100.0, 1)
            if total_bytes > 0
            else float(status.dwMemoryLoad)
        )
        return {
            "total_gb": total_gb,
            "used_gb": used_gb,
            "used_pct": used_pct,
        }
    except Exception:
        logger.debug("Failed to read system memory info", exc_info=True)
        return fallback


def get_laptop_battery_info() -> dict[str, Any]:
    """Return laptop battery state via Win32 ``GetSystemPowerStatus``.

    Returns ``{"battery_pct": int, "charging": bool, "has_battery": bool}``,
    where ``battery_pct`` is ``-1`` on desktops without a battery or non-Windows.
    """
    fallback: dict[str, Any] = {
        "battery_pct": -1,
        "charging": False,
        "has_battery": False,
    }
    if sys.platform != "win32":
        return fallback
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetSystemPowerStatus.argtypes = (
            ctypes.POINTER(_SYSTEM_POWER_STATUS),
        )
        kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

        status = _SYSTEM_POWER_STATUS()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return fallback

        battery_flag = int(status.BatteryFlag)
        pct_raw = int(status.BatteryLifePercent)
        no_battery = bool(battery_flag & 128) or battery_flag == 255 or pct_raw == 255
        if no_battery or not (0 <= pct_raw <= 100):
            return fallback

        charging = bool(int(status.ACLineStatus) == 1 or (battery_flag & 8))
        return {
            "battery_pct": pct_raw,
            "charging": charging,
            "has_battery": True,
        }
    except Exception:
        logger.debug("Failed to read laptop battery status", exc_info=True)
        return fallback
