"""Non-activating floating microphone pill, pairing settings dialog, and system tray UI.

Key UX guarantees:
- ``FloatingMicPill`` applies Windows ``WS_EX_NOACTIVATE`` + ``WS_EX_TOOLWINDOW``
  so showing or clicking the pill NEVER steals keyboard focus from the user's
  active editor, browser, or chat window.
- A dedicated left drag grip (``⋮⋮``) moves the pill, while the entire main
  ``Ghi âm`` button triggers Record/Stop immediately on 1 click (ZERO drag
  threshold eating clicks).
- Clicking ``⚙`` opens the "Kết nối điện thoại & Cài đặt" dialog showing
  zero-setup Bluetooth Direct status at the top, trailing-space toggle,
  mic/language selectors, and optional Wi-Fi LAN pairing below.
- ``TrayApp`` renders its status icon programmatically with ``Pillow`` (zero
  external image files required) and runs ``pystray`` detached alongside Tkinter's
  main loop.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
from pathlib import Path
import queue
import sys
import time
from typing import Any, Callable

from pockethid_desktop import __version__
from pockethid_desktop.app import AppState, ControllerEvent, DesktopCompanionController
from pockethid_desktop.audio_recorder import list_input_devices
from pockethid_desktop.config import (
    PHOWHISPER_LARGE_MODEL,
    PHOWHISPER_MEDIUM_MODEL,
    PHOWHISPER_SMALL_MODEL,
    RECOMMENDED_TINY_AI_MODELS,
    RECOMMENDED_WHISPER_MODELS,
    TINY_AI_MEDIUM_MODEL,
    TINY_AI_SMALL_MODEL,
    default_log_path,
    generate_lan_token,
    get_local_lan_ip,
    save_config,
)
from pockethid_desktop.context_glossary import (
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
)
from pockethid_desktop.iphone_pwa import build_iphone_pwa_url
from pockethid_desktop.pairing_qr import (
    build_pairing_uri,
    render_pairing_qr_image,
)
from pockethid_desktop.win32_system import (
    get_local_bluetooth_mac,
    get_pc_display_name,
    is_startup_enabled,
    resolve_asset_path,
    set_startup_enabled,
)

logger = logging.getLogger(__name__)

# Win32 extended window style constants
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

_STATE_COLORS: dict[AppState, str] = {
    AppState.IDLE: "#22C55E",
    AppState.RECORDING: "#EF4444",
    AppState.TRANSCRIBING: "#F59E0B",
    AppState.ERROR: "#F97316",
}
_PC_IDLE_DOT_COLOR = "#22D3EE"
_RECORDING_PULSE_ALT = "#FCA5A5"

_PILL_BG = "#18181B"
_PILL_BG_HOVER = "#27272A"
_PILL_REC_BG = "#450A0A"
_PILL_REC_HOVER = "#7F1D1D"
_PILL_BORDER = "#3F3F46"
_PILL_BORDER_REC_PHONE = "#06B6D4"
_PILL_BORDER_REC_PC = "#F59E0B"
_PILL_FG = "#F4F4F5"

_SOURCE_BADGE_PHONE_BG = "#0E7490"
_SOURCE_BADGE_PHONE_HOVER = "#0891B2"
_SOURCE_BADGE_WAIT_BG = "#B45309"
_SOURCE_BADGE_WAIT_HOVER = "#D97706"
_SOURCE_BADGE_PC_BG = "#6D28D9"
_SOURCE_BADGE_PC_HOVER = "#7C3AED"
_SOURCE_BADGE_FG = "#FFFFFF"

_DEFAULT_DEVICE_LABEL = "Mặc định hệ thống"
_WHISPER_MODEL_LABELS: dict[str, str] = {
    PHOWHISPER_SMALL_MODEL: "PhoWhisper-small (Chuyên Tiếng Việt - Nhanh)",
    PHOWHISPER_MEDIUM_MODEL: "PhoWhisper-medium (Chuyên Tiếng Việt - Chuẩn)",
    PHOWHISPER_LARGE_MODEL: "PhoWhisper-large (Chuyên Tiếng Việt - Nặng)",
    "large-v3": "large-v3 (Đa ngôn ngữ VI+EN - Chuẩn nhất)",
    "large-v3-turbo": "large-v3-turbo (Đa ngôn ngữ VI+EN)",
    "medium": "medium (Đa ngôn ngữ)",
    "small": "small (Đa ngôn ngữ)",
    "base": "base (Đa ngôn ngữ - Nhẹ)",
}

_TINY_AI_MODE_LABELS: dict[str, str] = {
    "off": "Tắt (Chỉ Luật Dấu Câu — 0 ms)",
    "format": "Chuẩn hóa & Ngắt dòng (Smart Format)",
    "polish": "Biên soạn gọn gàng (Polish & Bullets)",
}

_TINY_AI_MODEL_LABELS: dict[str, str] = {
    TINY_AI_SMALL_MODEL: "Qwen2.5-0.5B-Instruct (Nhanh ~483 MB)",
    TINY_AI_MEDIUM_MODEL: "Qwen2.5-1.5B-Instruct (Sâu ~1.5 GB)",
}


def _format_tiny_ai_mode_display(mode: str) -> str:
    return _TINY_AI_MODE_LABELS.get(mode, _TINY_AI_MODE_LABELS["off"])


def _parse_tiny_ai_mode_display(display_text: str) -> str:
    clean = display_text.strip()
    for key, label in _TINY_AI_MODE_LABELS.items():
        if clean == label or clean == key:
            return key
    return "off"


def _format_tiny_ai_model_display(model_name: str) -> str:
    return _TINY_AI_MODEL_LABELS.get(model_name, model_name)


def _parse_tiny_ai_model_display(display_text: str) -> str:
    clean = display_text.strip()
    for key, label in _TINY_AI_MODEL_LABELS.items():
        if clean == label or clean == key:
            return key
    return clean.split(" ", 1)[0].strip() if " (" in clean else clean


def format_recording_timer(active_source: str, elapsed_seconds: float) -> str:
    """Format a compact recording timer label such as ``⏹ PC 00:05`` or ``⏹ ĐT 00:05``."""
    total_sec = max(0, int(elapsed_seconds))
    mins, secs = divmod(total_sec, 60)
    prefix = "ĐT" if active_source == "phone" else "PC"
    return f"⏹ {prefix} {mins:02d}:{secs:02d}"


def open_desktop_log_file(log_path: Path | None = None) -> bool:
    """Open ``desktop.log`` in the OS default text viewer (Windows ``os.startfile``)."""
    path = log_path if log_path is not None else default_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
        if hasattr(os, "startfile"):
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        return False
    except Exception:
        logger.exception("Failed to open desktop log file: %s", path)
        return False


def apply_win32_noactivate(hwnd: int) -> bool:
    """Apply ``WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`` to a Windows HWND.

    Returns True on success, False on non-Windows platforms or API failure.
    """
    if sys.platform != "win32" or not hwnd:
        return False

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetParent.argtypes = (wintypes.HWND,)
        user32.GetParent.restype = wintypes.HWND
        target_hwnd = int(user32.GetParent(hwnd)) or int(hwnd)

        is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
        long_ptr_t = ctypes.c_longlong if is_64bit else ctypes.c_long
        get_wl = (
            user32.GetWindowLongPtrW
            if is_64bit and hasattr(user32, "GetWindowLongPtrW")
            else user32.GetWindowLongW
        )
        set_wl = (
            user32.SetWindowLongPtrW
            if is_64bit and hasattr(user32, "SetWindowLongPtrW")
            else user32.SetWindowLongW
        )
        get_wl.argtypes = (wintypes.HWND, ctypes.c_int)
        get_wl.restype = long_ptr_t
        set_wl.argtypes = (wintypes.HWND, ctypes.c_int, long_ptr_t)
        set_wl.restype = long_ptr_t

        current_style = int(get_wl(target_hwnd, GWL_EXSTYLE))
        new_style = current_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        set_wl(target_hwnd, GWL_EXSTYLE, new_style)

        user32.SetWindowPos.argtypes = (
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        )
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.SetWindowPos(
            target_hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return True
    except Exception:
        logger.exception("Failed to apply WS_EX_NOACTIVATE to floating pill")
        return False


def draw_tray_icon(state: AppState = AppState.IDLE, size: int = 64) -> Any:
    """Programmatically draw a crisp RGBA microphone badge icon using Pillow."""
    from PIL import Image, ImageDraw

    bg_color = _STATE_COLORS.get(state, "#22C55E")
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer badge circle
    pad = 4
    draw.ellipse((pad, pad, size - pad, size - pad), fill=bg_color)

    # White microphone silhouette centered in badge
    cx = size // 2
    mic_w = int(size * 0.22)
    mic_top = int(size * 0.20)
    mic_bottom = int(size * 0.56)
    draw.rounded_rectangle(
        (cx - mic_w // 2, mic_top, cx + mic_w // 2, mic_bottom),
        radius=mic_w // 2,
        fill="#FFFFFF",
    )

    # Microphone U-cradle arc & stand
    cradle_r = int(size * 0.20)
    cradle_top = int(size * 0.34)
    cradle_bottom = int(size * 0.68)
    stroke = max(3, size // 18)
    draw.arc(
        (cx - cradle_r, cradle_top, cx + cradle_r, cradle_bottom),
        start=0,
        end=180,
        fill="#FFFFFF",
        width=stroke,
    )
    stand_top = cradle_bottom
    stand_bottom = int(size * 0.79)
    draw.line((cx, stand_top, cx, stand_bottom), fill="#FFFFFF", width=stroke)
    base_half = int(size * 0.14)
    draw.line(
        (cx - base_half, stand_bottom, cx + base_half, stand_bottom),
        fill="#FFFFFF",
        width=stroke,
    )
    return img


def _truncate_preview(text: str, max_chars: int = 38, *, keep_tail: bool = False) -> str:
    clean = " ".join(text.replace("\n", " ").split())
    if len(clean) <= max_chars:
        return clean
    if keep_tail:
        return "…" + clean[-(max_chars - 1) :]
    return clean[: max_chars - 1] + "…"


def format_pill_source_badge(
    *,
    active_source: str,
    phone_connected: bool,
    phone_transport: str = "",
) -> tuple[str, str, str]:
    """Return ``(bg_color, fg_color, badge_text)`` for the 1-click ``[ ĐT | PC ]`` badge.

    Visual states:
    - Phone connected (Bluetooth): Teal ``#0E7490`` + white text ``ĐT·BT``
    - Phone connected (Wi-Fi LAN): Teal ``#0E7490`` + white text ``ĐT·LAN``
    - Phone selected (disconnected/waiting): Amber ``#B45309`` + white text ``ĐT·chờ``
    - PC microphone active: Violet ``#6D28D9`` + white text ``PC``
    """
    if active_source == "phone":
        if phone_connected:
            tag = "BT" if phone_transport == "bluetooth" else "LAN"
            return _SOURCE_BADGE_PHONE_BG, _SOURCE_BADGE_FG, f"ĐT·{tag}"
        return _SOURCE_BADGE_WAIT_BG, _SOURCE_BADGE_FG, "ĐT·chờ"
    return _SOURCE_BADGE_PC_BG, _SOURCE_BADGE_FG, "PC"


def _source_badge_hover_bg(
    *, active_source: str, phone_connected: bool
) -> str:
    if active_source == "phone":
        return _SOURCE_BADGE_PHONE_HOVER if phone_connected else _SOURCE_BADGE_WAIT_HOVER
    return _SOURCE_BADGE_PC_HOVER


def format_pill_ready_label(
    *,
    active_source: str,
    phone_connected: bool,
    phone_transport: str = "",
) -> tuple[str, str]:
    """Return ``(dot_color, label_text)`` for the idle floating mic record button.

    Visual states:
    - Idle (Phone ready via BT/LAN): Green dot + ``Ghi âm ĐT``
    - Idle (Phone selected, waiting): Orange dot + ``Chờ ĐT``
    - Idle (PC Mic ready): Cyan dot + ``Ghi âm PC``
    """
    _ = phone_transport
    if active_source == "phone":
        if phone_connected:
            return _STATE_COLORS[AppState.IDLE], "Ghi âm ĐT"
        return _STATE_COLORS[AppState.ERROR], "Chờ ĐT"
    return _PC_IDLE_DOT_COLOR, "Ghi âm PC"


def _format_whisper_model_display(model_size: str) -> str:
    return _WHISPER_MODEL_LABELS.get(model_size, model_size)


def _parse_whisper_model_display(display_text: str) -> str:
    text = display_text.strip()
    for key, label in _WHISPER_MODEL_LABELS.items():
        if text == label:
            return key
    return text.split(" ", 1)[0].strip() if " (" in text else text


def _apply_window_icon(window: Any) -> bool:
    """Apply the bundled ``assets/pockethid.ico`` icon to a Tk/Toplevel window."""
    if sys.platform != "win32":
        return False
    try:
        ico_path = resolve_asset_path("assets/pockethid.ico")
        if ico_path.is_file():
            window.iconbitmap(str(ico_path))
            return True
    except Exception:
        logger.debug("Could not apply window iconbitmap", exc_info=True)
    return False


class FloatingMicPill:
    """Always-on-top compact 1-click mic pill that never steals Windows focus.

    Uses a dedicated left drag grip (``⋮⋮``) for repositioning so clicking the
    main ``Ghi âm`` button ALWAYS triggers recording immediately with zero
    accidental-drag loss.
    """

    def __init__(
        self,
        *,
        on_click_toggle: Callable[[], None],
        hotkey_label: str,
        visible: bool = True,
        on_click_agent: Callable[[], None] | None = None,
        agent_hotkey_label: str = "ctrl+alt+a",
        on_click_confirm_agent: Callable[[], None] | None = None,
        on_click_dismiss_agent: Callable[[], None] | None = None,
        on_click_cancel: Callable[[], None] | None = None,
        on_click_switch_source: Callable[[], None] | None = None,
        on_click_settings: Callable[[], None] | None = None,
        on_click_stats: Callable[[], None] | None = None,
        on_click_glossary: Callable[[], None] | None = None,
        on_click_copy_latest: Callable[[], None] | None = None,
        on_click_history: Callable[[], None] | None = None,
        on_click_hide: Callable[[], None] | None = None,
        on_click_quit: Callable[[], None] | None = None,
        get_status: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Create the Tkinter floating pill window on the main thread."""
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._ttk = ttk
        self._on_click_toggle = on_click_toggle
        self._on_click_agent = on_click_agent
        self._agent_hotkey_label = agent_hotkey_label
        self._on_click_confirm_agent = on_click_confirm_agent
        self._on_click_dismiss_agent = on_click_dismiss_agent
        self._on_click_cancel = on_click_cancel
        self._on_click_switch_source = on_click_switch_source
        self._on_click_settings = on_click_settings
        self._on_click_stats = on_click_stats
        self._on_click_glossary = on_click_glossary
        self._on_click_copy_latest = on_click_copy_latest
        self._on_click_history = on_click_history
        self._on_click_hide = on_click_hide
        self._on_click_quit = on_click_quit
        self._get_status = get_status
        self._hotkey_label = hotkey_label
        self._visible = visible
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._toast_reset_after_id: str | None = None
        self._drag_origin: tuple[int, int] | None = None
        self._destroyed = False
        self._poll_tick = 0
        self._is_hovered = False
        self._source_hovered = False

        self._last_state: AppState = AppState.IDLE
        self._active_source: str = "pc"
        self._capture_mode: str = "dictation"
        self._phone_connected: bool = False
        self._phone_device: str = ""
        self._phone_transport: str = ""
        self._recording_started_at: float | None = None
        self._has_live_partial: bool = False

        if self._get_status is not None:
            try:
                init_st = self._get_status()
                self._active_source = str(init_st.get("active_source", "pc"))
                self._phone_connected = bool(init_st.get("phone_connected", False))
                self._phone_device = str(init_st.get("phone_device", ""))
                self._phone_transport = str(init_st.get("phone_transport", ""))
            except Exception:
                pass

        self.root = tk.Tk()
        self.root.title("PocketHID Voice")
        _apply_window_icon(self.root)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.96)
        except tk.TclError:
            pass

        self.root.configure(bg=_PILL_BORDER)
        self._frame = tk.Frame(self.root, bg=_PILL_BG, padx=6, pady=4)
        self._frame.pack(padx=2, pady=2)

        # 1. Dedicated left drag grip (⋮⋮) — ONLY this widget drags the window!
        self._drag_grip = tk.Label(
            self._frame,
            text="⋮⋮",
            bg=_PILL_BG,
            fg="#71717A",
            font=("Segoe UI", 10, "bold"),
            padx=3,
            pady=2,
            cursor="fleur",
        )
        self._drag_grip.pack(side=tk.LEFT, padx=(0, 4))
        self._drag_grip.bind("<ButtonPress-1>", self._on_grip_down)
        self._drag_grip.bind("<B1-Motion>", self._on_grip_drag)
        self._drag_grip.bind("<ButtonRelease-1>", self._on_grip_up)
        self._drag_grip.bind(
            "<Enter>", lambda _e: self._drag_grip.configure(fg="#D4D4D8")
        )
        self._drag_grip.bind(
            "<Leave>", lambda _e: self._drag_grip.configure(fg="#71717A")
        )

        # 2. High-contrast 1-click Quick Source Switch badge ([ ĐT·BT | ĐT·LAN | ĐT·chờ | PC ])
        init_badge_bg, init_badge_fg, init_badge_text = format_pill_source_badge(
            active_source=self._active_source,
            phone_connected=self._phone_connected,
            phone_transport=self._phone_transport,
        )
        self._source_btn = tk.Label(
            self._frame,
            text=init_badge_text,
            bg=init_badge_bg,
            fg=init_badge_fg,
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
            cursor="hand2",
        )
        self._source_btn.pack(side=tk.LEFT, padx=(0, 5))
        self._source_btn.bind("<ButtonPress-1>", self._on_source_click)
        self._source_btn.bind("<Enter>", self._on_source_enter)
        self._source_btn.bind("<Leave>", self._on_source_leave)

        # 3. Pure 1-click Record/Stop button area (ZERO drag eating clicks!)
        self._toggle_frame = tk.Frame(
            self._frame, bg=_PILL_BG, padx=6, pady=3, cursor="hand2"
        )
        self._toggle_frame.pack(side=tk.LEFT)

        init_dot_color, init_label = format_pill_ready_label(
            active_source=self._active_source,
            phone_connected=self._phone_connected,
            phone_transport=self._phone_transport,
        )

        self._dot_canvas = tk.Canvas(
            self._toggle_frame,
            width=12,
            height=12,
            bg=_PILL_BG,
            highlightthickness=0,
            cursor="hand2",
        )
        self._dot_id = self._dot_canvas.create_oval(
            2, 2, 10, 10, fill=init_dot_color, outline=""
        )
        self._dot_canvas.pack(side=tk.LEFT, padx=(0, 6))

        self._label_var = tk.StringVar(value=init_label)
        self._label = tk.Label(
            self._toggle_frame,
            textvariable=self._label_var,
            bg=_PILL_BG,
            fg=_PILL_FG,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            cursor="hand2",
        )
        self._label.pack(side=tk.LEFT)

        self._level_canvas = tk.Canvas(
            self._toggle_frame,
            width=30,
            height=8,
            bg="#27272A",
            highlightthickness=0,
            cursor="hand2",
        )
        self._level_bar_id = self._level_canvas.create_rectangle(
            0, 0, 0, 8, fill="#EF4444", outline=""
        )
        self._level_canvas.pack(side=tk.LEFT, padx=(8, 0))

        self._toggle_widgets = (
            self._toggle_frame,
            self._dot_canvas,
            self._label,
            self._level_canvas,
        )
        for widget in self._toggle_widgets:
            widget.bind("<ButtonPress-1>", self._on_record_click)
            widget.bind("<Enter>", self._on_record_enter)
            widget.bind("<Leave>", self._on_record_leave)

        # 2b. Dedicated AI Control / Agent trigger button (⚡) right next to Mic!
        self._agent_btn = tk.Label(
            self._frame,
            text="⚡",
            bg="#451A03",
            fg="#FDE68A",
            font=("Segoe UI", 9, "bold"),
            padx=6,
            pady=2,
            cursor="hand2",
        )
        self._agent_btn.pack(side=tk.LEFT, padx=(4, 0))
        self._agent_btn.bind(
            "<Enter>",
            lambda _e: self._agent_btn.configure(bg="#D97706", fg="#FFFFFF"),
        )
        self._agent_btn.bind(
            "<Leave>",
            lambda _e: self._apply_agent_btn_visuals(),
        )
        self._agent_btn.bind("<ButtonPress-1>", self._on_agent_click)

        # 2c. Inline Cancel button (✕) shown ONLY while RECORDING so main button
        # acts cleanly as "Chốt & Xuất ngay" and ✕ aborts without outputting text.
        self._cancel_btn = tk.Label(
            self._frame,
            text="✕",
            bg="#7F1D1D",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=5,
            pady=2,
            cursor="hand2",
        )
        self._cancel_btn.bind(
            "<Enter>",
            lambda _e: self._cancel_btn.configure(bg="#DC2626", fg="#FFFFFF"),
        )
        self._cancel_btn.bind(
            "<Leave>",
            lambda _e: self._cancel_btn.configure(bg="#7F1D1D", fg="#FEE2E2"),
        )
        self._cancel_btn.bind("<ButtonPress-1>", self._on_cancel_click)
        self._cancel_btn_visible = False

        # 2d. Inline Yellow-tier Agent confirmation buttons (✓ Chạy / ✕)
        self._confirm_yes_btn = tk.Label(
            self._frame,
            text="✓ Chạy",
            bg="#15803D",
            fg="#FFFFFF",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=2,
            cursor="hand2",
        )
        self._confirm_yes_btn.bind("<ButtonPress-1>", self._on_confirm_agent_click)
        self._confirm_no_btn = tk.Label(
            self._frame,
            text="✕",
            bg="#7F1D1D",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=5,
            pady=2,
            cursor="hand2",
        )
        self._confirm_no_btn.bind("<ButtonPress-1>", self._on_dismiss_agent_click)
        self._confirm_bar_visible = False

        # 3. Right subtle divider + compact ⚙ Settings/QR button + — Hide button
        self._sep = tk.Frame(self._frame, bg=_PILL_BORDER, width=1, height=18)
        self._sep.pack(side=tk.LEFT, padx=(6, 5), fill=tk.Y)

        self._settings_btn = tk.Label(
            self._frame,
            text="⚙",
            bg=_PILL_BG,
            fg="#D4D4D8",
            font=("Segoe UI Symbol", 11),
            padx=4,
            pady=1,
            cursor="hand2",
        )
        self._settings_btn.pack(side=tk.LEFT)
        self._settings_btn.bind(
            "<Enter>",
            lambda _e: self._settings_btn.configure(bg=_PILL_BG_HOVER, fg="#FFFFFF"),
        )
        self._settings_btn.bind(
            "<Leave>",
            lambda _e: self._settings_btn.configure(bg=_PILL_BG, fg="#D4D4D8"),
        )
        self._settings_btn.bind("<ButtonPress-1>", self._on_settings_click)

        self._hide_btn = tk.Label(
            self._frame,
            text="—",
            bg=_PILL_BG,
            fg="#A1A1AA",
            font=("Segoe UI", 10, "bold"),
            padx=4,
            pady=1,
            cursor="hand2",
        )
        self._hide_btn.pack(side=tk.LEFT, padx=(2, 0))
        self._hide_btn.bind(
            "<Enter>",
            lambda _e: self._hide_btn.configure(bg=_PILL_BG_HOVER, fg="#FFFFFF"),
        )
        self._hide_btn.bind(
            "<Leave>",
            lambda _e: self._hide_btn.configure(bg=_PILL_BG, fg="#A1A1AA"),
        )
        self._hide_btn.bind("<ButtonPress-1>", self._on_hide_click)

        # 4. Right-click Context Menu (slim core + "Công cụ khác ▸" submenu)
        self._context_menu = tk.Menu(
            self.root,
            tearoff=0,
            bg="#27272A",
            fg="#F4F4F5",
            activebackground="#3B82F6",
            activeforeground="#FFFFFF",
            bd=0,
        )
        self._context_menu.add_command(
            label=f"🎙 Bật/Tắt Ghi âm ({self._hotkey_label})",
            command=self._on_click_toggle,
        )
        self._context_menu.add_command(
            label=f"⚡ Ra lệnh Agent ({self._agent_hotkey_label})",
            command=self._invoke_agent,
        )
        self._context_menu.add_command(
            label="📱 Đổi nhanh Mic (ĐT ↔ PC)",
            command=self._invoke_switch_source,
        )
        self._context_menu.add_separator()
        self._context_menu.add_command(
            label="📋 Chép câu vừa nói",
            command=self._invoke_copy_latest,
        )
        self._context_menu.add_command(
            label="🕘 Lịch sử (30 câu)",
            command=self._invoke_history,
        )
        self._context_menu.add_separator()
        self._context_menu.add_command(
            label="⚙ Trung tâm Cài đặt",
            command=self._invoke_settings,
        )
        self._tools_submenu = tk.Menu(
            self._context_menu,
            tearoff=0,
            bg="#27272A",
            fg="#F4F4F5",
            activebackground="#3B82F6",
            activeforeground="#FFFFFF",
            bd=0,
        )
        self._tools_submenu.add_command(
            label="📖 Từ điển & Ngữ cảnh",
            command=self._invoke_glossary,
        )
        self._tools_submenu.add_command(
            label="📊 Thống kê chi tiết",
            command=self._invoke_stats,
        )
        self._tools_submenu.add_command(
            label="📄 Mở file Log",
            command=self._invoke_open_log,
        )
        self._tools_submenu.add_separator()
        self._tools_submenu.add_command(
            label="— Ẩn xuống khay",
            command=self._invoke_hide,
        )
        self._context_menu.add_cascade(
            label="Công cụ khác",
            menu=self._tools_submenu,
        )
        self._context_menu.add_separator()
        self._context_menu.add_command(
            label="✕ Thoát PocketHID",
            command=self._invoke_quit,
        )

        for menu_target in (
            self.root,
            self._frame,
            self._drag_grip,
            self._source_btn,
            self._toggle_frame,
            self._dot_canvas,
            self._label,
            self._level_canvas,
            self._agent_btn,
            self._cancel_btn,
            self._confirm_yes_btn,
            self._confirm_no_btn,
            self._sep,
            self._settings_btn,
            self._hide_btn,
        ):
            menu_target.bind("<Button-3>", self._show_context_menu)

        self.root.update_idletasks()
        self._position_bottom_right()
        apply_win32_noactivate(self.root.winfo_id())

        if not self._visible:
            self.root.withdraw()

        self.root.after(60, self._poll_queue)

    @property
    def is_visible(self) -> bool:
        """Return whether the floating pill is currently visible."""
        return self._visible

    def _apply_source_badge_visuals(self) -> None:
        badge_bg, badge_fg, badge_text = format_pill_source_badge(
            active_source=self._active_source,
            phone_connected=self._phone_connected,
            phone_transport=self._phone_transport,
        )
        if self._source_hovered:
            badge_bg = _source_badge_hover_bg(
                active_source=self._active_source,
                phone_connected=self._phone_connected,
            )
        self._source_btn.configure(text=badge_text, bg=badge_bg, fg=badge_fg)

    def _apply_agent_btn_visuals(self) -> None:
        if self._last_state == AppState.RECORDING and self._capture_mode == "agent":
            self._agent_btn.configure(bg="#D97706", fg="#FFFFFF")
        else:
            self._agent_btn.configure(bg="#451A03", fg="#FDE68A")

    def _apply_outer_border(self) -> None:
        if self._last_state == AppState.RECORDING:
            if self._capture_mode == "agent":
                border = "#F59E0B"
            else:
                border = (
                    _PILL_BORDER_REC_PHONE
                    if self._active_source == "phone"
                    else _PILL_BORDER_REC_PC
                )
        else:
            border = _PILL_BORDER
        self.root.configure(bg=border)

    def _apply_toggle_surface_bg(self) -> None:
        if self._last_state == AppState.RECORDING:
            bg = _PILL_REC_HOVER if self._is_hovered else _PILL_REC_BG
        else:
            bg = _PILL_BG_HOVER if self._is_hovered else _PILL_BG
        self._toggle_frame.configure(bg=bg)
        self._dot_canvas.configure(bg=bg)
        self._label.configure(bg=bg)

    def _ready_visuals(self) -> tuple[str, str]:
        return format_pill_ready_label(
            active_source=self._active_source,
            phone_connected=self._phone_connected,
            phone_transport=self._phone_transport,
        )

    def _update_source_state(
        self,
        *,
        active_source: str,
        phone_connected: bool,
        phone_device: str,
        phone_transport: str,
    ) -> None:
        changed = (
            active_source != self._active_source
            or phone_connected != self._phone_connected
            or phone_device != self._phone_device
            or phone_transport != self._phone_transport
        )
        self._active_source = active_source
        self._phone_connected = phone_connected
        self._phone_device = phone_device
        self._phone_transport = phone_transport

        self._apply_source_badge_visuals()
        self._apply_outer_border()

        if (
            changed
            and self._last_state == AppState.IDLE
            and self._toast_reset_after_id is None
        ):
            dot_color, ready_label = self._ready_visuals()
            self._dot_canvas.itemconfig(self._dot_id, fill=dot_color)
            self._label_var.set(ready_label)

    def _position_bottom_right(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        pill_w = max(280, self.root.winfo_reqwidth())
        pill_h = max(38, self.root.winfo_reqheight())
        x = max(16, screen_w - pill_w - 24)
        y = max(16, screen_h - pill_h - 72)
        self.root.geometry(f"+{x}+{y}")

    def _on_grip_down(self, event: Any) -> str:
        self._drag_origin = (event.x_root, event.y_root)
        return "break"

    def _on_grip_drag(self, event: Any) -> str:
        if self._drag_origin is None:
            return "break"
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        new_x = self.root.winfo_x() + dx
        new_y = self.root.winfo_y() + dy
        self.root.geometry(f"+{new_x}+{new_y}")
        self._drag_origin = (event.x_root, event.y_root)
        return "break"

    def _on_grip_up(self, _event: Any) -> str:
        self._drag_origin = None
        return "break"

    def _on_source_click(self, _event: Any) -> str:
        if self._on_click_switch_source is not None:
            self._on_click_switch_source()
        return "break"

    def _on_source_enter(self, _event: Any) -> None:
        self._source_hovered = True
        self._apply_source_badge_visuals()

    def _on_source_leave(self, _event: Any) -> None:
        self._source_hovered = False
        self._apply_source_badge_visuals()

    def _on_record_click(self, _event: Any) -> str:
        self._on_click_toggle()
        return "break"

    def _on_record_enter(self, _event: Any) -> None:
        self._is_hovered = True
        self._apply_toggle_surface_bg()

    def _on_record_leave(self, _event: Any) -> None:
        self._is_hovered = False
        self._apply_toggle_surface_bg()

    def _invoke_switch_source(self) -> None:
        if self._on_click_switch_source is not None:
            self._on_click_switch_source()

    def _invoke_settings(self) -> None:
        if self._on_click_settings is not None:
            self._on_click_settings()

    def _invoke_stats(self) -> None:
        if self._on_click_stats is not None:
            self._on_click_stats()

    def _invoke_glossary(self) -> None:
        if self._on_click_glossary is not None:
            self._on_click_glossary()

    def _invoke_copy_latest(self) -> None:
        if self._on_click_copy_latest is not None:
            self._on_click_copy_latest()

    def _invoke_history(self) -> None:
        if self._on_click_history is not None:
            self._on_click_history()

    def _on_cancel_click(self, _event: Any) -> str:
        if self._on_click_cancel is not None:
            self._on_click_cancel()
        return "break"

    def _set_cancel_btn_visible(self, visible: bool) -> None:
        if visible and not self._cancel_btn_visible:
            self._cancel_btn.pack(side=self._tk.LEFT, padx=(4, 0), before=self._sep)
            self._cancel_btn_visible = True
        elif not visible and self._cancel_btn_visible:
            self._cancel_btn.pack_forget()
            self._cancel_btn_visible = False

    def _set_confirm_bar_visible(self, visible: bool) -> None:
        if visible and not self._confirm_bar_visible:
            self._confirm_yes_btn.pack(side=self._tk.LEFT, padx=(4, 0), before=self._sep)
            self._confirm_no_btn.pack(side=self._tk.LEFT, padx=(3, 0), before=self._sep)
            self._confirm_bar_visible = True
        elif not visible and self._confirm_bar_visible:
            self._confirm_yes_btn.pack_forget()
            self._confirm_no_btn.pack_forget()
            self._confirm_bar_visible = False

    def _invoke_agent(self) -> None:
        if self._on_click_agent is not None:
            self._on_click_agent()

    def _on_agent_click(self, _event: Any) -> str:
        self._invoke_agent()
        return "break"

    def _on_confirm_agent_click(self, _event: Any) -> str:
        if self._on_click_confirm_agent is not None:
            self._on_click_confirm_agent()
        return "break"

    def _on_dismiss_agent_click(self, _event: Any) -> str:
        if self._on_click_dismiss_agent is not None:
            self._on_click_dismiss_agent()
        return "break"

    def _invoke_open_log(self) -> None:
        if open_desktop_log_file():
            self.post_toast("Đã mở desktop.log")
        else:
            self.post_toast("Không mở được desktop.log")

    def _invoke_hide(self) -> None:
        if self._on_click_hide is not None:
            self._on_click_hide()
        else:
            self.set_visible(False)

    def _invoke_quit(self) -> None:
        if self._on_click_quit is not None:
            self._on_click_quit()
        else:
            self.request_quit()

    def _on_settings_click(self, _event: Any) -> str:
        self._invoke_settings()
        return "break"

    def _on_hide_click(self, _event: Any) -> str:
        self._invoke_hide()
        return "break"

    def _show_context_menu(self, event: Any) -> str:
        try:
            self._context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                self._context_menu.grab_release()
            except Exception:
                pass
        return "break"

    def post_event(self, event: ControllerEvent) -> None:
        """Thread-safe delivery of a ``ControllerEvent`` to the UI thread."""
        self._queue.put(("event", event))

    def post_audio_level(self, rms: float) -> None:
        """Thread-safe delivery of normalized microphone RMS level (0.0..1.0)."""
        self._queue.put(("level", rms))

    def post_toast(self, text: str) -> None:
        """Thread-safe short status toast rendered on the pill."""
        self._queue.put(("toast", text))

    def post_action(self, fn: Callable[[], None]) -> None:
        """Schedule an arbitrary callable on the Tkinter main thread."""
        self._queue.put(("call", fn))

    def set_visible(self, visible: bool) -> None:
        """Show or hide the floating pill (thread-safe)."""
        self._queue.put(("visible", visible))

    def toggle_visibility(self) -> None:
        """Toggle visibility of the floating pill (thread-safe)."""
        self.set_visible(not self._visible)

    def copy_to_clipboard(self, text: str) -> None:
        """Copy text to the OS clipboard on the Tk main thread."""

        def _do_copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()

        self.post_action(_do_copy)

    def request_quit(self) -> None:
        """Request shutdown of the Tkinter mainloop (thread-safe)."""
        self._queue.put(("quit", None))

    def _cancel_toast_timer(self) -> None:
        if self._toast_reset_after_id is not None:
            try:
                self.root.after_cancel(self._toast_reset_after_id)
            except Exception:
                pass
            self._toast_reset_after_id = None

    def _schedule_ready_reset(self, delay_ms: int = 3500) -> None:
        self._cancel_toast_timer()

        def _reset() -> None:
            self._toast_reset_after_id = None
            if self._last_state in (AppState.RECORDING, AppState.TRANSCRIBING):
                return
            dot_color, ready_label = self._ready_visuals()
            self._dot_canvas.itemconfig(self._dot_id, fill=dot_color)
            self._label_var.set(ready_label)
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            self._apply_outer_border()
            self._apply_toggle_surface_bg()
            self._apply_source_badge_visuals()

        self._toast_reset_after_id = self.root.after(delay_ms, _reset)

    def _apply_controller_event(self, event: ControllerEvent) -> None:
        prev_state = self._last_state
        self._last_state = event.state
        self._capture_mode = str(getattr(event, "capture_mode", "dictation") or "dictation")
        pending_confirm = str(getattr(event, "pending_confirm_label", "") or "")
        self._update_source_state(
            active_source=event.active_source,
            phone_connected=event.phone_connected,
            phone_device=event.phone_device,
            phone_transport=event.phone_transport,
        )
        self._apply_outer_border()
        self._apply_toggle_surface_bg()
        self._apply_agent_btn_visuals()
        self._set_cancel_btn_visible(event.state == AppState.RECORDING)
        self._set_confirm_bar_visible(bool(pending_confirm) and event.state == AppState.IDLE)

        if event.state == AppState.RECORDING:
            self._cancel_toast_timer()
            if prev_state != AppState.RECORDING or self._recording_started_at is None:
                self._recording_started_at = time.monotonic()
            dot_col = "#F59E0B" if self._capture_mode == "agent" else _STATE_COLORS[AppState.RECORDING]
            self._dot_canvas.itemconfig(self._dot_id, fill=dot_col)
            bar_color = (
                "#F59E0B"
                if self._capture_mode == "agent"
                else (
                    _PILL_BORDER_REC_PHONE
                    if event.active_source == "phone"
                    else _PILL_BORDER_REC_PC
                )
            )
            self._level_canvas.itemconfig(self._level_bar_id, fill=bar_color)
            live_cap = str(getattr(event, "live_caption", "") or "").strip()
            if not live_cap and event.message and event.message.startswith("ĐT: "):
                live_cap = event.message[4:].strip()
            is_partial_preview = bool(live_cap)
            self._has_live_partial = is_partial_preview
            if is_partial_preview:
                # Compact status tail in pill (text is live-typed directly at the blinking cursor!)
                self._label_var.set(
                    _truncate_preview(f"ĐT: {live_cap}", max_chars=40, keep_tail=True)
                )
            else:
                elapsed = max(0.0, time.monotonic() - self._recording_started_at)
                timer_str = format_recording_timer(event.active_source, elapsed)
                if self._capture_mode == "agent":
                    timer_str = timer_str.replace("⏹ ", "⏹ ⚡ ", 1)
                self._label_var.set(timer_str)
            if event.active_source == "phone":
                # Subtle live cyan bar when Android mic is streaming
                self._level_canvas.coords(self._level_bar_id, 0, 0, 22, 8)
        elif event.state == AppState.TRANSCRIBING:
            self._recording_started_at = None
            self._has_live_partial = False
            self._cancel_toast_timer()
            self._dot_canvas.itemconfig(
                self._dot_id, fill=_STATE_COLORS[AppState.TRANSCRIBING]
            )
            msg = event.message or "⏳ PC đang dịch..."
            self._label_var.set(_truncate_preview(msg, max_chars=40))
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
        elif event.state == AppState.ERROR:
            self._recording_started_at = None
            self._has_live_partial = False
            self._cancel_toast_timer()
            self._dot_canvas.itemconfig(
                self._dot_id, fill=_STATE_COLORS[AppState.ERROR]
            )
            short_err = _truncate_preview(
                event.error or event.message or "Lỗi", max_chars=42
            )
            self._label_var.set(f"Lỗi: {short_err}")
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            self._schedule_ready_reset(5000)
        else:
            self._recording_started_at = None
            self._has_live_partial = False
            dot_color, ready_label = self._ready_visuals()
            self._dot_canvas.itemconfig(self._dot_id, fill=dot_color)
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            if event.message and event.message.startswith("Mic: "):
                # Quick source switch updates badge + ready button instantaneously
                self._cancel_toast_timer()
                self._label_var.set(ready_label)
            elif event.message:
                self._cancel_toast_timer()
                self._label_var.set(_truncate_preview(event.message, max_chars=40))
                self._schedule_ready_reset(3000)
            else:
                # Avoid abruptly wiping a fresh injected-text toast on redundant idle ping
                if prev_state == AppState.IDLE and self._toast_reset_after_id is not None:
                    return
                self._cancel_toast_timer()
                self._label_var.set(ready_label)

    def _refresh_status_if_idle(self) -> None:
        if self._get_status is None:
            return
        try:
            st = self._get_status()
            self._update_source_state(
                active_source=str(st.get("active_source", "pc")),
                phone_connected=bool(st.get("phone_connected", False)),
                phone_device=str(st.get("phone_device", "")),
                phone_transport=str(st.get("phone_transport", "")),
            )
        except Exception:
            logger.debug("Periodic pill status refresh failed", exc_info=True)

    def _poll_queue(self) -> None:
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "event":
                    self._apply_controller_event(payload)
                elif kind == "level":
                    width = min(30, int(float(payload) * 150))
                    self._level_canvas.coords(self._level_bar_id, 0, 0, width, 8)
                elif kind == "toast":
                    self._label_var.set(_truncate_preview(str(payload), max_chars=40))
                    self._schedule_ready_reset(3000)
                elif kind == "visible":
                    self._visible = bool(payload)
                    if self._visible:
                        self.root.deiconify()
                        apply_win32_noactivate(self.root.winfo_id())
                    else:
                        self.root.withdraw()
                elif kind == "call":
                    payload()
                elif kind == "quit":
                    self.destroy()
                    return
        except queue.Empty:
            pass

        self._poll_tick += 1
        # Gentle red recording pulse & live timer (~480ms cadence)
        if self._last_state == AppState.RECORDING and self._poll_tick % 8 == 0:
            pulse_color = (
                _RECORDING_PULSE_ALT
                if (self._poll_tick // 8) % 2 == 0
                else _STATE_COLORS[AppState.RECORDING]
            )
            self._dot_canvas.itemconfig(self._dot_id, fill=pulse_color)
            if self._recording_started_at is not None and not self._has_live_partial:
                elapsed = max(0.0, time.monotonic() - self._recording_started_at)
                timer_str = format_recording_timer(self._active_source, elapsed)
                if self._capture_mode == "agent":
                    timer_str = timer_str.replace("⏹ ", "⏹ ⚡ ", 1)
                self._label_var.set(timer_str)

        if self._poll_tick % 33 == 0:  # ~2 seconds
            self._refresh_status_if_idle()

        if not self._destroyed:
            self.root.after(60, self._poll_queue)

    def run_mainloop(self) -> None:
        """Run the Tkinter main event loop until ``request_quit()`` is called."""
        self.root.mainloop()

    def destroy(self) -> None:
        """Cleanly destroy the Tkinter window."""
        if self._destroyed:
            return
        self._destroyed = True
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass


class PairingSettingsDialog:
    """Compact dark 4-tab Control Center Hub (``Toplevel``)."""

    _TAB_KEYS = ("connect", "voice", "glossary", "system")

    def __init__(
        self,
        *,
        parent: Any,
        controller: DesktopCompanionController,
        on_toggle_lan: Callable[[bool], bool],
        is_lan_running: Callable[[], bool],
        config_path: Path | None,
        on_toast: Callable[[str], None],
        on_close: Callable[[], None],
        on_rotate_token: Callable[[str], None] | None = None,
        on_hide_pill: Callable[[], None] | None = None,
        on_quit_app: Callable[[], None] | None = None,
        on_open_stats: Callable[[], None] | None = None,
        on_open_glossary: Callable[[], None] | None = None,
        on_open_history: Callable[[], None] | None = None,
        initial_tab: str = "connect",
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._ttk = ttk
        self._controller = controller
        self._on_toggle_lan = on_toggle_lan
        self._is_lan_running = is_lan_running
        self._config_path = config_path
        self._on_toast = on_toast
        self._on_close = on_close
        self._on_rotate_token = on_rotate_token
        self._on_hide_pill = on_hide_pill
        self._on_quit_app = on_quit_app
        self._on_open_stats = on_open_stats
        self._on_open_glossary = on_open_glossary
        self._on_open_history = on_open_history
        self._closed = False
        self._refresh_after_id: str | None = None
        self._qr_photo: Any = None
        self._last_qr_uri: str = ""
        self._qr_mode: str = "android"  # "android" | "iphone"
        self._active_tab: str = "connect"

        token = controller.config.ensure_lan_token()
        save_config(controller.config, config_path=config_path)
        lan_ip = get_local_lan_ip()
        self._pc_name = get_pc_display_name()
        self._bt_mac = get_local_bluetooth_mac()

        bg = "#18181B"
        card = "#27272A"
        fg = "#F4F4F5"
        muted = "#A1A1AA"
        accent = "#3B82F6"
        border = "#3F3F46"

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"Trung tâm Cài đặt — PocketHID Desktop v{__version__}")
        _apply_window_icon(win)
        win.configure(bg=bg)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=bg, padx=14, pady=10)
        container.pack(fill=tk.BOTH, expand=True)

        # ------------------------------------------------------------------
        # HEADER: Title + live connection status pill
        # ------------------------------------------------------------------
        header = tk.Frame(container, bg=bg)
        header.pack(fill=tk.X, pady=(0, 8))

        title_col = tk.Frame(header, bg=bg)
        title_col.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            title_col,
            text="PocketHID Desktop",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            title_col,
            text=(
                f"v{__version__}  •  Ghi âm: {controller.config.hotkey}  •  "
                f"Agent: {controller.config.agent_hotkey}"
            ),
            bg=bg,
            fg=muted,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X, pady=(1, 0))

        self._header_status_var = tk.StringVar(value="⚪ Chờ ĐT")
        self._header_status_pill = tk.Label(
            header,
            textvariable=self._header_status_var,
            bg="#27272A",
            fg="#E4E4E7",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            highlightbackground=border,
            highlightthickness=1,
        )
        self._header_status_pill.pack(side=tk.RIGHT, anchor="center")

        # ------------------------------------------------------------------
        # 4-TAB SEGMENTED BAR
        # ------------------------------------------------------------------
        tab_bar = tk.Frame(
            container,
            bg="#111114",
            padx=3,
            pady=3,
            highlightbackground=border,
            highlightthickness=1,
        )
        tab_bar.pack(fill=tk.X, pady=(0, 10))
        self._tab_buttons: dict[str, Any] = {}
        tab_defs = (
            ("connect", "🔗 Kết nối"),
            ("voice", "🎙 Giọng nói & AI"),
            ("glossary", "📖 Từ điển"),
            ("system", "📊 Hệ thống"),
        )
        for col_idx, (tab_key, tab_label) in enumerate(tab_defs):
            tab_bar.grid_columnconfigure(col_idx, weight=1, uniform="hub_tab")
            btn = tk.Button(
                tab_bar,
                text=tab_label,
                command=lambda k=tab_key: self.set_tab(k),
                bg="#111114",
                fg=muted,
                activebackground="#3F3F46",
                activeforeground="#FFFFFF",
                relief=tk.FLAT,
                bd=0,
                font=("Segoe UI", 9, "bold"),
                pady=5,
                cursor="hand2",
            )
            btn.grid(row=0, column=col_idx, sticky="ew", padx=1)
            self._tab_buttons[tab_key] = btn

        # Stacked content host (zero resize jitter when switching tabs)
        self._tab_host = tk.Frame(container, bg=bg)
        self._tab_host.pack(fill=tk.BOTH, expand=True)
        self._tab_host.grid_rowconfigure(0, weight=1)
        self._tab_host.grid_columnconfigure(0, weight=1)

        self._tab_frames: dict[str, Any] = {}
        for tab_key in self._TAB_KEYS:
            frame = tk.Frame(self._tab_host, bg=bg)
            frame.grid(row=0, column=0, sticky="nsew")
            self._tab_frames[tab_key] = frame

        # ==================================================================
        # TAB 1: 🔗 KẾT NỐI (QR Android / iPhone Safari PWA + BT & LAN)
        # ==================================================================
        connect_tab = self._tab_frames["connect"]
        qr_card = tk.Frame(
            connect_tab,
            bg=card,
            padx=12,
            pady=10,
            highlightbackground=border,
            highlightthickness=1,
        )
        qr_card.pack(fill=tk.BOTH, expand=True)

        conn_split = tk.Frame(qr_card, bg=card)
        conn_split.pack(fill=tk.BOTH, expand=True)

        conn_left = tk.Frame(conn_split, bg=card)
        conn_left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14))

        # Android / iPhone QR Switcher
        qr_tabs = tk.Frame(conn_left, bg=bg, padx=2, pady=2)
        qr_tabs.pack(fill=tk.X, pady=(0, 6))
        self._qr_tab_android = tk.Button(
            qr_tabs,
            text="📱 Android App",
            command=lambda: self._set_qr_mode("android"),
            bg="#0E7490",
            fg="#FFFFFF",
            activebackground="#0891B2",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self._qr_tab_android.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2))
        self._qr_tab_iphone = tk.Button(
            qr_tabs,
            text="🍎 iPhone (PWA)",
            command=lambda: self._set_qr_mode("iphone"),
            bg=card,
            fg=muted,
            activebackground="#3F3F46",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self._qr_tab_iphone.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 0))

        qr_tile = tk.Frame(conn_left, bg="#FFFFFF", padx=6, pady=6)
        qr_tile.pack(anchor="center", pady=(2, 6))
        self._qr_label = tk.Label(qr_tile, bg="#FFFFFF", bd=0)
        self._qr_label.pack()

        self._qr_hint_var = tk.StringVar(
            value="Mở PocketHID Android → Quét mã QR ghép đôi"
        )
        tk.Label(
            conn_left,
            textvariable=self._qr_hint_var,
            bg=card,
            fg="#93C5FD",
            font=("Segoe UI", 8),
            anchor="center",
            wraplength=205,
            justify=tk.CENTER,
        ).pack(fill=tk.X)

        conn_right = tk.Frame(conn_split, bg=card)
        conn_right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(
            conn_right,
            text="Trạng thái kết nối",
            bg=card,
            fg="#38BDF8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self._bt_bridge_var = tk.StringVar()
        self._bt_bridge_label = tk.Label(
            conn_right,
            textvariable=self._bt_bridge_var,
            bg=card,
            fg="#4ADE80",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            wraplength=360,
            justify=tk.LEFT,
        )
        self._bt_bridge_label.pack(fill=tk.X, pady=(0, 3))

        self._phone_status_var = tk.StringVar()
        self._phone_status_label = tk.Label(
            conn_right,
            textvariable=self._phone_status_var,
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            wraplength=360,
            justify=tk.LEFT,
        )
        self._phone_status_label.pack(fill=tk.X, pady=(0, 4))

        pc_meta = (
            f"PC: {self._pc_name}  •  BT: {self._bt_mac}"
            if self._bt_mac
            else f"PC: {self._pc_name}"
        )
        tk.Label(
            conn_right,
            text=pc_meta,
            bg=card,
            fg="#CBD5E1",
            font=("Consolas", 8),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))

        tk.Frame(conn_right, bg=border, height=1).pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            conn_right,
            text="Wi-Fi LAN (iPhone Safari PWA & Android dự phòng)",
            bg=card,
            fg="#93C5FD",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self._lan_var = tk.BooleanVar(value=is_lan_running())
        tk.Checkbutton(
            conn_right,
            text="Bật LAN Bridge (Wi-Fi cùng mạng)",
            variable=self._lan_var,
            command=self._handle_toggle_lan,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 9),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X, pady=(0, 4))

        self._ip_var = tk.StringVar(value=lan_ip)
        self._ip_port_var = tk.StringVar(
            value=f"Wi-Fi LAN: {lan_ip}:{controller.config.lan_port}"
        )
        tk.Label(
            conn_right,
            textvariable=self._ip_port_var,
            bg=card,
            fg="#CBD5E1",
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        tok_row = tk.Frame(conn_right, bg=card)
        tok_row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            tok_row,
            text="Token:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._token_var = tk.StringVar(value=token)
        tok_entry = tk.Entry(
            tok_row,
            textvariable=self._token_var,
            state="readonly",
            readonlybackground=bg,
            fg="#FDE047",
            relief=tk.FLAT,
            font=("Consolas", 8),
            width=30,
        )
        tok_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=3)

        qr_btns = tk.Frame(conn_right, bg=card)
        qr_btns.pack(fill=tk.X)

        self._rotate_btn = tk.Button(
            qr_btns,
            text="↻ Làm mới QR",
            command=self._rotate_token_and_qr,
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
        )
        self._rotate_btn.pack(side=tk.LEFT, padx=(0, 5))

        self._copy_ip_btn = tk.Button(
            qr_btns,
            text="Sao chép IP",
            command=self._copy_ip,
            bg=accent,
            fg="#FFFFFF",
            activebackground="#2563EB",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
        )
        self._copy_ip_btn.pack(side=tk.LEFT, padx=(0, 5))

        self._copy_tok_btn = tk.Button(
            qr_btns,
            text="Chép Token",
            command=self._copy_token,
            bg="#22C55E",
            fg="#052E16",
            activebackground="#16A34A",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
        )
        self._copy_tok_btn.pack(side=tk.LEFT)

        # ==================================================================
        # TAB 2: 🎙 GIỌNG NÓI & AI
        # ==================================================================
        voice_tab = self._tab_frames["voice"]

        opts_row = tk.Frame(voice_tab, bg=bg)
        opts_row.pack(fill=tk.X, pady=(0, 7))

        mic_card = tk.Frame(
            opts_row,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        mic_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        tk.Label(
            mic_card,
            text="Nguồn Mic (1-Tay)",
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 2))
        self._mic_var = tk.StringVar(value=controller.config.mic_source)
        for label_text, value in (
            ("Tự động (Ưu tiên ĐT)", "auto"),
            ("Chỉ Mic ĐT", "phone"),
            ("Chỉ Mic PC", "pc"),
        ):
            tk.Radiobutton(
                mic_card,
                text=label_text,
                value=value,
                variable=self._mic_var,
                command=self._handle_mic_change,
                bg=card,
                fg=fg,
                activebackground=card,
                activeforeground=fg,
                selectcolor=bg,
                font=("Segoe UI", 8),
                anchor="w",
                cursor="hand2",
            ).pack(fill=tk.X)

        lang_card = tk.Frame(
            opts_row,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        lang_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0))
        tk.Label(
            lang_card,
            text="Ngôn ngữ nhận diện",
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 2))
        self._lang_var = tk.StringVar(value=controller.config.language)
        for label_text, value in (
            ("Tiếng Việt (vi)", "vi"),
            ("English (en)", "en"),
            ("Tự động (auto)", "auto"),
        ):
            tk.Radiobutton(
                lang_card,
                text=label_text,
                value=value,
                variable=self._lang_var,
                command=self._handle_lang_change,
                bg=card,
                fg=fg,
                activebackground=card,
                activeforeground=fg,
                selectcolor=bg,
                font=("Segoe UI", 8),
                anchor="w",
                cursor="hand2",
            ).pack(fill=tk.X)

        # Inline Live-Type / Punctuation / Trailing Space toggles
        toggles_card = tk.Frame(
            voice_tab,
            bg=card,
            padx=10,
            pady=5,
            highlightbackground=border,
            highlightthickness=1,
        )
        toggles_card.pack(fill=tk.X, pady=(0, 7))

        self._live_type_var = tk.BooleanVar(
            value=controller.config.live_type_enabled
        )
        tk.Checkbutton(
            toggles_card,
            text="⚡ Live-Type ngay tại con trỏ chuột (nói tới đâu chữ hiện tới đó)",
            variable=self._live_type_var,
            command=self._handle_live_type_toggle,
            bg=card,
            fg="#38BDF8",
            activebackground=card,
            activeforeground="#FFFFFF",
            selectcolor=bg,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        toggles_row2 = tk.Frame(toggles_card, bg=card)
        toggles_row2.pack(fill=tk.X)
        self._inline_punct_var = tk.BooleanVar(
            value=controller.config.inline_voice_punctuation
        )
        tk.Checkbutton(
            toggles_row2,
            text="Dấu câu & xuống hàng giọng nói",
            variable=self._inline_punct_var,
            command=self._handle_inline_punct_toggle,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 8),
            anchor="w",
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 14))

        self._trailing_space_var = tk.BooleanVar(
            value=controller.config.append_trailing_space
        )
        tk.Checkbutton(
            toggles_row2,
            text="Thêm dấu cách cuối câu",
            variable=self._trailing_space_var,
            command=self._handle_trailing_space_toggle,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 8),
            anchor="w",
            cursor="hand2",
        ).pack(side=tk.LEFT)

        # PC STT Card
        pc_card = tk.Frame(
            voice_tab,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        pc_card.pack(fill=tk.X, pady=(0, 7))
        tk.Label(
            pc_card,
            text="Micro & STT PC (PhoWhisper Tiếng Việt / Whisper)",
            bg=card,
            fg="#C4B5FD",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        model_row = tk.Frame(pc_card, bg=card)
        model_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            model_row,
            text="Model STT PC:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        model_values = [
            _format_whisper_model_display(m) for m in RECOMMENDED_WHISPER_MODELS
        ]
        current_model_display = _format_whisper_model_display(
            controller.config.whisper_model
        )
        if current_model_display not in model_values:
            model_values.append(current_model_display)
        self._model_var = tk.StringVar(value=current_model_display)
        self._model_combo = ttk.Combobox(
            model_row,
            textvariable=self._model_var,
            values=model_values,
            state="readonly",
            width=40,
        )
        self._model_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._model_combo.bind("<<ComboboxSelected>>", self._handle_model_change)

        dev_row = tk.Frame(pc_card, bg=card)
        dev_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            dev_row,
            text="Micro PC:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        self._device_var = tk.StringVar(value=_DEFAULT_DEVICE_LABEL)
        self._device_combo = ttk.Combobox(
            dev_row,
            textvariable=self._device_var,
            state="readonly",
            width=36,
        )
        self._device_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self._device_combo.bind("<<ComboboxSelected>>", self._handle_device_change)
        self._refresh_dev_btn = tk.Button(
            dev_row,
            text="↻",
            command=self._populate_audio_devices,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=0,
            cursor="hand2",
        )
        self._refresh_dev_btn.pack(side=tk.RIGHT)
        self._populate_audio_devices()

        prompt_row = tk.Frame(pc_card, bg=card)
        prompt_row.pack(fill=tk.X)
        tk.Label(
            prompt_row,
            text="Từ vựng VI+EN:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        self._prompt_var = tk.StringVar(value=controller.config.whisper_initial_prompt)
        self._prompt_entry = tk.Entry(
            prompt_row,
            textvariable=self._prompt_var,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            relief=tk.FLAT,
            font=("Segoe UI", 8),
        )
        self._prompt_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=2)
        self._prompt_entry.bind("<FocusOut>", self._handle_prompt_save)
        self._prompt_entry.bind("<Return>", self._handle_prompt_save)

        # Tiny AI Post-Editor Card
        ai_card = tk.Frame(
            voice_tab,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        ai_card.pack(fill=tk.X)
        tk.Label(
            ai_card,
            text="✨ Tiny AI Biên soạn & Agent Fallback (Offline — ĐT + PC)",
            bg=card,
            fg="#34D399",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        ai_mode_row = tk.Frame(ai_card, bg=card)
        ai_mode_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            ai_mode_row,
            text="Chế độ AI:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        ai_mode_values = [
            _format_tiny_ai_mode_display(m) for m in ("off", "format", "polish")
        ]
        self._ai_mode_var = tk.StringVar(
            value=_format_tiny_ai_mode_display(controller.config.tiny_ai_mode)
        )
        self._ai_mode_combo = ttk.Combobox(
            ai_mode_row,
            textvariable=self._ai_mode_var,
            values=ai_mode_values,
            state="readonly",
            width=40,
        )
        self._ai_mode_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._ai_mode_combo.bind("<<ComboboxSelected>>", self._handle_ai_mode_change)

        ai_model_row = tk.Frame(ai_card, bg=card)
        ai_model_row.pack(fill=tk.X, pady=(0, 2))
        tk.Label(
            ai_model_row,
            text="Model Tiny AI:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        ai_model_values = [
            _format_tiny_ai_model_display(m) for m in RECOMMENDED_TINY_AI_MODELS
        ]
        current_ai_model_disp = _format_tiny_ai_model_display(
            controller.config.tiny_ai_model
        )
        if current_ai_model_disp not in ai_model_values:
            ai_model_values.append(current_ai_model_disp)
        self._ai_model_var = tk.StringVar(value=current_ai_model_disp)
        self._ai_model_combo = ttk.Combobox(
            ai_model_row,
            textvariable=self._ai_model_var,
            values=ai_model_values,
            state="readonly",
            width=40,
        )
        self._ai_model_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._ai_model_combo.bind("<<ComboboxSelected>>", self._handle_ai_model_change)

        self._agent_ai_var = tk.BooleanVar(
            value=controller.config.agent_ai_fallback
        )
        tk.Checkbutton(
            ai_card,
            text=f"⚡ Agent AI fallback ({controller.config.agent_hotkey}): dùng Tiny AI khi lệnh phức tạp",
            variable=self._agent_ai_var,
            command=self._handle_agent_ai_toggle,
            bg=card,
            fg="#FDE68A",
            activebackground=card,
            activeforeground="#FFFFFF",
            selectcolor=bg,
            font=("Segoe UI", 8),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        # ==================================================================
        # TAB 3: 📖 TỪ ĐIỂN & NGỮ CẢNH (Embedded directly in Hub)
        # ==================================================================
        glossary_tab = self._tab_frames["glossary"]
        g_state = controller.get_glossary_state()

        g_toggle_card = tk.Frame(
            glossary_tab,
            bg=card,
            padx=10,
            pady=5,
            highlightbackground=border,
            highlightthickness=1,
        )
        g_toggle_card.pack(fill=tk.X, pady=(0, 6))

        self._glossary_enabled_var = tk.BooleanVar(
            value=bool(g_state.get("glossary_enabled", True))
        )
        tk.Checkbutton(
            g_toggle_card,
            text="Tự động sửa từ nghe nhầm 0 ms (áp dụng ĐT & PC)",
            variable=self._glossary_enabled_var,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 8),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        self._domain_enabled_var = tk.BooleanVar(
            value=bool(g_state.get("domain_context_enabled", True))
        )
        tk.Checkbutton(
            g_toggle_card,
            text="Nhớ ngữ cảnh (Tên cửa sổ đang mở + 3 câu gần nhất + Keywords)",
            variable=self._domain_enabled_var,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 8),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        kw_card = tk.Frame(
            glossary_tab,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        kw_card.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            kw_card,
            text="Từ khóa chuyên ngành (cách nhau dấu phẩy):",
            bg=card,
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 3))
        self._kw_text = tk.Text(
            kw_card,
            height=2,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            relief=tk.FLAT,
            font=("Consolas", 9),
            wrap=tk.WORD,
        )
        self._kw_text.pack(fill=tk.X)
        self._kw_text.insert("1.0", ", ".join(g_state.get("user_keywords", [])))

        al_card = tk.Frame(
            glossary_tab,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        al_card.pack(fill=tk.BOTH, expand=True, pady=(0, 6))
        tk.Label(
            al_card,
            text="Cặp sửa nhanh nghe nhầm = từ đúng (mỗi dòng 1 cặp):",
            bg=card,
            fg="#34D399",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 3))
        self._aliases_text = tk.Text(
            al_card,
            height=5,
            bg=bg,
            fg="#FDE68A",
            insertbackground=fg,
            relief=tk.FLAT,
            font=("Consolas", 9),
            wrap=tk.NONE,
        )
        self._aliases_text.pack(fill=tk.BOTH, expand=True)
        aliases_dict = g_state.get("user_aliases", {})
        if isinstance(aliases_dict, dict):
            self._aliases_text.insert(
                "1.0", "\n".join(f"{k} = {v}" for k, v in aliases_dict.items())
            )

        self._glossary_ctx_var = tk.StringVar(value="")
        ctx_card = tk.Frame(
            glossary_tab,
            bg="#1E293B",
            padx=10,
            pady=4,
            highlightbackground="#334155",
            highlightthickness=1,
        )
        ctx_card.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            ctx_card,
            textvariable=self._glossary_ctx_var,
            bg="#1E293B",
            fg="#E2E8F0",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=600,
        ).pack(fill=tk.X)

        g_btns = tk.Frame(glossary_tab, bg=bg)
        g_btns.pack(fill=tk.X)
        self._glossary_save_btn = tk.Button(
            g_btns,
            text="💾 Lưu & Đồng bộ ĐT↔PC",
            command=self._handle_glossary_save,
            bg="#22C55E",
            fg="#052E16",
            activebackground="#16A34A",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._glossary_save_btn.pack(side=tk.LEFT, padx=(0, 6))
        self._glossary_reset_btn = tk.Button(
            g_btns,
            text="↺ Khôi phục mặc định",
            command=self._handle_glossary_restore_defaults,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=9,
            pady=4,
            cursor="hand2",
        )
        self._glossary_reset_btn.pack(side=tk.LEFT)
        self._refresh_glossary_preview(g_state)

        # ==================================================================
        # TAB 4: 📊 HỆ THỐNG (RAM/Pin + ROI summary + Windows Startup)
        # ==================================================================
        system_tab = self._tab_frames["system"]

        hw_row = tk.Frame(system_tab, bg=bg)
        hw_row.pack(fill=tk.X, pady=(0, 8))

        lap_card = tk.Frame(
            hw_row,
            bg=card,
            padx=10,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        lap_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        tk.Label(
            lap_card,
            text="💻 Laptop (PC Companion)",
            bg=card,
            fg="#38BDF8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._sys_laptop_var = tk.StringVar(value="Đang đo...")
        tk.Label(
            lap_card,
            textvariable=self._sys_laptop_var,
            bg=card,
            fg=fg,
            font=("Consolas", 8),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))
        self._unload_ai_btn = tk.Button(
            lap_card,
            text="🧹 Giải phóng RAM AI",
            command=self._handle_unload_ai,
            bg="#4F46E5",
            fg="#FFFFFF",
            activebackground="#4338CA",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self._unload_ai_btn.pack(anchor="w")

        ph_card = tk.Frame(
            hw_row,
            bg=card,
            padx=10,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        ph_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0))
        tk.Label(
            ph_card,
            text="📱 Điện thoại (Android)",
            bg=card,
            fg="#34D399",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._sys_phone_var = tk.StringVar(value="Chưa kết nối điện thoại")
        tk.Label(
            ph_card,
            textvariable=self._sys_phone_var,
            bg=card,
            fg=fg,
            font=("Consolas", 8),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X)

        roi_card = tk.Frame(
            system_tab,
            bg=card,
            padx=10,
            pady=7,
            highlightbackground=border,
            highlightthickness=1,
        )
        roi_card.pack(fill=tk.X, pady=(0, 8))
        roi_hdr = tk.Frame(roi_card, bg=card)
        roi_hdr.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            roi_hdr,
            text="⚡ Giá trị sử dụng (so với gõ tay 40 từ/phút)",
            bg=card,
            fg="#FDE047",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        self._stats_btn = tk.Button(
            roi_hdr,
            text="📊 Biểu đồ chi tiết",
            command=self._handle_open_stats,
            bg="#0E7490",
            fg="#FFFFFF",
            activebackground="#0891B2",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._stats_btn.pack(side=tk.RIGHT)

        roi_grid = tk.Frame(roi_card, bg=card)
        roi_grid.pack(fill=tk.X)
        for c_idx, h_text in enumerate(("Chỉ số", "Hôm nay", "7 ngày qua", "Tổng cộng")):
            tk.Label(
                roi_grid,
                text=h_text,
                bg=card,
                fg=muted if c_idx == 0 else "#93C5FD",
                font=("Segoe UI", 8, "bold"),
                anchor="w" if c_idx == 0 else "e",
                width=22 if c_idx == 0 else 13,
            ).grid(row=0, column=c_idx, sticky="ew", padx=4, pady=1)

        self._sys_roi_vars: dict[tuple[str, str], tk.StringVar] = {}
        for r_idx, (row_key, row_label) in enumerate(
            (
                ("active", "Thời lượng mở (phút)"),
                ("words", "Tổng từ nhập (ĐT/PC)"),
                ("utterances", "Số câu / Lệnh"),
                ("saved", "⏱ Phút tiết kiệm"),
            ),
            start=1,
        ):
            is_saved = row_key == "saved"
            tk.Label(
                roi_grid,
                text=row_label,
                bg=card,
                fg="#4ADE80" if is_saved else fg,
                font=("Segoe UI", 8, "bold" if is_saved else "normal"),
                anchor="w",
            ).grid(row=r_idx, column=0, sticky="w", padx=4, pady=1)
            for c_idx, period in enumerate(("today", "last_7_days", "all_time"), start=1):
                var = tk.StringVar(value="0")
                self._sys_roi_vars[(row_key, period)] = var
                tk.Label(
                    roi_grid,
                    textvariable=var,
                    bg=card,
                    fg="#4ADE80" if is_saved else fg,
                    font=("Consolas", 8, "bold" if is_saved else "normal"),
                    anchor="e",
                ).grid(row=r_idx, column=c_idx, sticky="e", padx=4, pady=1)

        sys_opts = tk.Frame(
            system_tab,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        sys_opts.pack(fill=tk.X, pady=(0, 6))
        self._startup_var = tk.BooleanVar(value=is_startup_enabled())
        self._startup_check = tk.Checkbutton(
            sys_opts,
            text="Khởi động cùng Windows",
            variable=self._startup_var,
            command=self._handle_startup_toggle,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            cursor="hand2",
        )
        self._startup_check.pack(fill=tk.X)

        guide_card = tk.Frame(
            system_tab,
            bg="#1E293B",
            padx=10,
            pady=5,
            highlightbackground="#334155",
            highlightthickness=1,
        )
        guide_card.pack(fill=tk.X)
        tk.Label(
            guide_card,
            text="💡 Bấm ⏹ chốt ngay, ✕ hủy xóa nháp • Bấm ⚡ hoặc Ctrl+Alt+A để ra lệnh phím tắt Windows.",
            bg="#1E293B",
            fg="#E2E8F0",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            wraplength=600,
            anchor="w",
        ).pack(fill=tk.X)

        # ==================================================================
        # SLIM PERSISTENT BOTTOM BAR
        # ==================================================================
        tk.Frame(container, bg=border, height=1).pack(fill=tk.X, pady=(10, 8))
        bottom_bar = tk.Frame(container, bg=bg)
        bottom_bar.pack(fill=tk.X)

        self._history_btn = tk.Button(
            bottom_bar,
            text="🕘 Lịch sử 30 câu",
            command=self._handle_open_history,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._history_btn.pack(side=tk.LEFT, padx=(0, 6))

        self._open_log_btn = tk.Button(
            bottom_bar,
            text="📄 Log",
            command=self._handle_open_log,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._open_log_btn.pack(side=tk.LEFT)

        self._quit_btn = tk.Button(
            bottom_bar,
            text="Thoát",
            command=self._handle_quit_app,
            bg="#DC2626",
            fg="#FFFFFF",
            activebackground="#B91C1C",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        )
        self._quit_btn.pack(side=tk.RIGHT)

        self._hide_pill_btn = tk.Button(
            bottom_bar,
            text="— Ẩn pill",
            command=self._handle_hide_pill,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._hide_pill_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # Backwards-compat alias if any caller references _glossary_btn
        self._glossary_btn = self._tab_buttons["glossary"]

        self.set_tab(initial_tab)
        self._refresh_qr_code(force=True)
        self._refresh_live_state()

        # Center cleanly within viewport so nothing clips on 1366x768 screens
        win.update_idletasks()
        req_w = win.winfo_reqwidth()
        req_h = win.winfo_reqheight()
        screen_w = win.winfo_screenwidth()
        screen_h = win.winfo_screenheight()
        pos_x = max(16, (screen_w - req_w) // 2)
        pos_y = max(16, (screen_h - req_h) // 2 - 16)
        win.geometry(f"+{pos_x}+{pos_y}")

    def set_tab(self, tab_name: str) -> None:
        """Switch the active tab in the 4-tab Control Center Hub."""
        target = tab_name if tab_name in self._tab_frames else "connect"
        self._active_tab = target
        for key, frame in self._tab_frames.items():
            btn = self._tab_buttons[key]
            if key == target:
                frame.tkraise()
                btn.configure(bg="#0E7490", fg="#FFFFFF")
            else:
                btn.configure(bg="#111114", fg="#A1A1AA")
        if target == "glossary":
            self._refresh_glossary_preview()
        elif target == "system":
            self._refresh_system_summary()

    def _set_qr_mode(self, mode: str) -> None:
        target_mode = "iphone" if mode == "iphone" else "android"
        self._qr_mode = target_mode
        if target_mode == "iphone":
            self._qr_tab_android.configure(bg="#27272A", fg="#A1A1AA")
            self._qr_tab_iphone.configure(bg="#0284C7", fg="#FFFFFF")
            self._copy_ip_btn.configure(text="Chép Link iPhone")
            self._qr_hint_var.set(
                "Quét bằng Camera iPhone → Safari → Chia sẻ → Thêm vào MH chính (0đ)"
            )
            if not self._is_lan_running():
                self._lan_var.set(True)
                self._handle_toggle_lan()
        else:
            self._qr_tab_android.configure(bg="#0E7490", fg="#FFFFFF")
            self._qr_tab_iphone.configure(bg="#27272A", fg="#A1A1AA")
            self._copy_ip_btn.configure(text="Sao chép IP")
            self._qr_hint_var.set(
                "Mở PocketHID Android → Quét mã QR ghép đôi"
            )
        self._refresh_qr_code(force=True)

    def _build_current_pairing_uri(self) -> str:
        lan_ip = get_local_lan_ip()
        self._ip_var.set(lan_ip)
        port = self._controller.config.lan_port
        lan_active = self._is_lan_running()
        if lan_active:
            self._ip_port_var.set(f"Wi-Fi LAN: {lan_ip}:{port}")
        else:
            self._ip_port_var.set(f"Wi-Fi LAN: đang tắt (cổng {port})")

        if self._qr_mode == "iphone":
            if not lan_active:
                return ""
            return build_iphone_pwa_url(
                lan_ip=lan_ip,
                lan_port=port,
                lan_token=self._token_var.get(),
            )

        return build_pairing_uri(
            pc_name=self._pc_name,
            bt_mac=self._bt_mac,
            lan_ip=lan_ip if lan_active else "",
            lan_port=port,
            lan_token=self._token_var.get() if lan_active else "",
        )

    def _refresh_qr_code(self, *, force: bool = False) -> None:
        if self._closed:
            return
        uri = self._build_current_pairing_uri()
        if not uri:
            self._last_qr_uri = ""
            self._qr_photo = None
            self._qr_label.configure(
                image="",
                text="Bật LAN Bridge & Wi-Fi\nđể tạo QR cho iPhone Safari",
                fg="#B45309",
                font=("Segoe UI", 8, "bold"),
            )
            return
        if not force and uri == self._last_qr_uri:
            return
        try:
            from PIL import ImageTk

            qr_img = render_pairing_qr_image(uri, target_px=172)
            photo = ImageTk.PhotoImage(qr_img, master=self.window)
            self._qr_photo = photo  # Keep strong reference to prevent GC!
            self._qr_label.configure(image=self._qr_photo, text="")
            self._last_qr_uri = uri
        except Exception:
            logger.exception("Failed to render pairing QR code")
            self._qr_label.configure(
                image="",
                text="Không thể tạo mã QR",
                fg="#DC2626",
            )

    def _rotate_token_and_qr(self) -> None:
        new_token = generate_lan_token()
        self._controller.config.lan_token = new_token
        save_config(self._controller.config, config_path=self._config_path)
        if self._on_rotate_token is not None:
            try:
                self._on_rotate_token(new_token)
            except Exception as exc:
                logger.exception("Failed rotating live LAN server token")
                self._on_toast(f"Lỗi làm mới Token: {exc}")
                return
        self._token_var.set(new_token)
        self._refresh_qr_code(force=True)
        self._rotate_btn.configure(text="Đã làm mới!")
        self._on_toast("Đã làm mới Token & Mã QR!")
        self.window.after(
            1800,
            lambda: (
                self._rotate_btn.configure(text="↻ Làm mới QR")
                if not self._closed
                else None
            ),
        )

    def _copy_to_clipboard(self, text: str) -> None:
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        self.window.update()

    def _copy_ip(self) -> None:
        if self._qr_mode == "iphone":
            url = build_iphone_pwa_url(
                lan_ip=self._ip_var.get(),
                lan_port=self._controller.config.lan_port,
                lan_token=self._token_var.get(),
            )
            if url:
                self._copy_to_clipboard(url)
                self._copy_ip_btn.configure(text="Đã chép Link!")
                self._on_toast("Đã sao chép Link Safari cho iPhone!")
            else:
                self._on_toast("Chưa có IP Wi-Fi LAN hợp lệ!")
            self.window.after(
                1800,
                lambda: (
                    self._copy_ip_btn.configure(
                        text="Chép Link iPhone" if self._qr_mode == "iphone" else "Sao chép IP"
                    )
                    if not self._closed
                    else None
                ),
            )
            return

        self._copy_to_clipboard(self._ip_var.get())
        self._copy_ip_btn.configure(text="Đã chép IP!")
        self._on_toast(f"Đã sao chép IP: {self._ip_var.get()}")
        self.window.after(
            1800,
            lambda: (
                self._copy_ip_btn.configure(
                    text="Chép Link iPhone" if self._qr_mode == "iphone" else "Sao chép IP"
                )
                if not self._closed
                else None
            ),
        )

    def _copy_token(self) -> None:
        self._copy_to_clipboard(self._token_var.get())
        self._copy_tok_btn.configure(text="Đã chép!")
        self._on_toast("Đã sao chép Token ghép đôi!")
        self.window.after(
            1800,
            lambda: (
                self._copy_tok_btn.configure(text="Chép Token")
                if not self._closed
                else None
            ),
        )

    def _handle_toggle_lan(self) -> None:
        desired = bool(self._lan_var.get())
        try:
            active = self._on_toggle_lan(desired)
        except Exception as exc:
            logger.exception("Failed toggling LAN bridge from settings dialog")
            self._lan_var.set(self._is_lan_running())
            self._on_toast(f"Lỗi LAN: {exc}")
            return
        self._lan_var.set(active)
        self._refresh_qr_code(force=True)
        self._on_toast("LAN Bridge: BẬT" if active else "LAN Bridge: TẮT")

    def _handle_startup_toggle(self) -> None:
        desired = bool(self._startup_var.get())
        ok = set_startup_enabled(desired)
        if not ok:
            self._startup_var.set(is_startup_enabled())
            self._on_toast("Không thể cập nhật tự khởi động Windows")
            return
        self._on_toast(
            "Khởi động cùng Windows: BẬT"
            if desired
            else "Khởi động cùng Windows: TẮT"
        )

    def _handle_hide_pill(self) -> None:
        if self._on_hide_pill is not None:
            self._on_hide_pill()

    def _handle_open_log(self) -> None:
        if open_desktop_log_file():
            self._on_toast("Đã mở desktop.log")
        else:
            self._on_toast("Không mở được desktop.log")

    def _handle_open_stats(self) -> None:
        if self._on_open_stats is not None:
            self._on_open_stats()

    def _handle_open_glossary(self) -> None:
        self.set_tab("glossary")

    def _handle_open_history(self) -> None:
        if self._on_open_history is not None:
            self._on_open_history()

    def _handle_unload_ai(self) -> None:
        self._controller.unload_ai_models()
        self._on_toast("Đã giải phóng RAM model AI")
        self._refresh_system_summary()

    def _refresh_glossary_preview(self, state: dict[str, Any] | None = None) -> None:
        cur = state if state is not None else self._controller.get_glossary_state()
        win_title = str(cur.get("window_title") or "Chưa ghi nhận")
        recent = cur.get("recent_sentences") or []
        recent_preview = " | ".join(recent[-3:]) if recent else "(chưa có câu gần đây)"
        updated_at = int(cur.get("updated_at") or 0)
        sync_label = (
            time.strftime("%H:%M:%S %d/%m", time.localtime(updated_at))
            if updated_at > 0
            else "Chưa đồng bộ lần nào"
        )
        self._glossary_ctx_var.set(
            f"🪟 App: {win_title}  •  🔄 Đồng bộ ĐT↔PC: {sync_label}\n"
            f"💬 3 câu gần nhất: {_truncate_preview(recent_preview, max_chars=96)}"
        )

    def _handle_glossary_restore_defaults(self) -> None:
        self._kw_text.delete("1.0", self._tk.END)
        self._kw_text.insert("1.0", ", ".join(DEFAULT_USER_KEYWORDS))
        self._aliases_text.delete("1.0", self._tk.END)
        self._aliases_text.insert(
            "1.0",
            "\n".join(f"{k} = {v}" for k, v in DEFAULT_USER_ALIASES.items()),
        )
        self._on_toast("Đã nạp bộ mặc định (bấm Lưu để áp dụng)")

    def _handle_glossary_save(self) -> None:
        raw_kw = self._kw_text.get("1.0", self._tk.END)
        keywords = [
            part.strip()
            for part in raw_kw.replace("\n", ",").split(",")
            if part.strip()
        ]
        raw_al = self._aliases_text.get("1.0", self._tk.END)
        aliases: dict[str, str] = {}
        for line in raw_al.splitlines():
            clean_line = line.strip()
            if not clean_line or clean_line.startswith("#"):
                continue
            sep = "=" if "=" in clean_line else ("->" if "->" in clean_line else "")
            if not sep:
                continue
            left, right = clean_line.split(sep, 1)
            k = left.strip().lower()
            v = right.strip()
            if k and v:
                aliases[k] = v

        self._controller.set_glossary_settings(
            glossary_enabled=bool(self._glossary_enabled_var.get()),
            domain_context_enabled=bool(self._domain_enabled_var.get()),
            user_keywords=keywords,
            user_aliases=aliases,
            persist=True,
        )
        self._refresh_glossary_preview()
        self._on_toast(f"Đã lưu & đồng bộ {len(keywords)} từ khóa, {len(aliases)} cặp!")

    def _refresh_system_summary(self) -> None:
        try:
            summary = self._controller.get_usage_summary()
            lap = summary["laptop"]
            if lap["has_battery"] and lap["battery_pct"] >= 0:
                if lap["charging"]:
                    lap_bat = f"{lap['battery_pct']}% (Sạc)"
                elif lap["battery_drain_per_hr"] is not None:
                    lap_bat = f"{lap['battery_pct']}% (-{lap['battery_drain_per_hr']:.1f}%/h)"
                else:
                    lap_bat = f"{lap['battery_pct']}% (Đang đo)"
            else:
                lap_bat = "Nguồn AC / Desktop"
            self._sys_laptop_var.set(
                f"App RAM: {lap['app_ram_mb']:.1f} MB\n"
                f"RAM máy: {lap['sys_ram_used_gb']:.1f}/{lap['sys_ram_total_gb']:.1f} GB ({lap['sys_ram_used_pct']:.0f}%)\n"
                f"Pin PC : {lap_bat}"
            )

            ph = summary["phone"]
            if ph["connected"]:
                lock_tag = "🔒 Khóa" if ph.get("screen_locked") else "🔓 Mở"
                if ph["battery_pct"] >= 0:
                    temp_s = (
                        f" • {ph['battery_temp_c']:.1f}°C"
                        if ph.get("battery_temp_c") is not None
                        else ""
                    )
                    if ph["charging"]:
                        ph_bat = f"{ph['battery_pct']}% (Sạc){temp_s}"
                    elif ph.get("battery_drain_per_hr") is not None:
                        ph_bat = f"{ph['battery_pct']}% (-{ph['battery_drain_per_hr']:.1f}%/h){temp_s}"
                    else:
                        ph_bat = f"{ph['battery_pct']}% (Đang đo){temp_s}"
                else:
                    ph_bat = "Chờ dữ liệu ĐT..."
                ram_line = (
                    f"{ph['app_ram_mb']:.0f} MB (Máy: {ph['sys_ram_used_pct']:.0f}%)"
                    if ph["app_ram_mb"] > 0 or ph["sys_ram_used_pct"] > 0
                    else "Chờ đồng bộ (30s)"
                )
                self._sys_phone_var.set(
                    f"Máy    : {ph['device_name'] or 'Android'} ({lock_tag})\n"
                    f"App RAM: {ram_line}\n"
                    f"Pin ĐT : {ph_bat}"
                )
            else:
                self._sys_phone_var.set(
                    "Máy    : Chưa kết nối\nApp RAM: —\nPin ĐT : —"
                )

            for period in ("today", "last_7_days", "all_time"):
                agg = summary[period]
                self._sys_roi_vars[("active", period)].set(f"{agg['active_minutes']:.1f} p")
                self._sys_roi_vars[("words", period)].set(
                    f"{agg['total_words']} ({agg['words_phone']}/{agg['words_pc']})"
                )
                self._sys_roi_vars[("utterances", period)].set(
                    f"{agg['total_utterances']} / {agg['commands_count']}"
                )
                self._sys_roi_vars[("saved", period)].set(
                    f"~{agg['estimated_minutes_saved']:.1f} p"
                )
        except Exception:
            logger.debug("System summary refresh failed", exc_info=True)

    def _handle_live_type_toggle(self) -> None:
        self._controller.set_live_type_enabled(
            bool(self._live_type_var.get()), persist=True
        )

    def _handle_inline_punct_toggle(self) -> None:
        self._controller.set_inline_voice_punctuation(
            bool(self._inline_punct_var.get()), persist=True
        )

    def _handle_ai_mode_change(self, _event: Any = None) -> None:
        selected = _parse_tiny_ai_mode_display(self._ai_mode_var.get())
        self._controller.set_tiny_ai_mode(selected, persist=True)

    def _handle_ai_model_change(self, _event: Any = None) -> None:
        selected = _parse_tiny_ai_model_display(self._ai_model_var.get())
        if selected:
            self._controller.set_tiny_ai_model(selected, persist=True)

    def _handle_agent_ai_toggle(self) -> None:
        self._controller.set_agent_ai_fallback(
            bool(self._agent_ai_var.get()), persist=True
        )

    def _handle_prompt_save(self, _event: Any = None) -> None:
        new_val = self._prompt_var.get().strip()
        if new_val != self._controller.config.whisper_initial_prompt:
            self._controller.set_whisper_initial_prompt(new_val, persist=True)

    def _handle_quit_app(self) -> None:
        if self._on_quit_app is not None:
            self._on_quit_app()
        else:
            self.close()

    def _handle_trailing_space_toggle(self) -> None:
        self._controller.set_append_trailing_space(
            bool(self._trailing_space_var.get()), persist=True
        )

    def _handle_mic_change(self) -> None:
        self._controller.set_mic_source(self._mic_var.get(), persist=True)

    def _handle_lang_change(self) -> None:
        self._controller.set_language(self._lang_var.get(), persist=True)

    def _populate_audio_devices(self) -> None:
        devices = list_input_devices()
        values = [_DEFAULT_DEVICE_LABEL] + [name for _idx, name in devices]
        saved = self._controller.config.audio_input_device.strip()
        if saved and saved not in values:
            values.append(saved)
        self._device_combo.configure(values=values)
        self._device_var.set(saved if saved else _DEFAULT_DEVICE_LABEL)

    def _handle_model_change(self, _event: Any = None) -> None:
        selected = _parse_whisper_model_display(self._model_var.get())
        if selected:
            self._controller.set_whisper_model(selected, persist=True)

    def _handle_device_change(self, _event: Any = None) -> None:
        selected = self._device_var.get().strip()
        device_val = None if (not selected or selected == _DEFAULT_DEVICE_LABEL) else selected
        self._controller.set_audio_device(device_val, persist=True)

    def _refresh_live_state(self) -> None:
        if self._closed:
            return
        try:
            st = self._controller.get_status()
            bt_running = bool(st.get("bluetooth_bridge_running", False))
            phone_connected = bool(st.get("phone_connected", False))
            phone_transport = str(st.get("phone_transport", ""))
            dev = str(st.get("phone_device") or "Android")
            short_dev = _truncate_preview(dev, max_chars=18)

            if phone_connected and phone_transport == "bluetooth":
                self._header_status_var.set(f"🟢 BT: {short_dev}")
                self._header_status_pill.configure(bg="#052E16", fg="#4ADE80")
            elif phone_connected and phone_transport == "lan":
                self._header_status_var.set(f"🔵 LAN: {short_dev}")
                self._header_status_pill.configure(bg="#0C4A6E", fg="#38BDF8")
            elif phone_connected:
                self._header_status_var.set(f"🟢 {short_dev}")
                self._header_status_pill.configure(bg="#052E16", fg="#4ADE80")
            else:
                self._header_status_var.set("⚪ Chờ ĐT")
                self._header_status_pill.configure(bg="#27272A", fg="#A1A1AA")

            if bt_running:
                self._bt_bridge_var.set("🟢 Bluetooth Voice sẵn sàng")
                self._bt_bridge_label.configure(fg="#4ADE80")
            else:
                self._bt_bridge_var.set(
                    "🟠 Bluetooth PC chưa bật (dùng Wi-Fi LAN hoặc bật Bluetooth)"
                )
                self._bt_bridge_label.configure(fg="#FBBF24")

            if phone_connected and phone_transport == "bluetooth":
                self._phone_status_var.set(f"📱 Đã kết nối: {dev} (Bluetooth)")
                self._phone_status_label.configure(fg="#4ADE80")
            elif phone_connected and phone_transport == "lan":
                self._phone_status_var.set(f"📱 Đã kết nối: {dev} (Wi-Fi LAN)")
                self._phone_status_label.configure(fg="#4ADE80")
            elif phone_connected:
                self._phone_status_var.set(f"📱 Đã kết nối: {dev}")
                self._phone_status_label.configure(fg="#4ADE80")
            else:
                self._phone_status_var.set("⚪ Chờ kết nối từ điện thoại")
                self._phone_status_label.configure(fg="#A1A1AA")

            self._live_type_var.set(
                bool(self._controller.config.live_type_enabled)
            )
            self._inline_punct_var.set(
                bool(self._controller.config.inline_voice_punctuation)
            )
            self._agent_ai_var.set(
                bool(self._controller.config.agent_ai_fallback)
            )
            self._trailing_space_var.set(
                bool(self._controller.config.append_trailing_space)
            )
            if self.window.focus_get() is not self._ai_mode_combo:
                expected_ai_mode = _format_tiny_ai_mode_display(
                    self._controller.config.tiny_ai_mode
                )
                if self._ai_mode_var.get() != expected_ai_mode:
                    self._ai_mode_var.set(expected_ai_mode)
            if self.window.focus_get() is not self._ai_model_combo:
                expected_ai_model = _format_tiny_ai_model_display(
                    self._controller.config.tiny_ai_model
                )
                if self._ai_model_var.get() != expected_ai_model:
                    self._ai_model_var.set(expected_ai_model)
            self._lan_var.set(self._is_lan_running())
            self._mic_var.set(self._controller.config.mic_source)
            self._lang_var.set(self._controller.config.language)
            if self.window.focus_get() is not self._model_combo:
                expected_model = _format_whisper_model_display(
                    self._controller.config.whisper_model
                )
                if self._model_var.get() != expected_model:
                    self._model_var.set(expected_model)
            if self.window.focus_get() is not self._device_combo:
                expected_dev = (
                    self._controller.config.audio_input_device or _DEFAULT_DEVICE_LABEL
                )
                if self._device_var.get() != expected_dev:
                    self._device_var.set(expected_dev)
            if self.window.focus_get() is not self._prompt_entry:
                expected_prompt = self._controller.config.whisper_initial_prompt
                if self._prompt_var.get() != expected_prompt:
                    self._prompt_var.set(expected_prompt)
            self._refresh_qr_code(force=False)
            if self._active_tab == "system":
                self._refresh_system_summary()
        except Exception:
            logger.debug("Settings dialog live refresh failed", exc_info=True)

        self._refresh_after_id = self.window.after(1000, self._refresh_live_state)

    def bring_to_front(self) -> None:
        """Raise and focus the already-open settings window."""
        if self._closed:
            return
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        """Close the dialog cleanly without quitting the companion."""
        if self._closed:
            return
        self._closed = True
        if self._refresh_after_id is not None:
            try:
                self.window.after_cancel(self._refresh_after_id)
            except Exception:
                pass
            self._refresh_after_id = None
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()


class StatsDashboardDialog:
    """Live Hardware (RAM/Battery) & Usage ROI Statistics Dashboard (``Toplevel``)."""

    def __init__(
        self,
        *,
        parent: Any,
        controller: DesktopCompanionController,
        on_toast: Callable[[str], None],
        on_close: Callable[[], None],
    ) -> None:
        import tkinter as tk

        self._tk = tk
        self._controller = controller
        self._on_toast = on_toast
        self._on_close = on_close
        self._closed = False
        self._refresh_after_id: str | None = None

        bg = "#18181B"
        card = "#27272A"
        border = "#3F3F46"
        fg = "#F4F4F5"
        muted = "#A1A1AA"

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"📊 Thống Kê RAM, Pin & Giá Trị — PocketHID v{__version__}")
        _apply_window_icon(win)
        win.configure(bg=bg)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=bg, padx=14, pady=12)
        container.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            container,
            text="📊 Thống Kê Tài Nguyên (RAM / Pin) & Giá Trị Tạo Ra",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))

        # Row 1: Laptop & Phone Live Hardware Cards side-by-side
        hw_row = tk.Frame(container, bg=bg)
        hw_row.pack(fill=tk.X, pady=(0, 8))

        laptop_card = tk.Frame(
            hw_row,
            bg=card,
            padx=12,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        laptop_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        tk.Label(
            laptop_card,
            text="💻 Laptop (PC Companion)",
            bg=card,
            fg="#38BDF8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._laptop_info_var = tk.StringVar(value="Đang đo...")
        tk.Label(
            laptop_card,
            textvariable=self._laptop_info_var,
            bg=card,
            fg=fg,
            font=("Consolas", 9),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))
        self._unload_btn = tk.Button(
            laptop_card,
            text="🧹 Giải phóng RAM AI",
            command=self._handle_unload_ai,
            bg="#4F46E5",
            fg="#FFFFFF",
            activebackground="#4338CA",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self._unload_btn.pack(anchor="w")

        phone_card = tk.Frame(
            hw_row,
            bg=card,
            padx=12,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        phone_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
        tk.Label(
            phone_card,
            text="📱 Điện thoại (Android)",
            bg=card,
            fg="#34D399",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._phone_info_var = tk.StringVar(value="Chưa kết nối điện thoại")
        tk.Label(
            phone_card,
            textvariable=self._phone_info_var,
            bg=card,
            fg=fg,
            font=("Consolas", 9),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X)

        # Row 2: Value / ROI 3-column summary table
        roi_card = tk.Frame(
            container,
            bg=card,
            padx=12,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        roi_card.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            roi_card,
            text="⚡ Giá Trị Sử Dụng & Thời Gian Tiết Kiệm (so với gõ tay 40 từ/phút)",
            bg=card,
            fg="#FDE047",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        self._roi_grid = tk.Frame(roi_card, bg=card)
        self._roi_grid.pack(fill=tk.X)
        headers = ("Chỉ số", "Hôm nay", "7 ngày qua", "Tổng cộng")
        for c_idx, h_text in enumerate(headers):
            tk.Label(
                self._roi_grid,
                text=h_text,
                bg=card,
                fg=muted if c_idx == 0 else "#93C5FD",
                font=("Segoe UI", 8, "bold"),
                anchor="w" if c_idx == 0 else "e",
                width=22 if c_idx == 0 else 13,
            ).grid(row=0, column=c_idx, sticky="ew", padx=4, pady=2)

        self._roi_vars: dict[tuple[str, str], tk.StringVar] = {}
        row_defs = (
            ("active", "Thời lượng mở app (phút)"),
            ("words", "Tổng số từ đã nhập (ĐT+PC)"),
            ("utterances", "Số câu / Lệnh giọng nói"),
            ("ai_edits", "Số lần Tiny AI biên soạn"),
            ("saved", "⏱ Phút tiết kiệm ước tính"),
        )
        for r_idx, (row_key, row_label) in enumerate(row_defs, start=1):
            is_saved = row_key == "saved"
            tk.Label(
                self._roi_grid,
                text=row_label,
                bg=card,
                fg="#4ADE80" if is_saved else fg,
                font=("Segoe UI", 8, "bold" if is_saved else "normal"),
                anchor="w",
            ).grid(row=r_idx, column=0, sticky="w", padx=4, pady=2)
            for c_idx, period in enumerate(("today", "last_7_days", "all_time"), start=1):
                var = tk.StringVar(value="0")
                self._roi_vars[(row_key, period)] = var
                tk.Label(
                    self._roi_grid,
                    textvariable=var,
                    bg=card,
                    fg="#4ADE80" if is_saved else fg,
                    font=("Consolas", 9, "bold" if is_saved else "normal"),
                    anchor="e",
                ).grid(row=r_idx, column=c_idx, sticky="e", padx=4, pady=2)

        # Row 3: 7-day bar chart rendered on Canvas
        chart_card = tk.Frame(
            container,
            bg=card,
            padx=12,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        chart_card.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            chart_card,
            text="📈 Số từ nhập bằng giọng nói 7 ngày gần nhất",
            bg=card,
            fg="#CBD5E1",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._chart_canvas = tk.Canvas(
            chart_card,
            width=560,
            height=96,
            bg="#18181B",
            highlightthickness=0,
        )
        self._chart_canvas.pack(fill=tk.X)

        # Bottom Actions
        btn_row = tk.Frame(container, bg=bg)
        btn_row.pack(fill=tk.X)
        tk.Button(
            btn_row,
            text="📥 Xuất CSV",
            command=self._handle_export_csv,
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            btn_row,
            text="Đặt lại thống kê",
            command=self._handle_reset,
            bg="#3F3F46",
            fg="#FCA5A5",
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_row,
            text="Đóng",
            command=self.close,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        self._refresh()
        win.update_idletasks()
        req_w = win.winfo_reqwidth()
        req_h = win.winfo_reqheight()
        pos_x = max(16, (win.winfo_screenwidth() - req_w) // 2)
        pos_y = max(16, (win.winfo_screenheight() - req_h) // 2)
        win.geometry(f"+{pos_x}+{pos_y}")

    def _handle_unload_ai(self) -> None:
        self._controller.unload_ai_models()
        self._on_toast("Đã giải phóng RAM model AI")
        self._refresh_once()

    def _handle_export_csv(self) -> None:
        try:
            out_path = Path.home() / ".pockethid" / "pockethid_usage_stats.csv"
            self._controller.usage_stats.export_csv(out_path)
            self._on_toast(f"Đã xuất CSV: {out_path.name}")
            if hasattr(os, "startfile"):
                os.startfile(str(out_path.parent))  # type: ignore[attr-defined]
        except Exception as exc:
            logger.exception("Failed exporting usage stats CSV")
            self._on_toast(f"Lỗi xuất CSV: {exc}")

    def _handle_reset(self) -> None:
        self._controller.usage_stats.reset()
        self._on_toast("Đã đặt lại thống kê")
        self._refresh_once()

    def _draw_7day_chart(self, series: list[dict[str, Any]]) -> None:
        c = self._chart_canvas
        c.delete("all")
        w = 560
        h = 96
        if not series:
            return
        max_words = max(1, max(int(d.get("words", 0)) for d in series))
        slot_w = w / len(series)
        bar_w = min(44, slot_w * 0.52)
        top_pad = 16
        bottom_pad = 20
        usable_h = h - top_pad - bottom_pad

        for idx, item in enumerate(series):
            words = int(item.get("words", 0))
            label = str(item.get("label", ""))
            cx = slot_w * idx + slot_w / 2.0
            bar_h = (words / float(max_words)) * usable_h if words > 0 else 2.0
            y1 = h - bottom_pad
            y0 = y1 - bar_h
            color = "#06B6D4" if words > 0 else "#3F3F46"
            c.create_rectangle(
                cx - bar_w / 2.0, y0, cx + bar_w / 2.0, y1, fill=color, outline=""
            )
            if words > 0:
                c.create_text(
                    cx,
                    y0 - 7,
                    text=str(words),
                    fill="#E4E4E7",
                    font=("Consolas", 8, "bold"),
                )
            c.create_text(
                cx,
                h - 9,
                text=label,
                fill="#A1A1AA",
                font=("Consolas", 8),
            )

    def _refresh_once(self) -> None:
        summary = self._controller.get_usage_summary()
        lap = summary["laptop"]
        if lap["has_battery"] and lap["battery_pct"] >= 0:
            if lap["charging"]:
                lap_bat = f"{lap['battery_pct']}% (Đang sạc)"
            elif lap["battery_drain_per_hr"] is not None:
                lap_bat = f"{lap['battery_pct']}% (-{lap['battery_drain_per_hr']:.1f}%/h)"
            else:
                lap_bat = f"{lap['battery_pct']}% (Đang đo hao...)"
        else:
            lap_bat = "Nguồn AC / Desktop"

        self._laptop_info_var.set(
            f"App RAM : {lap['app_ram_mb']:.1f} MB\n"
            f"RAM máy : {lap['sys_ram_used_gb']:.1f}/{lap['sys_ram_total_gb']:.1f} GB ({lap['sys_ram_used_pct']:.0f}%)\n"
            f"Pin PC  : {lap_bat}"
        )

        ph = summary["phone"]
        if ph["connected"]:
            lock_tag = "🔒 Khóa" if ph.get("screen_locked") else "🔓 Mở"
            if ph["battery_pct"] >= 0:
                temp_s = (
                    f" • {ph['battery_temp_c']:.1f}°C"
                    if ph.get("battery_temp_c") is not None
                    else ""
                )
                if ph["charging"]:
                    ph_bat = f"{ph['battery_pct']}% (Sạc){temp_s}"
                elif ph.get("battery_drain_per_hr") is not None:
                    ph_bat = f"{ph['battery_pct']}% (-{ph['battery_drain_per_hr']:.1f}%/h){temp_s}"
                else:
                    ph_bat = f"{ph['battery_pct']}% (Đang đo...){temp_s}"
            else:
                ph_bat = "Chờ dữ liệu từ ĐT..."
            ram_line = (
                f"{ph['app_ram_mb']:.0f} MB (Máy: {ph['sys_ram_used_pct']:.0f}%)"
                if ph["app_ram_mb"] > 0 or ph["sys_ram_used_pct"] > 0
                else "Chờ đồng bộ (30s)"
            )
            self._phone_info_var.set(
                f"Thiết bị: {ph['device_name'] or 'Android'} ({lock_tag})\n"
                f"App RAM : {ram_line}\n"
                f"Pin ĐT  : {ph_bat}"
            )
        else:
            self._phone_info_var.set(
                "Thiết bị: Chưa kết nối\nApp RAM : —\nPin ĐT  : —"
            )

        for period in ("today", "last_7_days", "all_time"):
            agg = summary[period]
            self._roi_vars[("active", period)].set(f"{agg['active_minutes']:.1f} p")
            self._roi_vars[("words", period)].set(
                f"{agg['total_words']} ({agg['words_phone']}/{agg['words_pc']})"
            )
            self._roi_vars[("utterances", period)].set(
                f"{agg['total_utterances']} / {agg['commands_count']}"
            )
            self._roi_vars[("ai_edits", period)].set(str(agg["ai_edits_count"]))
            self._roi_vars[("saved", period)].set(f"~{agg['estimated_minutes_saved']:.1f} p")

        self._draw_7day_chart(summary.get("daily_series", []))

    def _refresh(self) -> None:
        if self._closed:
            return
        try:
            self._refresh_once()
        except Exception:
            logger.debug("Stats dashboard refresh failed", exc_info=True)
        self._refresh_after_id = self.window.after(2000, self._refresh)

    def bring_to_front(self) -> None:
        if self._closed:
            return
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._refresh_after_id is not None:
            try:
                self.window.after_cancel(self._refresh_after_id)
            except Exception:
                pass
            self._refresh_after_id = None
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()


class GlossaryContextDialog:
    """Compact dialog for Personal Vocabulary Auto-Correct & Domain Context Window."""

    def __init__(
        self,
        *,
        parent: Any,
        controller: DesktopCompanionController,
        on_toast: Callable[[str], None],
        on_close: Callable[[], None],
    ) -> None:
        import tkinter as tk

        self._tk = tk
        self._controller = controller
        self._on_toast = on_toast
        self._on_close = on_close
        self._closed = False

        bg = "#18181B"
        card = "#27272A"
        border = "#3F3F46"
        fg = "#F4F4F5"
        muted = "#A1A1AA"

        state = controller.get_glossary_state()

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"📖 Từ Điển Chuyên Ngành & Ngữ Cảnh — PocketHID v{__version__}")
        _apply_window_icon(win)
        win.configure(bg=bg)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=bg, padx=14, pady=12)
        container.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            container,
            text="📖 Từ Điển Cá Nhân (0 ms) & Bộ Nhớ Ngữ Cảnh (Domain Context Window)",
            bg=bg,
            fg="#C4B5FD",
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))

        # Toggles card
        toggle_card = tk.Frame(
            container,
            bg=card,
            padx=10,
            pady=6,
            highlightbackground=border,
            highlightthickness=1,
        )
        toggle_card.pack(fill=tk.X, pady=(0, 8))

        self._glossary_enabled_var = tk.BooleanVar(
            value=bool(state.get("glossary_enabled", True))
        )
        tk.Checkbutton(
            toggle_card,
            text="Bật Tự động sửa từ nghe nhầm (0 ms — áp dụng cả Mic ĐT & Mic PC)",
            variable=self._glossary_enabled_var,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 9),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        self._domain_enabled_var = tk.BooleanVar(
            value=bool(state.get("domain_context_enabled", True))
        )
        tk.Checkbutton(
            toggle_card,
            text="Bật Bộ nhớ ngữ cảnh (Tên cửa sổ đang mở + 3 câu gần nhất + Keywords cho STT & Tiny AI)",
            variable=self._domain_enabled_var,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 9),
            anchor="w",
            cursor="hand2",
        ).pack(fill=tk.X)

        # Keywords card
        kw_card = tk.Frame(
            container,
            bg=card,
            padx=10,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        kw_card.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            kw_card,
            text="Từ khóa chuyên ngành (cách nhau bằng dấu phẩy — bơm vào Whisper & Tiny AI):",
            bg=card,
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._kw_text = tk.Text(
            kw_card,
            width=72,
            height=3,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            relief=tk.FLAT,
            font=("Consolas", 9),
            wrap=tk.WORD,
        )
        self._kw_text.pack(fill=tk.X)
        self._kw_text.insert("1.0", ", ".join(state.get("user_keywords", [])))

        # Aliases card (mishearing = replacement)
        al_card = tk.Frame(
            container,
            bg=card,
            padx=10,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        al_card.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            al_card,
            text="Cặp sửa nhanh Nghe nhầm = Từ đúng (mỗi dòng 1 cặp, tự bảo vệ từ ghép tiếng Việt):",
            bg=card,
            fg="#34D399",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        self._aliases_text = tk.Text(
            al_card,
            width=72,
            height=7,
            bg=bg,
            fg="#FDE68A",
            insertbackground=fg,
            relief=tk.FLAT,
            font=("Consolas", 9),
            wrap=tk.NONE,
        )
        self._aliases_text.pack(fill=tk.X)
        aliases_dict = state.get("user_aliases", {})
        if isinstance(aliases_dict, dict):
            lines = [f"{k} = {v}" for k, v in aliases_dict.items()]
            self._aliases_text.insert("1.0", "\n".join(lines))

        # Live Domain Context Preview card
        ctx_card = tk.Frame(
            container,
            bg="#1E293B",
            padx=10,
            pady=6,
            highlightbackground="#334155",
            highlightthickness=1,
        )
        ctx_card.pack(fill=tk.X, pady=(0, 8))
        win_title = str(state.get("window_title") or "Chưa ghi nhận")
        recent = state.get("recent_sentences") or []
        recent_preview = " | ".join(recent[-3:]) if recent else "(chưa có câu gần đây)"
        updated_at = int(state.get("updated_at") or 0)
        sync_label = (
            time.strftime("%H:%M:%S %d/%m", time.localtime(updated_at))
            if updated_at > 0
            else "Chưa đồng bộ lần nào"
        )
        tk.Label(
            ctx_card,
            text=(
                f"🪟 Ngữ cảnh gần nhất — App: {win_title}  •  🔄 Đồng bộ ĐT↔PC: {sync_label}\n"
                f"💬 3 câu gần nhất: {_truncate_preview(recent_preview, max_chars=96)}"
            ),
            bg="#1E293B",
            fg="#E2E8F0",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=540,
        ).pack(fill=tk.X)

        # Bottom buttons
        btn_row = tk.Frame(container, bg=bg)
        btn_row.pack(fill=tk.X)
        tk.Button(
            btn_row,
            text="💾 Lưu & Áp dụng",
            command=self._handle_save,
            bg="#22C55E",
            fg="#052E16",
            activebackground="#16A34A",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            btn_row,
            text="↺ Khôi phục mặc định",
            command=self._handle_restore_defaults,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_row,
            text="Đóng",
            command=self.close,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        win.update_idletasks()
        req_w = win.winfo_reqwidth()
        req_h = win.winfo_reqheight()
        pos_x = max(16, (win.winfo_screenwidth() - req_w) // 2)
        pos_y = max(16, (win.winfo_screenheight() - req_h) // 2)
        win.geometry(f"+{pos_x}+{pos_y}")

    def _handle_restore_defaults(self) -> None:
        self._kw_text.delete("1.0", self._tk.END)
        self._kw_text.insert("1.0", ", ".join(DEFAULT_USER_KEYWORDS))
        self._aliases_text.delete("1.0", self._tk.END)
        self._aliases_text.insert(
            "1.0",
            "\n".join(f"{k} = {v}" for k, v in DEFAULT_USER_ALIASES.items()),
        )
        self._on_toast("Đã nạp lại bộ từ điển mặc định (bấm Lưu để áp dụng)")

    def _handle_save(self) -> None:
        raw_kw = self._kw_text.get("1.0", self._tk.END)
        keywords = [
            part.strip()
            for part in raw_kw.replace("\n", ",").split(",")
            if part.strip()
        ]
        raw_al = self._aliases_text.get("1.0", self._tk.END)
        aliases: dict[str, str] = {}
        for line in raw_al.splitlines():
            clean_line = line.strip()
            if not clean_line or clean_line.startswith("#"):
                continue
            sep = "=" if "=" in clean_line else ("->" if "->" in clean_line else "")
            if not sep:
                continue
            left, right = clean_line.split(sep, 1)
            k = left.strip().lower()
            v = right.strip()
            if k and v:
                aliases[k] = v

        self._controller.set_glossary_settings(
            glossary_enabled=bool(self._glossary_enabled_var.get()),
            domain_context_enabled=bool(self._domain_enabled_var.get()),
            user_keywords=keywords,
            user_aliases=aliases,
            persist=True,
        )
        self._on_toast(f"Đã lưu {len(keywords)} từ khóa & {len(aliases)} cặp sửa nhanh!")
        self.close()

    def bring_to_front(self) -> None:
        if self._closed:
            return
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()


class RecentTranscriptsDialog:
    """100% local Anti-Loss history dialog for recovering recent dictations."""

    def __init__(
        self,
        *,
        parent: Any,
        controller: DesktopCompanionController,
        on_toast: Callable[[str], None],
        on_close: Callable[[], None],
    ) -> None:
        import tkinter as tk

        self._tk = tk
        self._controller = controller
        self._on_toast = on_toast
        self._on_close = on_close
        self._closed = False
        self._items: list[dict[str, Any]] = []

        bg = "#18181B"
        card = "#27272A"
        border = "#3F3F46"
        fg = "#F4F4F5"
        muted = "#A1A1AA"

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"🕘 Lịch Sử Câu Vừa Nói (Anti-Loss) — PocketHID v{__version__}")
        _apply_window_icon(win)
        win.configure(bg=bg)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=bg, padx=14, pady=12)
        container.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            container,
            text="🕘 Lịch Sử 30 Câu Gần Đây (Lưu Cục Bộ — Chống Mất Văn Bản)",
            bg=bg,
            fg="#38BDF8",
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        list_card = tk.Frame(
            container,
            bg=card,
            padx=8,
            pady=8,
            highlightbackground=border,
            highlightthickness=1,
        )
        list_card.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self._listbox = tk.Listbox(
            list_card,
            width=76,
            height=10,
            bg=bg,
            fg=fg,
            selectbackground="#0E7490",
            selectforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 9),
            activestyle="none",
        )
        self._listbox.pack(fill=tk.X)
        self._listbox.bind("<<ListboxSelect>>", self._on_select)

        self._preview = tk.Text(
            list_card,
            width=76,
            height=5,
            bg="#0F172A",
            fg="#E2E8F0",
            relief=tk.FLAT,
            font=("Consolas", 9),
            wrap=tk.WORD,
        )
        self._preview.pack(fill=tk.X, pady=(8, 0))
        self._preview.configure(state=tk.DISABLED)

        btn_row = tk.Frame(container, bg=bg)
        btn_row.pack(fill=tk.X)
        tk.Button(
            btn_row,
            text="📋 Sao chép đoạn đang chọn",
            command=self._handle_copy_selected,
            bg="#22C55E",
            fg="#052E16",
            activebackground="#16A34A",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            btn_row,
            text="↺ Làm mới",
            command=self._populate,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            btn_row,
            text="🗑 Xóa lịch sử",
            command=self._handle_clear,
            bg="#7F1D1D",
            fg="#FEE2E2",
            activebackground="#DC2626",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_row,
            text="Đóng",
            command=self.close,
            bg="#3F3F46",
            fg=fg,
            activebackground="#52525B",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        tk.Label(
            container,
            text="100% cục bộ trên máy tính (~/.pockethid/recent_transcripts.json) — không gửi lên mạng.",
            bg=bg,
            fg=muted,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X, pady=(6, 0))

        self._populate()
        win.update_idletasks()
        req_w = win.winfo_reqwidth()
        req_h = win.winfo_reqheight()
        pos_x = max(16, (win.winfo_screenwidth() - req_w) // 2)
        pos_y = max(16, (win.winfo_screenheight() - req_h) // 2)
        win.geometry(f"+{pos_x}+{pos_y}")

    def _populate(self) -> None:
        self._items = self._controller.get_recent_transcripts()
        self._listbox.delete(0, self._tk.END)
        if not self._items:
            self._listbox.insert(self._tk.END, "(Chưa có câu nào được lưu)")
            self._set_preview("")
            return
        for item in self._items:
            ts = int(item.get("timestamp") or 0)
            time_str = time.strftime("%H:%M:%S", time.localtime(ts)) if ts > 0 else "--:--:--"
            src = "ĐT" if item.get("source") == "phone" else "PC"
            flag = "⚠️ " if item.get("unfocused_fallback") else ""
            snippet = _truncate_preview(str(item.get("text") or ""), max_chars=74)
            self._listbox.insert(self._tk.END, f"[{time_str} · {src}] {flag}{snippet}")
        self._listbox.selection_set(0)
        self._set_preview(str(self._items[0].get("text") or ""))

    def _set_preview(self, text: str) -> None:
        self._preview.configure(state=self._tk.NORMAL)
        self._preview.delete("1.0", self._tk.END)
        self._preview.insert("1.0", text)
        self._preview.configure(state=self._tk.DISABLED)

    def _on_select(self, _event: Any = None) -> None:
        sel = self._listbox.curselection()
        if not sel or sel[0] >= len(self._items):
            return
        self._set_preview(str(self._items[sel[0]].get("text") or ""))

    def _handle_copy_selected(self) -> None:
        sel = self._listbox.curselection()
        if not sel or sel[0] >= len(self._items):
            return
        text = str(self._items[sel[0]].get("text") or "")
        if not text:
            return
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        self.window.update()
        self._on_toast("📋 Đã sao chép đoạn văn bản!")

    def _handle_clear(self) -> None:
        self._controller.clear_recent_transcripts()
        self._populate()
        self._on_toast("Đã xóa sạch lịch sử cục bộ")

    def bring_to_front(self) -> None:
        if self._closed:
            return
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()


class TrayApp:
    """System tray controller integrating ``pystray`` with ``FloatingMicPill``."""

    def __init__(
        self,
        *,
        controller: DesktopCompanionController,
        on_toggle_lan: Callable[[bool], bool],
        is_lan_running: Callable[[], bool],
        on_rotate_token: Callable[[str], None] | None = None,
        config_path: Path | None = None,
    ) -> None:
        """Create the tray application and floating mic pill.

        Args:
            controller: Core desktop dictation controller.
            on_toggle_lan: Callback toggling the LAN HTTP bridge (returns new active state).
            is_lan_running: Callback returning whether the LAN bridge is running.
            on_rotate_token: Optional callback rotating the live LAN server auth token.
            config_path: Optional path used to persist settings updates.
        """
        self.controller = controller
        self._on_toggle_lan = on_toggle_lan
        self._is_lan_running = is_lan_running
        self._on_rotate_token = on_rotate_token
        self._config_path = config_path

        self._icons: dict[AppState, Any] = {
            state: draw_tray_icon(state) for state in AppState
        }
        self._tray_icon: Any = None
        self._settings_dialog: PairingSettingsDialog | None = None
        self._stats_dialog: StatsDashboardDialog | None = None
        self._glossary_dialog: GlossaryContextDialog | None = None
        self._history_dialog: RecentTranscriptsDialog | None = None

        self.pill = FloatingMicPill(
            on_click_toggle=self._handle_toggle_recording,
            hotkey_label=controller.config.hotkey,
            visible=controller.config.show_floating_pill,
            on_click_agent=self._handle_toggle_agent,
            agent_hotkey_label=controller.config.agent_hotkey,
            on_click_confirm_agent=self._handle_confirm_agent,
            on_click_dismiss_agent=self._handle_dismiss_agent,
            on_click_cancel=self._handle_cancel_recording,
            on_click_switch_source=self._handle_quick_switch_source,
            on_click_settings=self.open_settings,
            on_click_stats=self.open_stats,
            on_click_glossary=self.open_glossary,
            on_click_copy_latest=self.copy_latest_transcript,
            on_click_history=self.open_history,
            on_click_hide=self.hide_pill_to_tray,
            on_click_quit=self.stop,
            get_status=controller.get_status,
        )
        self.controller.set_unfocused_dictation_callback(self._handle_unfocused_dictation)
        self.controller.add_listener(self._on_controller_event)

    def _notify(self, message: str, title: str = "PocketHID Desktop") -> None:
        if self._tray_icon is not None:
            try:
                self._tray_icon.notify(message, title)
            except Exception:
                logger.debug("Tray notification failed", exc_info=True)

    def _handle_toggle_recording(self) -> None:
        self.controller.toggle_recording()

    def _handle_toggle_agent(self) -> None:
        self.controller.toggle_agent_recording()

    def _handle_confirm_agent(self) -> None:
        st = self.controller.get_status()
        self.controller.confirm_pending_agent_action(
            plan_id=str(st.get("pending_confirm_id") or ""),
            source=str(st.get("pending_confirm_source") or ""),
        )

    def _handle_dismiss_agent(self) -> None:
        self.controller.dismiss_pending_agent_action()

    def _handle_cancel_recording(self) -> None:
        self.controller.cancel_recording()

    def _handle_quick_switch_source(self) -> None:
        self.controller.cycle_quick_mic_source(persist=True)

    def _handle_unfocused_dictation(self, text: str) -> None:
        # P0: Never silently overwrite the user's clipboard; keep text safe in History.
        _ = text
        self._notify(
            "Chưa chèn — Đã lưu vào Lịch sử (mở thanh nổi hoặc tab Lịch sử để Copy).",
            "PocketHID — Đã bảo vệ bản ghi âm",
        )

    def copy_latest_transcript(self) -> None:
        """Copy the most recent locally saved dictation back to the clipboard."""
        text = self.controller.get_latest_transcript_text()
        if not text:
            self.pill.post_toast("Chưa có câu nào trong lịch sử")
            return
        self.pill.copy_to_clipboard(text)
        self.pill.post_toast("📋 Đã chép câu vừa nói!")

    def open_history(self) -> None:
        """Open or focus the local Anti-Loss Recent Transcripts dialog on the Tk thread."""

        def _open_on_main_thread() -> None:
            if self._history_dialog is not None:
                self._history_dialog.bring_to_front()
                return

            def _clear_ref() -> None:
                self._history_dialog = None

            self._history_dialog = RecentTranscriptsDialog(
                parent=self.pill.root,
                controller=self.controller,
                on_toast=self.pill.post_toast,
                on_close=_clear_ref,
            )

        self.pill.post_action(_open_on_main_thread)

    def hide_pill_to_tray(self) -> None:
        """Hide the floating mic pill cleanly to the system tray and notify the user."""
        self.pill.set_visible(False)
        self.controller.config.show_floating_pill = False
        save_config(self.controller.config, config_path=self._config_path)
        self._notify(
            "Thanh Mic nổi đã ẩn xuống khay hệ thống. Mở lại PocketHID hoặc nhấp chuột phải biểu tượng khay để hiện lại.",
            "PocketHID Desktop",
        )

    def wake_to_foreground(self, *, open_settings: bool = False) -> None:
        """Bring the running companion back to the foreground (e.g. on relaunch)."""
        self.pill.set_visible(True)
        self.controller.config.show_floating_pill = True
        save_config(self.controller.config, config_path=self._config_path)
        self.pill.post_toast("PocketHID sẵn sàng")

        def _raise_pill() -> None:
            try:
                self.pill.root.deiconify()
                self.pill.root.lift()
                apply_win32_noactivate(self.pill.root.winfo_id())
            except Exception:
                logger.debug("Failed to lift pill on wake", exc_info=True)

        self.pill.post_action(_raise_pill)
        if open_settings:
            self.open_settings()

    def open_settings(self, initial_tab: str = "connect") -> None:
        """Open or focus the 4-tab Control Center Hub on the Tk thread."""

        def _open_on_main_thread() -> None:
            if self._settings_dialog is not None:
                self._settings_dialog.set_tab(initial_tab)
                self._settings_dialog.bring_to_front()
                return

            def _clear_ref() -> None:
                self._settings_dialog = None

            self._settings_dialog = PairingSettingsDialog(
                parent=self.pill.root,
                controller=self.controller,
                on_toggle_lan=self._on_toggle_lan,
                is_lan_running=self._is_lan_running,
                config_path=self._config_path,
                on_toast=self.pill.post_toast,
                on_close=_clear_ref,
                on_rotate_token=self._on_rotate_token,
                on_hide_pill=self.hide_pill_to_tray,
                on_quit_app=self.stop,
                on_open_stats=self.open_stats,
                on_open_glossary=self.open_glossary,
                on_open_history=self.open_history,
                initial_tab=initial_tab,
            )

        self.pill.post_action(_open_on_main_thread)

    def open_glossary(self) -> None:
        """Open or focus the Personal Glossary & Context tab inside the Hub."""
        self.open_settings(initial_tab="glossary")

    def open_stats(self) -> None:
        """Open or focus the RAM/Battery/ROI Statistics Dashboard on the Tk thread."""

        def _open_on_main_thread() -> None:
            if self._stats_dialog is not None:
                self._stats_dialog.bring_to_front()
                return

            def _clear_ref() -> None:
                self._stats_dialog = None

            self._stats_dialog = StatsDashboardDialog(
                parent=self.pill.root,
                controller=self.controller,
                on_toast=self.pill.post_toast,
                on_close=_clear_ref,
            )

        self.pill.post_action(_open_on_main_thread)

    def _on_controller_event(self, event: ControllerEvent) -> None:
        self.pill.post_event(event)
        if self._tray_icon is not None:
            try:
                self._tray_icon.icon = self._icons.get(
                    event.state, self._icons[AppState.IDLE]
                )
            except Exception:
                logger.debug("Could not update tray icon image", exc_info=True)

    def _build_menu(self) -> Any:
        import pystray

        def _make_lang_handler(lang_code: str) -> Callable[[Any, Any], None]:
            def _handler(_icon: Any, _item: Any) -> None:
                self.controller.set_language(lang_code, persist=True)

            return _handler

        def _make_mic_handler(source: str) -> Callable[[Any, Any], None]:
            def _handler(_icon: Any, _item: Any) -> None:
                self.controller.set_mic_source(source, persist=True)

            return _handler

        def _make_model_handler(model_name: str) -> Callable[[Any, Any], None]:
            def _handler(_icon: Any, _item: Any) -> None:
                self.controller.set_whisper_model(model_name, persist=True)

            return _handler

        def _toggle_pill(_icon: Any, _item: Any) -> None:
            new_vis = not self.pill.is_visible
            if not new_vis:
                self.hide_pill_to_tray()
            else:
                self.wake_to_foreground()

        def _toggle_startup(_icon: Any, _item: Any) -> None:
            desired = not is_startup_enabled()
            ok = set_startup_enabled(desired)
            if ok:
                self.pill.post_toast(
                    "Khởi động cùng Windows: BẬT"
                    if desired
                    else "Khởi động cùng Windows: TẮT"
                )
            else:
                self.pill.post_toast("Lỗi cập nhật tự khởi động")

        def _toggle_trailing_space(_icon: Any, _item: Any) -> None:
            self.controller.set_append_trailing_space(
                not self.controller.config.append_trailing_space, persist=True
            )

        def _toggle_lan(_icon: Any, _item: Any) -> None:
            desired = not self._is_lan_running()
            try:
                active = self._on_toggle_lan(desired)
            except Exception as exc:
                self.pill.post_toast(f"Lỗi LAN: {exc}")
                return
            label = "LAN Bridge: BẬT" if active else "LAN Bridge: TẮT"
            self.pill.post_toast(label)

        def _copy_lan_info(_icon: Any, _item: Any) -> None:
            token = self.controller.config.ensure_lan_token()
            save_config(self.controller.config, config_path=self._config_path)
            lan_ip = get_local_lan_ip()
            port = self.controller.config.lan_port
            info_text = f"http://{lan_ip}:{port} | Token: {token}"
            self.pill.copy_to_clipboard(info_text)
            self.pill.post_toast("Đã sao chép LAN Info!")
            self._notify(
                f"IP: {lan_ip}:{port}\nToken đã sao chép vào clipboard.",
                "PocketHID LAN Bridge",
            )

        def _open_log(_icon: Any, _item: Any) -> None:
            if open_desktop_log_file():
                self.pill.post_toast("Đã mở desktop.log")
            else:
                self.pill.post_toast("Không mở được desktop.log")

        def _quit(_icon: Any, _item: Any) -> None:
            self.stop()

        return pystray.Menu(
            pystray.MenuItem(
                f"Bật/Tắt Ghi âm ({self.controller.config.hotkey})",
                lambda _i, _it: self._handle_toggle_recording(),
                default=True,
            ),
            pystray.MenuItem(
                f"⚡ Ra lệnh Agent ({self.controller.config.agent_hotkey})",
                lambda _i, _it: self._handle_toggle_agent(),
            ),
            pystray.MenuItem(
                "Đổi nhanh Mic (ĐT ↔ PC)",
                lambda _i, _it: self._handle_quick_switch_source(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "📋 Chép câu vừa nói",
                lambda _i, _it: self.copy_latest_transcript(),
            ),
            pystray.MenuItem(
                "🕘 Lịch sử 30 câu",
                lambda _i, _it: self.open_history(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "⚙ Trung tâm Cài đặt & QR",
                lambda _i, _it: self.open_settings("connect"),
            ),
            pystray.MenuItem(
                "Cài đặt nhanh",
                pystray.Menu(
                    pystray.MenuItem(
                        "Nguồn Mic",
                        pystray.Menu(
                            pystray.MenuItem(
                                "Tự động (Ưu tiên ĐT)",
                                _make_mic_handler("auto"),
                                radio=True,
                                checked=lambda _item: self.controller.config.mic_source == "auto",
                            ),
                            pystray.MenuItem(
                                "Chỉ Mic ĐT",
                                _make_mic_handler("phone"),
                                radio=True,
                                checked=lambda _item: self.controller.config.mic_source == "phone",
                            ),
                            pystray.MenuItem(
                                "Chỉ Mic PC",
                                _make_mic_handler("pc"),
                                radio=True,
                                checked=lambda _item: self.controller.config.mic_source == "pc",
                            ),
                        ),
                    ),
                    pystray.MenuItem(
                        "Ngôn ngữ",
                        pystray.Menu(
                            pystray.MenuItem(
                                "Tiếng Việt (vi)",
                                _make_lang_handler("vi"),
                                radio=True,
                                checked=lambda _item: self.controller.config.language == "vi",
                            ),
                            pystray.MenuItem(
                                "English (en)",
                                _make_lang_handler("en"),
                                radio=True,
                                checked=lambda _item: self.controller.config.language == "en",
                            ),
                            pystray.MenuItem(
                                "Tự động (auto)",
                                _make_lang_handler("auto"),
                                radio=True,
                                checked=lambda _item: self.controller.config.language == "auto",
                            ),
                        ),
                    ),
                    pystray.MenuItem(
                        "Tự thêm dấu cách cuối câu",
                        _toggle_trailing_space,
                        checked=lambda _item: self.controller.config.append_trailing_space,
                    ),
                    pystray.MenuItem(
                        "Model STT PC",
                        pystray.Menu(
                            *(
                                pystray.MenuItem(
                                    _format_whisper_model_display(model_name),
                                    _make_model_handler(model_name),
                                    radio=True,
                                    checked=lambda _item, m=model_name: (
                                        self.controller.config.whisper_model == m
                                    ),
                                )
                                for model_name in RECOMMENDED_WHISPER_MODELS
                            )
                        ),
                    ),
                    pystray.MenuItem(
                        "LAN Bridge (Wi-Fi)",
                        _toggle_lan,
                        checked=lambda _item: self._is_lan_running(),
                    ),
                    pystray.MenuItem(
                        "Khởi động cùng Windows",
                        _toggle_startup,
                        checked=lambda _item: is_startup_enabled(),
                    ),
                ),
            ),
            pystray.MenuItem(
                "Công cụ",
                pystray.Menu(
                    pystray.MenuItem(
                        "📖 Từ điển & Ngữ cảnh",
                        lambda _i, _it: self.open_glossary(),
                    ),
                    pystray.MenuItem(
                        "📊 Thống kê chi tiết",
                        lambda _i, _it: self.open_stats(),
                    ),
                    pystray.MenuItem("Sao chép LAN Info", _copy_lan_info),
                    pystray.MenuItem("📄 Mở file Log", _open_log),
                ),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Hiện thanh Mic nổi",
                _toggle_pill,
                checked=lambda _item: self.pill.is_visible,
            ),
            pystray.MenuItem("Thoát", _quit),
        )

    def run(self) -> None:
        """Start the detached system tray icon and enter the Tkinter main loop."""
        import pystray

        self._tray_icon = pystray.Icon(
            name="pockethid-desktop",
            icon=self._icons[AppState.IDLE],
            title=f"PocketHID Desktop v{__version__}",
            menu=self._build_menu(),
        )
        self._tray_icon.run_detached()
        try:
            self.pill.run_mainloop()
        finally:
            self.stop()

    def stop(self) -> None:
        """Shut down the tray icon, settings dialog, and floating pill cleanly."""
        self.controller.remove_listener(self._on_controller_event)
        if self._tray_icon is not None:
            icon = self._tray_icon
            self._tray_icon = None
            try:
                icon.stop()
            except Exception:
                pass
        if self._settings_dialog is not None:
            try:
                self.pill.post_action(self._settings_dialog.close)
            except Exception:
                pass
        if self._stats_dialog is not None:
            try:
                self.pill.post_action(self._stats_dialog.close)
            except Exception:
                pass
        if self._glossary_dialog is not None:
            try:
                self.pill.post_action(self._glossary_dialog.close)
            except Exception:
                pass
        if self._history_dialog is not None:
            try:
                self.pill.post_action(self._history_dialog.close)
            except Exception:
                pass
        self.pill.request_quit()
