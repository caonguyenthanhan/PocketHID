"""Tests for user opt-in Live-Type on unverifiable apps (Chrome/VS Code/Zalo/IDE)."""

from __future__ import annotations

import hashlib
import unicodedata

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.voice_commands import VoiceCommand


class _BufferEditor:
    def __init__(
        self,
        initial: str = "",
        *,
        hwnd: int = 100,
        focus: int = 101,
        exposes_win32_edit: bool = False,
    ) -> None:
        self.hwnd = hwnd
        self.focus = focus
        self.caret_hwnd = focus if exposes_win32_edit else 0
        self.caret_top = 200 if exposes_win32_edit else 0
        self.exposes_win32_edit = exposes_win32_edit
        self.text = initial
        self.cursor = len(initial)
        self.sel_end = len(initial)
        self.backspaces_sent = 0

    def _u16(self, idx: int) -> int:
        return len(self.text[:idx].encode("utf-16-le")) // 2

    def focus_token(self) -> tuple[int, int, int, int]:
        return (self.hwnd, self.focus, self.caret_hwnd, self.caret_top)

    def region_token(self) -> tuple[int, int, int, int, int, int, int, int]:
        if not self.exposes_win32_edit:
            return (self.hwnd, self.focus, 0, 0, 0, 0, -1, -1)
        s = self._u16(self.cursor)
        e = self._u16(self.sel_end)
        left = 10 + e * 8
        return (self.hwnd, self.focus, self.caret_hwnd, self.caret_top, left, left + 2, s, e)

    def tail_digest(self, hwnd: int, focus: int, sel_end_u16: int, u16_count: int) -> str | None:
        if not self.exposes_win32_edit or hwnd != self.hwnd or focus != self.focus:
            return None
        u16_bytes = self.text.encode("utf-16-le")
        end_b = sel_end_u16 * 2
        start_b = end_b - u16_count * 2
        if start_b < 0 or end_b > len(u16_bytes):
            return None
        tail = unicodedata.normalize("NFC", u16_bytes[start_b:end_b].decode("utf-16-le"))
        return hashlib.sha256(tail.encode("utf-8")).hexdigest()

    def replace_range(self, start: int, end: int, s: str) -> None:
        self.text = self.text[:start] + s + self.text[end:]
        self.cursor = start + len(s)
        self.sel_end = self.cursor

    def inject_text(self, s: str) -> None:
        lo, hi = min(self.cursor, self.sel_end), max(self.cursor, self.sel_end)
        self.text = self.text[:lo] + s + self.text[hi:]
        self.cursor = lo + len(s)
        self.sel_end = self.cursor

    def replace_text(self, backspaces: int, s: str) -> None:
        if backspaces > 0:
            self.backspaces_sent += backspaces
            lo = max(0, self.cursor - backspaces)
            hi = max(self.cursor, self.sel_end)
            self.text = self.text[:lo] + self.text[hi:]
            self.cursor = lo
            self.sel_end = lo
        self.inject_text(s)

    def execute_command(self, cmd: VoiceCommand) -> None:
        pass

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        pass


def _make_ctrl(
    monkeypatch: pytest.MonkeyPatch,
    ed: _BufferEditor,
    *,
    live_type: bool,
    allow_unverified: bool,
) -> DesktopCompanionController:
    cfg = DesktopConfig(
        lan_token="p" * 32,
        live_type_enabled=live_type,
        live_type_allow_unverified_apps=allow_unverified,
        audio_duck_mode="keep",
        append_trailing_space=False,
    )
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: ed.hwnd)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", ed.focus_token)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_region_token", ed.region_token)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_edit_tail_digest", ed.tail_digest)
    return DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=ed,
    )


def test_default_allow_unverified_is_false() -> None:
    cfg = DesktopConfig()
    assert cfg.live_type_enabled is False
    assert cfg.live_type_allow_unverified_apps is False


def test_unverified_app_live_types_only_when_user_opts_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Default safe mode (allow_unverified=False): Chrome/IDE skips in-editor partial, inserts final once.
    ed_safe = _BufferEditor("", exposes_win32_edit=False)
    ctrl_safe = _make_ctrl(monkeypatch, ed_safe, live_type=True, allow_unverified=False)
    ctrl_safe.update_phone_status("listening", partial_text="xin chà", session_id="s1")
    assert ed_safe.text == ""
    ctrl_safe.inject_remote_text("xin chào bạn", session_id="s1")
    assert ed_safe.text == "xin chào bạn"
    assert ed_safe.backspaces_sent == 0

    # User opted in (allow_unverified=True): Chrome/IDE streams partials & commits seamlessly at cursor!
    ed_optin = _BufferEditor("", exposes_win32_edit=False)
    ctrl_optin = _make_ctrl(monkeypatch, ed_optin, live_type=True, allow_unverified=True)
    ctrl_optin.update_phone_status("listening", partial_text="xin chả", session_id="s2")
    assert ed_optin.text == "xin chả"
    ctrl_optin.update_phone_status("listening", partial_text="xin chào", session_id="s2")
    assert ed_optin.text == "xin chào"
    ctrl_optin.inject_remote_text("xin chào bạn", session_id="s2")
    assert ed_optin.text == "xin chào bạn"
    assert ed_optin.backspaces_sent == 1  # 'ả' -> 'ào'


def test_unverified_optin_still_blocks_window_switch_and_verifies_win32_edit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Window switch is still blocked even when allow_unverified=True.
    ed_sw = _BufferEditor("", exposes_win32_edit=False)
    ctrl_sw = _make_ctrl(monkeypatch, ed_sw, live_type=True, allow_unverified=True)
    ctrl_sw.update_phone_status("listening", partial_text="xin chào", session_id="sw1")
    ed_sw.hwnd = 999
    res_sw = ctrl_sw.inject_remote_text("không được gõ", session_id="sw1")
    assert res_sw["saved_fallback"] is True
    assert ctrl_sw._last_inject_skip_reason == "window_switched"
    assert ed_sw.text == "xin chào"

    # Classic Win32 Edit still enforces EM_GETSEL + tail-digest even when allow_unverified=True!
    ed_win32 = _BufferEditor("", exposes_win32_edit=True)
    ctrl_win32 = _make_ctrl(monkeypatch, ed_win32, live_type=True, allow_unverified=True)
    ctrl_win32.update_phone_status("listening", partial_text="Mã 1234", session_id="w1")
    assert ed_win32.text == "Mã 1234"
    ed_win32.replace_range(3, 7, "5678")
    res_w = ctrl_win32.inject_remote_text("Mã 9000", session_id="w1")
    assert res_w["saved_fallback"] is True
    assert ctrl_win32._last_inject_skip_reason == "external_edit"
    assert ed_win32.text == "Mã 5678"
    assert ed_win32.backspaces_sent == 0


def test_allow_unverified_mid_session_toggle_applies_next_session_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = _BufferEditor("", exposes_win32_edit=False)
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True, allow_unverified=False)
    ctrl.update_phone_status("listening", partial_text="đầu", session_id="m1")
    assert ed.text == ""
    ctrl.set_live_type_allow_unverified_apps(True, persist=False)
    ctrl.update_phone_status("listening", partial_text="giữa", session_id="m1")
    assert ed.text == ""  # still False for current session
    ctrl.inject_remote_text("chốt một", session_id="m1")
    assert ed.text == "chốt một"

    ed.text = ""
    ed.cursor = 0
    ed.sel_end = 0
    ctrl.update_phone_status("listening", partial_text="phiên sau", session_id="m2")
    assert ed.text == "phiên sau"  # True takes effect on next session
