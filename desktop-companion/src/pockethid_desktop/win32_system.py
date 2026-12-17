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
import logging
from pathlib import Path
import socket
import sys
from typing import Protocol, Sequence, runtime_checkable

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
