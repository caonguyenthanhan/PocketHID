"""Non-activating floating microphone pill and system tray UI for Windows.

Key UX guarantees:
- ``FloatingMicPill`` applies Windows ``WS_EX_NOACTIVATE`` + ``WS_EX_TOOLWINDOW``
  so showing or clicking the pill NEVER steals keyboard focus from the user's
  active editor, browser, or chat window.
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


class FloatingMicPill:
    """Always-on-top compact status pill that never steals Windows focus."""

    def __init__(
        self,
        *,
        on_click_toggle: Callable[[], None],
        hotkey_label: str,
        visible: bool = True,
    ) -> None:
        """Create the Tkinter floating pill window on the main thread."""
        import tkinter as tk

        self._tk = tk
        self._on_click_toggle = on_click_toggle
        self._hotkey_label = hotkey_label
        self._visible = visible
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._toast_reset_after_id: str | None = None
        self._drag_origin: tuple[int, int] | None = None
        self._did_drag = False
        self._destroyed = False

        self.root = tk.Tk()
        self.root.title("PocketHID Voice")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass

        bg_hex = "#18181B"
        border_hex = "#3F3F46"
        fg_hex = "#F4F4F5"

        self.root.configure(bg=border_hex)
        self._frame = tk.Frame(self.root, bg=bg_hex, padx=12, pady=7)
        self._frame.pack(padx=1, pady=1)

        self._dot_canvas = tk.Canvas(
            self._frame, width=12, height=12, bg=bg_hex, highlightthickness=0
        )
        self._dot_id = self._dot_canvas.create_oval(
            2, 2, 10, 10, fill=_STATE_COLORS[AppState.IDLE], outline=""
        )
        self._dot_canvas.pack(side=tk.LEFT, padx=(0, 8))

        self._label_var = tk.StringVar(value=f"Ready ({self._hotkey_label})")
        self._label = tk.Label(
            self._frame,
            textvariable=self._label_var,
            bg=bg_hex,
            fg=fg_hex,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self._label.pack(side=tk.LEFT)

        self._level_canvas = tk.Canvas(
            self._frame, width=36, height=8, bg="#27272A", highlightthickness=0
        )
        self._level_bar_id = self._level_canvas.create_rectangle(
            0, 0, 0, 8, fill="#EF4444", outline=""
        )
        self._level_canvas.pack(side=tk.LEFT, padx=(10, 0))

        for widget in (
            self.root,
            self._frame,
            self._dot_canvas,
            self._label,
            self._level_canvas,
        ):
            widget.bind("<ButtonPress-1>", self._on_mouse_down)
            widget.bind("<B1-Motion>", self._on_mouse_drag)
            widget.bind("<ButtonRelease-1>", self._on_mouse_up)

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

    def _position_bottom_right(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        pill_w = max(220, self.root.winfo_reqwidth())
        pill_h = max(34, self.root.winfo_reqheight())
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
            self._dot_canvas.itemconfig(self._dot_id, fill=_STATE_COLORS[AppState.IDLE])
            self._label_var.set(f"Ready ({self._hotkey_label})")
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)

        self._toast_reset_after_id = self.root.after(delay_ms, _reset)

    def _apply_controller_event(self, event: ControllerEvent) -> None:
        color = _STATE_COLORS.get(event.state, "#22C55E")
        self._dot_canvas.itemconfig(self._dot_id, fill=color)
        self._cancel_toast_timer()

        if event.state == AppState.RECORDING:
            self._label_var.set("Đang nghe...")
        elif event.state == AppState.TRANSCRIBING:
            self._label_var.set("Đang xử lý...")
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
        elif event.state == AppState.ERROR:
            short_err = (event.error or event.message or "Lỗi")[:34]
            self._label_var.set(f"Lỗi: {short_err}")
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            self._schedule_ready_reset(5000)
        else:
            self._level_canvas.coords(self._level_bar_id, 0, 0, 0, 8)
            if event.message:
                preview = event.message.replace("\n", " ")[:36]
                if len(event.message) > 36:
                    preview += "…"
                self._label_var.set(preview)
                self._schedule_ready_reset(3500)
            else:
                self._label_var.set(f"Ready ({self._hotkey_label})")

    def _poll_queue(self) -> None:
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "event":
                    self._apply_controller_event(payload)
                elif kind == "level":
                    width = min(36, int(float(payload) * 180))
                    self._level_canvas.coords(self._level_bar_id, 0, 0, width, 8)
                elif kind == "toast":
                    self._label_var.set(str(payload)[:38])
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

        self.pill = FloatingMicPill(
            on_click_toggle=self._handle_toggle_recording,
            hotkey_label=controller.config.hotkey,
            visible=controller.config.show_floating_pill,
        )
        self.controller.add_listener(self._on_controller_event)

    def _handle_toggle_recording(self) -> None:
        self.controller.toggle_recording()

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
                self.pill.post_toast(f"Ngôn ngữ: {lang_code.upper()}")

            return _handler

        def _toggle_pill(_icon: Any, _item: Any) -> None:
            new_vis = not self.pill.is_visible
            self.pill.set_visible(new_vis)
            self.controller.config.show_floating_pill = new_vis
            save_config(self.controller.config, config_path=self._config_path)

        def _toggle_lan(_icon: Any, _item: Any) -> None:
            desired = not self._is_lan_running()
            active = self._on_toggle_lan(desired)
            label = "LAN Bridge: ON" if active else "LAN Bridge: OFF"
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
                        f"IP: {lan_ip}:{port}\nToken copied to clipboard.",
                        "PocketHID LAN Bridge",
                    )
                except Exception:
                    pass

        def _quit(_icon: Any, _item: Any) -> None:
            self.stop()

        return pystray.Menu(
            pystray.MenuItem(
                f"Toggle Recording ({self.controller.config.hotkey})",
                lambda _i, _it: self._handle_toggle_recording(),
                default=True,
            ),
            pystray.MenuItem(
                "Show Floating Pill",
                _toggle_pill,
                checked=lambda _item: self.pill.is_visible,
            ),
            pystray.MenuItem(
                "Language",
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
                        "Auto Detect (auto)",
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
            pystray.MenuItem("Copy LAN Info (IP:Port + Token)", _copy_lan_info),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", _quit),
        )

    def run(self) -> None:
        """Start the detached system tray icon and enter the Tkinter main loop."""
        import pystray

        self._tray_icon = pystray.Icon(
            name="pockethid-desktop",
            icon=self._icons[AppState.IDLE],
            title="PocketHID Desktop Companion",
            menu=self._build_menu(),
        )
        self._tray_icon.run_detached()
        try:
            self.pill.run_mainloop()
        finally:
            self.stop()

    def stop(self) -> None:
        """Shut down the tray icon and floating pill cleanly."""
        self.controller.remove_listener(self._on_controller_event)
        if self._tray_icon is not None:
            icon = self._tray_icon
            self._tray_icon = None
            try:
                icon.stop()
            except Exception:
                pass
        self.pill.request_quit()
