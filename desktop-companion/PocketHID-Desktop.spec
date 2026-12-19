# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for PocketHID Desktop Companion (v2.0.0).

Explicitly pins Microsoft Visual C++ 14.40+ runtime DLLs from C:\\Windows\\System32
so stale runtime DLLs (e.g. JDK 22's msvcp140.dll 14.36 or Python's vcruntime140.dll
14.38) can never trigger 0xc0000005 std::mutex ABI crashes in ctranslate2/onnxruntime.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_all

ONE_DIR = os.environ.get("POCKETHID_BUILD_ONEDIR", "0") == "1"
CONSOLE = os.environ.get("POCKETHID_BUILD_CONSOLE", "0") == "1"

REQUIRED_SYSTEM32_VCPP_DLLS = (
    "msvcp140.dll",
    "msvcp140_1.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
)
OPTIONAL_SYSTEM32_VCPP_DLLS = (
    "msvcp140_2.dll",
    "vcruntime140_threads.dll",
)
MIN_VCPP_VERSION = (14, 40, 0, 0)

EXCLUDED_MODULES = [
    "torch",
    "torchvision",
    "torchaudio",
    "triton",
    "tensorflow",
    "scipy",
    "pandas",
    "matplotlib",
    "sklearn",
    "cv2",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "mypy",
    "transformers",
    "diffusers",
    "sympy",
    "numba",
    "llvmlite",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "gi",
    "zmq",
    "clr",
    "clr_loader",
    "pythonnet",
    "bcrypt",
]


def _get_pe_file_version(dll_path: Path) -> tuple[int, int, int, int]:
    """Read Windows PE FileVersion quad via Win32 version.dll."""
    version_dll = ctypes.WinDLL("version", use_last_error=True)
    version_dll.GetFileVersionInfoSizeW.argtypes = (
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    version_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version_dll.GetFileVersionInfoW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    version_dll.GetFileVersionInfoW.restype = wintypes.BOOL
    version_dll.VerQueryValueW.argtypes = (
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    )
    version_dll.VerQueryValueW.restype = wintypes.BOOL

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
    size = version_dll.GetFileVersionInfoSizeW(str(dll_path), ctypes.byref(handle))
    if not size:
        raise RuntimeError(f"Unable to read PE version size for {dll_path}")
    buf = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(str(dll_path), 0, size, buf):
        raise RuntimeError(f"Unable to read PE version info for {dll_path}")
    ptr = ctypes.c_void_p()
    length = wintypes.UINT(0)
    if not version_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
        raise RuntimeError(f"VerQueryValueW failed for {dll_path}")
    info = ctypes.cast(ptr, ctypes.POINTER(_FixedFileInfo)).contents
    return (
        (info.dwFileVersionMS >> 16) & 0xFFFF,
        info.dwFileVersionMS & 0xFFFF,
        (info.dwFileVersionLS >> 16) & 0xFFFF,
        info.dwFileVersionLS & 0xFFFF,
    )


def _enforce_system32_vcpp_binaries(
    analysis_binaries: list[tuple[str, str, str]],
) -> list[tuple[str, str, str]]:
    """Strip stale/JDK VC++ DLLs and pin C:\\Windows\\System32 (>= 14.40) DLLs."""
    if sys.platform != "win32":
        return analysis_binaries

    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    pinned_names = {
        name.lower()
        for name in (*REQUIRED_SYSTEM32_VCPP_DLLS, *OPTIONAL_SYSTEM32_VCPP_DLLS)
    }

    cleaned: list[tuple[str, str, str]] = []
    present_optional: set[str] = set()

    for dest, src, typecode in analysis_binaries:
        dest_norm = dest.replace("/", "\\")
        dest_lower = dest_norm.lower()
        src_lower = src.replace("/", "\\").lower()

        # Never allow any VC++ runtime DLL sourced from a Java / JDK directory
        if (
            ("msvcp140" in dest_lower or "vcruntime140" in dest_lower)
            and ("\\java\\" in src_lower or "\\jdk" in src_lower or "\\jre" in src_lower)
        ):
            raise RuntimeError(
                f"Refusing to bundle stale Java/JDK VC++ runtime DLL: {dest} -> {src}"
            )

        # Strip root-level VC++ DLLs so we re-add verified System32 versions cleanly
        if "\\" not in dest_norm and dest_lower in pinned_names:
            if dest_lower in {n.lower() for n in OPTIONAL_SYSTEM32_VCPP_DLLS}:
                present_optional.add(dest_lower)
            continue

        cleaned.append((dest, src, typecode))

    # Re-add verified System32 DLLs (version >= 14.40)
    to_pin = list(REQUIRED_SYSTEM32_VCPP_DLLS) + [
        name for name in OPTIONAL_SYSTEM32_VCPP_DLLS if name.lower() in present_optional
    ]
    for dll_name in to_pin:
        sys_dll = system32 / dll_name
        if not sys_dll.is_file():
            raise RuntimeError(
                f"Required VC++ runtime DLL not found in System32: {sys_dll}. "
                "Install Microsoft Visual C++ Redistributable 2015-2022 (>= 14.40)."
            )
        ver = _get_pe_file_version(sys_dll)
        if ver < MIN_VCPP_VERSION:
            raise RuntimeError(
                f"System32 DLL {sys_dll} has version {ver}, below required {MIN_VCPP_VERSION}."
            )
        cleaned.append((dll_name, str(sys_dll), "BINARY"))

    return cleaned


ICON_FILE = "assets/pockethid.ico"
datas = [(ICON_FILE, "assets")]
binaries = []
hiddenimports = ["pystray._win32", "PIL._tkinter_finder", "PIL.ImageTk"]

for pkg in ("faster_whisper", "ctranslate2", "tokenizers", "sounddevice", "qrcode"):
    tmp_datas, tmp_binaries, tmp_hidden = collect_all(pkg)
    datas += tmp_datas
    binaries += tmp_binaries
    hiddenimports += tmp_hidden

a = Analysis(
    ["src/pockethid_desktop/__main__.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
    optimize=0,
)

a.binaries = _enforce_system32_vcpp_binaries(a.binaries)

pyz = PYZ(a.pure)

if ONE_DIR:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="PocketHID-Desktop",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
        icon=ICON_FILE,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="PocketHID-Desktop",
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="PocketHID-Desktop",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=CONSOLE,
        icon=ICON_FILE,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
