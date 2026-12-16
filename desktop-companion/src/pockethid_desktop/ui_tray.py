"""Non-activating floating microphone pill, pairing settings dialog, and system tray UI.

Key UX guarantees:
- ``FloatingMicPill`` applies Windows ``WS_EX_NOACTIVATE`` + ``WS_EX_TOOLWINDOW``
  so showing or clicking the pill NEVER steals keyboard focus from the user's
  active editor, browser, or chat window.
- Clicking the compact ``⚙`` button on the right side of the pill opens a clean
  "Kết nối điện thoại & Cài đặt" dialog with 1-click IP/Token copy, live phone
  mic connection status, mic source switcher, and 1-hand quick guide.
- ``TrayApp`` renders its status icon programmatically with ``Pillow`` (zero
  external image files required) and runs ``pystray`` detached alongside Tkinter's
  main loop.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
from pathlib import Path
import queue
import sys
from typing import Any, Callable

from pockethid_desktop import __version__
from pockethid_desktop.app import AppState, ControllerEvent, DesktopCompanionController
from pockethid_desktop.config import get_local_lan_ip, save_config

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


class FloatingMicPill:
    """Always-on-top compact status pill that never steals Windows focus."""

    def __init__(
        self,
        *,
        on_click_toggle: Callable[[], None],
        hotkey_label: str,
        visible: bool = True,
        on_click_settings: Callable[[], None] | None = None,
        get_status: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Create the Tkinter floating pill window on the main thread."""
        import tkinter as tk

        self._tk = tk
        self._on_click_toggle = on_click_toggle
        self._on_click_settings = on_click_settings
        self._get_status = get_status
        self._hotkey_label = hotkey_label
        self._visible = visible
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._toast_reset_after_id: str | None = None
        self._drag_origin: tuple[int, int] | None = None
        self._did_drag = False
        self._destroyed = False
        self._poll_tick = 0

        self._last_state: AppState = AppState.IDLE
        self._active_source: str = "pc"
        self._phone_connected: bool = False
        self._phone_device: str = ""

        self.root = tk.Tk()
        self.root.title("PocketHID Voice")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.95)
        except tk.TclError:
            pass

        bg_hex = "#18181B"
        border_hex = "#3F3F46"
        fg_hex = "#F4F4F5"

        self.root.configure(bg=border_hex)
        self._frame = tk.Frame(self.root, bg=bg_hex, padx=10, pady=6)
        self._frame.pack(padx=1, pady=1)

        # Left interactive toggle area (never activates or steals focus)
        self._toggle_frame = tk.Frame(self._frame, bg=bg_hex, cursor="hand2")
        self._toggle_frame.pack(side=tk.LEFT)

        self._dot_canvas = tk.Canvas(
            self._toggle_frame, width=12, height=12, bg=bg_hex, highlightthickness=0
        )
        self._dot_id = self._dot_canvas.create_oval(
            2, 2, 10, 10, fill=_STATE_COLORS[AppState.IDLE], outline=""
        )
        self._dot_canvas.pack(side=tk.LEFT, padx=(0, 6))

        self._source_var = tk.StringVar(value="💻")
        self._source_label = tk.Label(
            self._toggle_frame,
            textvariable=self._source_var,
            bg=bg_hex,
            fg="#A1A1AA",
            font=("Segoe UI Emoji", 9),
        )
        self._source_label.pack(side=tk.LEFT, padx=(0, 5))

        self._label_var = tk.StringVar(value=self._ready_text())
        self._label = tk.Label(
            self._toggle_frame,
            textvariable=self._label_var,
            bg=bg_hex,
            fg=fg_hex,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self._label.pack(side=tk.LEFT)

        self._level_canvas = tk.Canvas(
            self._toggle_frame, width=32, height=8, bg="#27272A", highlightthickness=0
        )
        self._level_bar_id = self._level_canvas.create_rectangle(
            0, 0, 0, 8, fill="#EF4444", outline=""
        )
        self._level_canvas.pack(side=tk.LEFT, padx=(8, 0))

        for widget in (
            self._toggle_frame,
            self._dot_canvas,
            self._source_label,
            self._label,
            self._level_canvas,
        ):
            widget.bind("<ButtonPress-1>", self._on_mouse_down)
            widget.bind("<B1-Motion>", self._on_mouse_drag)
            widget.bind("<ButtonRelease-1>", self._on_mouse_up)

        # Right subtle divider + compact ⚙ Settings/Pairing button (Label avoids focus steal)
        self._sep = tk.Frame(self._frame, bg="#3F3F46", width=1, height=18)
        self._sep.pack(side=tk.LEFT, padx=(8, 6), fill=tk.Y)

        self._settings_btn = tk.Label(
            self._frame,
            text="⚙",
            bg=bg_hex,
            fg="#D4D4D8",
            font=("Segoe UI Symbol", 11),
            padx=4,
            pady=0,
            cursor="hand2",
        )
        self._settings_btn.pack(side=tk.LEFT)
        self._settings_btn.bind(
            "<Enter>", lambda _e: self._settings_btn.configure(bg="#27272A", fg="#FFFFFF")
        )
        self._settings_btn.bind(
            "<Leave>", lambda _e: self._settings_btn.configure(bg=bg_hex, fg="#D4D4D8")
        )
        self._settings_btn.bind("<ButtonRelease-1>", self._on_settings_click)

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

    def _ready_text(self) -> str:
        if self._active_source == "phone":
            if self._phone_connected and self._phone_device:
                short_dev = _truncate_preview(self._phone_device, max_chars=16)
                return f"Sẵn sàng ({short_dev})"
            if self._phone_connected:
                return "Sẵn sàng (Mic ĐT)"
            return "Chờ Mic ĐT (⚙)"
        return f"Sẵn sàng ({self._hotkey_label})"

    def _update_source_badge(
        self,
        *,
        active_source: str,
        phone_connected: bool,
        phone_device: str,
    ) -> None:
        changed = (
            active_source != self._active_source
            or phone_connected != self._phone_connected
            or phone_device != self._phone_device
        )
        self._active_source = active_source
        self._phone_connected = phone_connected
        self._phone_device = phone_device
        if active_source == "phone":
            self._source_var.set("📱")
            self._source_label.configure(
                fg="#4ADE80" if phone_connected else "#F97316"
            )
        else:
            self._source_var.set("💻")
            self._source_label.configure(fg="#A1A1AA")

        if changed and self._last_state == AppState.IDLE and self._toast_reset_after_id is None:
            self._label_var.set(self._ready_text())

    def _position_bottom_right(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        pill_w = max(250, self.root.winfo_reqwidth())
        pill_h = max(36, self.root.winfo_reqheight())
        x = max(16, screen_w - pill_w - 24)
        y = max(16, screen_h - pill_h - 72)
        self.root.geometry(f"+{x}+{y}")

    def _on_mouse_down(self, event: Any) -> None:
        self._drag_origin = (event.x_root, event.y_root)
        self._did_drag = False

    def _on_mouse_drag(self, event: Any) -> None:
        if self._drag_origin is None:
            return
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        if abs(dx) > 5 or abs(dy) > 5:
            self._did_drag = True
            new_x = self.root.winfo_x() + dx
            new_y = self.root.winfo_y() + dy
            self.root.geometry(f"+{new_x}+{new_y}")
            self._drag_origin = (event.x_root, event.y_root)

    def _on_mouse_up(self, _event: Any) -> None:
        was_drag = self._did_drag
        self._drag_origin = None
        self._did_drag = False
        if not was_drag:
            self._on_click_toggle()

    def _on_settings_click(self, _event: Any) -> str:
        if self._on_click_settings is not None:
            self._on_click_settings()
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
            self._dot_canvas.itemconfig(
                self._dot_id, fill=_STATE_COLORS[AppState.IDLE]
            )
            self._label_var.set(self._ready_text())
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)

        self._toast_reset_after_id = self.root.after(delay_ms, _reset)

    def _apply_controller_event(self, event: ControllerEvent) -> None:
        prev_state = self._last_state
        self._last_state = event.state
        self._update_source_badge(
            active_source=event.active_source,
            phone_connected=event.phone_connected,
            phone_device=event.phone_device,
        )

        color = _STATE_COLORS.get(event.state, "#22C55E")
        self._dot_canvas.itemconfig(self._dot_id, fill=color)

        if event.state == AppState.RECORDING:
            self._cancel_toast_timer()
            if event.message:
                # Show latest tail of live partial Vietnamese dictation
                self._label_var.set(
                    _truncate_preview(event.message, max_chars=40, keep_tail=True)
                )
            else:
                self._label_var.set("Đang nghe...")
            if event.active_source == "phone":
                # Subtle live indicator bar when Android mic is streaming
                self._level_canvas.coords(self._level_bar_id, 0, 0, 22, 8)
        elif event.state == AppState.TRANSCRIBING:
            self._cancel_toast_timer()
            msg = event.message or "Đang xử lý..."
            self._label_var.set(_truncate_preview(msg, max_chars=40))
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
        elif event.state == AppState.ERROR:
            self._cancel_toast_timer()
            short_err = _truncate_preview(
                event.error or event.message or "Lỗi", max_chars=42
            )
            self._label_var.set(f"Lỗi: {short_err}")
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            self._schedule_ready_reset(5000)
        else:
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            if event.message:
                self._cancel_toast_timer()
                self._label_var.set(_truncate_preview(event.message, max_chars=40))
                self._schedule_ready_reset(3500)
            else:
                # Avoid abruptly wiping a fresh injected-text toast on redundant idle ping
                if prev_state == AppState.IDLE and self._toast_reset_after_id is not None:
                    return
                self._cancel_toast_timer()
                self._label_var.set(self._ready_text())

    def _refresh_status_if_idle(self) -> None:
        if self._get_status is None:
            return
        try:
            st = self._get_status()
            self._update_source_badge(
                active_source=str(st.get("active_source", "pc")),
                phone_connected=bool(st.get("phone_connected", False)),
                phone_device=str(st.get("phone_device", "")),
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
                    width = min(32, int(float(payload) * 160))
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
    """Lightweight dark-themed Settings & Phone Pairing window (``Toplevel``)."""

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
    ) -> None:
        import tkinter as tk

        self._tk = tk
        self._controller = controller
        self._on_toggle_lan = on_toggle_lan
        self._is_lan_running = is_lan_running
        self._config_path = config_path
        self._on_toast = on_toast
        self._on_close = on_close
        self._closed = False
        self._refresh_after_id: str | None = None

        token = controller.config.ensure_lan_token()
        save_config(controller.config, config_path=config_path)
        lan_ip = get_local_lan_ip()

        bg = "#18181B"
        card = "#27272A"
        fg = "#F4F4F5"
        muted = "#A1A1AA"
        accent = "#3B82F6"

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"Kết nối điện thoại & Cài đặt — PocketHID v{__version__}")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(win, bg=bg, padx=16, pady=14)
        container.pack(fill=tk.BOTH, expand=True)

        # Header
        tk.Label(
            container,
            text="PocketHID Desktop — Nhập liệu 1-Tay",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            container,
            text=f"Phiên bản {__version__} • Phím tắt toàn cục: {controller.config.hotkey}",
            bg=bg,
            fg=muted,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        # 1. Phone connection status card
        status_card = tk.Frame(container, bg=card, padx=12, pady=10)
        status_card.pack(fill=tk.X, pady=(0, 10))
        tk.Label(
            status_card,
            text="Trạng thái Mic Điện thoại",
            bg=card,
            fg=muted,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        self._phone_status_var = tk.StringVar()
        self._phone_status_label = tk.Label(
            status_card,
            textvariable=self._phone_status_var,
            bg=card,
            fg=fg,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self._phone_status_label.pack(fill=tk.X, pady=(3, 0))

        # 2. LAN Pairing card
        lan_card = tk.Frame(container, bg=card, padx=12, pady=10)
        lan_card.pack(fill=tk.X, pady=(0, 10))

        lan_header = tk.Frame(lan_card, bg=card)
        lan_header.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            lan_header,
            text="Ghép đôi Wi-Fi LAN",
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.LEFT)

        self._lan_var = tk.BooleanVar(value=is_lan_running())
        tk.Checkbutton(
            lan_header,
            text="Bật LAN Bridge",
            variable=self._lan_var,
            command=self._handle_toggle_lan,
            bg=card,
            fg=fg,
            activebackground=card,
            activeforeground=fg,
            selectcolor=bg,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        # Row: IP LAN + Port
        ip_row = tk.Frame(lan_card, bg=card)
        ip_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            ip_row,
            text="IP LAN PC:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 9),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        self._ip_var = tk.StringVar(value=lan_ip)
        ip_entry = tk.Entry(
            ip_row,
            textvariable=self._ip_var,
            state="readonly",
            readonlybackground=bg,
            fg=fg,
            relief=tk.FLAT,
            font=("Consolas", 10, "bold"),
            width=18,
        )
        ip_entry.pack(side=tk.LEFT, padx=(0, 6), ipady=3)
        tk.Label(
            ip_row,
            text=f"Cổng: {controller.config.lan_port}",
            bg=card,
            fg="#93C5FD",
            font=("Consolas", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 8))
        self._copy_ip_btn = tk.Button(
            ip_row,
            text="Sao chép IP",
            command=self._copy_ip,
            bg=accent,
            fg="#FFFFFF",
            activebackground="#2563EB",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._copy_ip_btn.pack(side=tk.RIGHT)

        # Row: Token
        tok_row = tk.Frame(lan_card, bg=card)
        tok_row.pack(fill=tk.X)
        tk.Label(
            tok_row,
            text="Token ghép đôi:",
            bg=card,
            fg=muted,
            font=("Segoe UI", 9),
            width=12,
            anchor="w",
        ).pack(side=tk.LEFT)
        self._token_var = tk.StringVar(value=token)
        tok_entry = tk.Entry(
            tok_row,
            textvariable=self._token_var,
            state="readonly",
            readonlybackground=bg,
            fg="#FDE047",
            relief=tk.FLAT,
            font=("Consolas", 9),
            width=34,
        )
        tok_entry.pack(side=tk.LEFT, padx=(0, 8), ipady=3)
        self._copy_tok_btn = tk.Button(
            tok_row,
            text="Sao chép Token",
            command=self._copy_token,
            bg="#22C55E",
            fg="#052E16",
            activebackground="#16A34A",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._copy_tok_btn.pack(side=tk.RIGHT)

        # 3. Mic Source & Language selectors side-by-side
        opts_row = tk.Frame(container, bg=bg)
        opts_row.pack(fill=tk.X, pady=(0, 10))

        mic_card = tk.Frame(opts_row, bg=card, padx=12, pady=8)
        mic_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        tk.Label(
            mic_card,
            text="Nguồn Mic (1-Tay)",
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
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
                font=("Segoe UI", 9),
                anchor="w",
                cursor="hand2",
            ).pack(fill=tk.X)

        lang_card = tk.Frame(opts_row, bg=card, padx=12, pady=8)
        lang_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
        tk.Label(
            lang_card,
            text="Ngôn ngữ nhận diện",
            bg=card,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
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
                font=("Segoe UI", 9),
                anchor="w",
                cursor="hand2",
            ).pack(fill=tk.X)

        # 4. 3-line Vietnamese 1-hand guide
        guide_card = tk.Frame(container, bg="#1E293B", padx=12, pady=9)
        guide_card.pack(fill=tk.X)
        tk.Label(
            guide_card,
            text="Hướng dẫn nhanh (1 tay cầm chuột PC + ĐT kế bên miệng):",
            bg="#1E293B",
            fg="#93C5FD",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        guide_lines = (
            "1. Đặt ĐT kế miệng, mở PocketHID Android → tab 1-Tay và kết nối LAN (IP & Token ở trên).\n"
            "2. Di chuột PC bấm vào ô nhập liệu bất kỳ (Zalo, trình duyệt, Word, VS Code...).\n"
            "3. Bấm vào thanh Mic nổi trên màn hình (hoặc Ctrl+Alt+Space) rồi nói — chữ Tiếng Việt có dấu sẽ tự gõ đúng vị trí con trỏ!"
        )
        tk.Label(
            guide_card,
            text=guide_lines,
            bg="#1E293B",
            fg="#E2E8F0",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            wraplength=500,
            anchor="w",
        ).pack(fill=tk.X)

        self._refresh_live_state()

    def _copy_to_clipboard(self, text: str) -> None:
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        self.window.update()

    def _copy_ip(self) -> None:
        self._copy_to_clipboard(self._ip_var.get())
        self._copy_ip_btn.configure(text="Đã chép IP!")
        self._on_toast(f"Đã sao chép IP: {self._ip_var.get()}")
        self.window.after(
            1800,
            lambda: (
                self._copy_ip_btn.configure(text="Sao chép IP")
                if not self._closed
                else None
            ),
        )

    def _copy_token(self) -> None:
        self._copy_to_clipboard(self._token_var.get())
        self._copy_tok_btn.configure(text="Đã chép Token!")
        self._on_toast("Đã sao chép Token ghép đôi!")
        self.window.after(
            1800,
            lambda: (
                self._copy_tok_btn.configure(text="Sao chép Token")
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
        self._on_toast("LAN Bridge: BẬT" if active else "LAN Bridge: TẮT")

    def _handle_mic_change(self) -> None:
        self._controller.set_mic_source(self._mic_var.get(), persist=True)

    def _handle_lang_change(self) -> None:
        self._controller.set_language(self._lang_var.get(), persist=True)

    def _refresh_live_state(self) -> None:
        if self._closed:
            return
        try:
            st = self._controller.get_status()
            if st.get("phone_connected"):
                dev = st.get("phone_device") or "Android Phone"
                self._phone_status_var.set(f"🟢 Đã kết nối: {dev}")
                self._phone_status_label.configure(fg="#4ADE80")
            else:
                self._phone_status_var.set(
                    "⚪ Chưa kết nối — Mở tab 1-Tay trên PocketHID Android"
                )
                self._phone_status_label.configure(fg="#A1A1AA")

            self._lan_var.set(self._is_lan_running())
            self._mic_var.set(self._controller.config.mic_source)
            self._lang_var.set(self._controller.config.language)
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


class TrayApp:
    """System tray controller integrating ``pystray`` with ``FloatingMicPill``."""

    def __init__(
        self,
        *,
        controller: DesktopCompanionController,
        on_toggle_lan: Callable[[bool], bool],
        is_lan_running: Callable[[], bool],
        config_path: Path | None = None,
    ) -> None:
        """Create the tray application and floating mic pill.

        Args:
            controller: Core desktop dictation controller.
            on_toggle_lan: Callback toggling the LAN HTTP bridge (returns new active state).
            is_lan_running: Callback returning whether the LAN bridge is running.
            config_path: Optional path used to persist settings updates.
        """
        self.controller = controller
        self._on_toggle_lan = on_toggle_lan
        self._is_lan_running = is_lan_running
        self._config_path = config_path

        self._icons: dict[AppState, Any] = {
            state: draw_tray_icon(state) for state in AppState
        }
        self._tray_icon: Any = None
        self._settings_dialog: PairingSettingsDialog | None = None

        self.pill = FloatingMicPill(
            on_click_toggle=self._handle_toggle_recording,
            hotkey_label=controller.config.hotkey,
            visible=controller.config.show_floating_pill,
            on_click_settings=self.open_settings,
            get_status=controller.get_status,
        )
        self.controller.add_listener(self._on_controller_event)

    def _handle_toggle_recording(self) -> None:
        self.controller.toggle_recording()

    def open_settings(self) -> None:
        """Open or focus the 'Kết nối điện thoại & Cài đặt' dialog on the Tk thread."""

        def _open_on_main_thread() -> None:
            if self._settings_dialog is not None:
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

        def _toggle_pill(_icon: Any, _item: Any) -> None:
            new_vis = not self.pill.is_visible
            self.pill.set_visible(new_vis)
            self.controller.config.show_floating_pill = new_vis
            save_config(self.controller.config, config_path=self._config_path)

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
            if self._tray_icon is not None:
                try:
                    self._tray_icon.notify(
                        f"IP: {lan_ip}:{port}\nToken đã sao chép vào clipboard.",
                        "PocketHID LAN Bridge",
                    )
                except Exception:
                    pass

        def _quit(_icon: Any, _item: Any) -> None:
            self.stop()

        return pystray.Menu(
            pystray.MenuItem(
                f"Bật/Tắt Ghi Âm ({self.controller.config.hotkey})",
                lambda _i, _it: self._handle_toggle_recording(),
                default=True,
            ),
            pystray.MenuItem(
                "Mở cài đặt & ghép đôi ĐT",
                lambda _i, _it: self.open_settings(),
            ),
            pystray.MenuItem(
                "Hiện thanh Mic nổi",
                _toggle_pill,
                checked=lambda _item: self.pill.is_visible,
            ),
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
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "LAN Bridge (Wi-Fi)",
                _toggle_lan,
                checked=lambda _item: self._is_lan_running(),
            ),
            pystray.MenuItem("Sao chép LAN Info (IP:Port + Token)", _copy_lan_info),
            pystray.Menu.SEPARATOR,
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
        self.pill.request_quit()
