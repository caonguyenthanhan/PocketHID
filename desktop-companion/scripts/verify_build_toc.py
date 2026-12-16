"""Post-build PyInstaller TOC verifier for VC++ 14.40+ ABI safety.

Inspects PyInstaller's ``Analysis-00.toc`` and final package TOC (``PKG-00.toc``
or ``COLLECT-00.toc``) and fails with a non-zero exit code if:
- Any ``msvcp140*`` or ``vcruntime140*`` DLL was sourced from a Java/JDK/JRE path.
- Any bundled VC++ runtime DLL has PE FileVersion below ``14.40.0.0``.
- Any of the 4 required System32 VC++ DLLs (``msvcp140.dll``, ``msvcp140_1.dll``,
  ``vcruntime140.dll``, ``vcruntime140_1.dll``) is missing or not from System32.
"""

from __future__ import annotations

import ast
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
from typing import Any

REQUIRED_VCPP_DLLS: frozenset[str] = frozenset(
    {
        "msvcp140.dll",
        "msvcp140_1.dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
    }
)
MIN_VCPP_VERSION: tuple[int, int, int, int] = (14, 40, 0, 0)


def find_vcpp_entries(obj: Any) -> list[tuple[str, str, str]]:
    """Recursively locate all ``(dest, src, typecode)`` tuples for VC++ runtime DLLs."""
    out: list[tuple[str, str, str]] = []
    if (
        isinstance(obj, tuple)
        and len(obj) == 3
        and all(isinstance(item, str) for item in obj)
    ):
        dest_lower = obj[0].replace("/", "\\").lower()
        if "msvcp140" in dest_lower or "vcruntime140" in dest_lower:
            out.append((obj[0], obj[1], obj[2]))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            out.extend(find_vcpp_entries(item))
    elif isinstance(obj, dict):
        for val in obj.values():
            out.extend(find_vcpp_entries(val))
    return out


def get_pe_file_version(dll_path: str) -> tuple[int, int, int, int]:
    """Read PE FileVersion quad via Win32 ``version.dll``."""
    ver_dll = ctypes.WinDLL("version", use_last_error=True)
    ver_dll.GetFileVersionInfoSizeW.argtypes = (
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    ver_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    ver_dll.GetFileVersionInfoW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    ver_dll.GetFileVersionInfoW.restype = wintypes.BOOL
    ver_dll.VerQueryValueW.argtypes = (
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    )
    ver_dll.VerQueryValueW.restype = wintypes.BOOL

    class _FixedFileInfo(ctypes.Structure):
        _fields_ = [
            ("dwSignature", wintypes.DWORD),
            ("dwStrucVersion", wintypes.DWORD),
            ("dwFileVersionMS", wintypes.DWORD),
            ("dwFileVersionLS", wintypes.DWORD),
            ("dwProductVersionMS", wintypes.DWORD),
            ("dwProductVersionLS", wintypes.DWORD),
            ("dwFileFlagsMask", wintypes.DWORD),
            ("dwFileFlags", wintypes.DWORD),
            ("dwFileOS", wintypes.DWORD),
            ("dwFileType", wintypes.DWORD),
            ("dwFileSubtype", wintypes.DWORD),
            ("dwFileDateMS", wintypes.DWORD),
            ("dwFileDateLS", wintypes.DWORD),
        ]

    handle = wintypes.DWORD(0)
    size = ver_dll.GetFileVersionInfoSizeW(dll_path, ctypes.byref(handle))
    if not size:
        raise RuntimeError(f"Cannot read PE version size for {dll_path}")
    buf = ctypes.create_string_buffer(size)
    if not ver_dll.GetFileVersionInfoW(dll_path, 0, size, buf):
        raise RuntimeError(f"Cannot read PE version info for {dll_path}")
    ptr = ctypes.c_void_p()
    length = wintypes.UINT(0)
    if not ver_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
        raise RuntimeError(f"VerQueryValueW failed for {dll_path}")
    info = ctypes.cast(ptr, ctypes.POINTER(_FixedFileInfo)).contents
    return (
        (info.dwFileVersionMS >> 16) & 0xFFFF,
        info.dwFileVersionMS & 0xFFFF,
        (info.dwFileVersionLS >> 16) & 0xFFFF,
        info.dwFileVersionLS & 0xFFFF,
    )


def _is_java_path(path_str: str) -> bool:
    norm = path_str.replace("/", "\\").lower()
    return "\\java\\" in norm or "\\jdk" in norm or "\\jre" in norm


def verify_tocs(analysis_toc: Path, package_toc: Path) -> None:
    """Validate Analysis and Package TOCs; raise RuntimeError on any ABI violation."""
    sys32_prefix = (
        str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32").lower()
        + "\\"
    )

    # 1. Analysis-00.toc must not contain ANY Java/JDK VC++ DLL
    analysis_data = ast.literal_eval(analysis_toc.read_text(encoding="utf-8"))
    for dest, src, _ in find_vcpp_entries(analysis_data):
        if _is_java_path(src):
            raise RuntimeError(
                f"AUDIT FAILED: Java/JDK VC++ DLL found in {analysis_toc.name}: {dest} -> {src}"
            )

    # 2. Package TOC (PKG-00.toc or COLLECT-00.toc) must have all 4 System32 DLLs >= 14.40
    pkg_data = ast.literal_eval(package_toc.read_text(encoding="utf-8"))
    found_required: dict[str, tuple[str, tuple[int, int, int, int]]] = {}

    for dest, src, _ in find_vcpp_entries(pkg_data):
        dest_norm = dest.replace("/", "\\")
        dest_lower = dest_norm.lower()
        src_lower = src.replace("/", "\\").lower()

        if _is_java_path(src):
            raise RuntimeError(
                f"AUDIT FAILED: Java/JDK VC++ DLL found in {package_toc.name}: {dest} -> {src}"
            )

        ver = get_pe_file_version(src)
        if ver < MIN_VCPP_VERSION:
            raise RuntimeError(
                f"AUDIT FAILED: Stale VC++ DLL (< 14.40) in {package_toc.name}: "
                f"{dest} -> {src} (version={'.'.join(map(str, ver))})"
            )

        if "\\" not in dest_norm and dest_lower in REQUIRED_VCPP_DLLS:
            if not src_lower.startswith(sys32_prefix):
                raise RuntimeError(
                    f"AUDIT FAILED: {dest} was not sourced from System32: {src}"
                )
            found_required[dest_lower] = (src, ver)

        print(f"    VERIFIED {dest} -> {src} ({'.'.join(map(str, ver))})")

    missing = sorted(REQUIRED_VCPP_DLLS - set(found_required.keys()))
    if missing:
        raise RuntimeError(
            f"AUDIT FAILED: Missing required System32 VC++ DLLs in {package_toc.name}: {missing}"
        )


def main(argv: list[str]) -> int:
    """CLI entrypoint: ``verify_build_toc.py <Analysis-00.toc> <PKG-or-COLLECT-00.toc>``."""
    if len(argv) != 3:
        print(
            "Usage: verify_build_toc.py <Analysis-00.toc> <PKG-00.toc|COLLECT-00.toc>",
            file=sys.stderr,
        )
        return 2
    try:
        verify_tocs(Path(argv[1]), Path(argv[2]))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
