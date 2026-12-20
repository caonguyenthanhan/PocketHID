"""RC7 regressions: text-region ownership, explicit canceled state, mid-session Live-Type toggle, default OFF."""

from __future__ import annotations

import hashlib
import time
from typing import Any
import unicodedata

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.voice_commands import VoiceCommand


class CaretAwareEditor:
    """Simulated Win32 Edit control exposing exact caret X/Y and UTF-16 EM_GETSEL offsets."""

    def __init__(
        self,
        initial: str = "",
        *,
        hwnd: int = 100,
        focus: int = 101,
        caret_top: int = 200,
        exposes_region: bool = True,
    ) -> None:
        self.hwnd = hwnd
        self.focus = focus
        self.caret_hwnd = focus
        self.caret_top = caret_top
        self.exposes_region = exposes_region
        self.text = initial
        self.cursor = len(initial)
        self.sel_end = len(initial)
        self.backspaces_sent = 0

    def _u16(self, idx: int) -> int:
        return len(self.text[:idx].encode("utf-16-le")) // 2

    def focus_token(self) -> tuple[int, int, int, int]:
        return (self.hwnd, self.focus, self.caret_hwnd if self.exposes_region else 0, self.caret_top)

    def region_token(self) -> tuple[int, int, int, int, int, int, int, int]:
        if not self.exposes_region:
            return (self.hwnd, self.focus, 0, 0, 0, 0, -1, -1)
        s = self._u16(self.cursor)
        e = self._u16(self.sel_end)
        left = 10 + s * 8
        return (self.hwnd, self.focus, self.caret_hwnd, self.caret_top, left, left + 2, s, e)

    def tail_digest(self, hwnd: int, focus: int, sel_end_u16: int, u16_count: int) -> str | None:
        if not self.exposes_region or hwnd != self.hwnd or focus != self.focus:
            return None
        u16_bytes = self.text.encode("utf-16-le")
        end_b = sel_end_u16 * 2
        start_b = end_b - u16_count * 2
        if start_b < 0 or end_b > len(u16_bytes):
            return None
        tail = unicodedata.normalize("NFC", u16_bytes[start_b:end_b].decode("utf-16-le"))
        return hashlib.sha256(tail.encode("utf-8")).hexdigest()

    def move_caret(self, pos: int) -> None:
        self.cursor = max(0, min(len(self.text), pos))
        self.sel_end = self.cursor

    def select_range(self, start: int, end: int) -> None:
        self.cursor = max(0, min(len(self.text), start))
        self.sel_end = max(self.cursor, min(len(self.text), end))

    def user_type(self, s: str) -> None:
        self.text = self.text[: self.cursor] + s + self.text[self.sel_end :]
        self.cursor += len(s)
        self.sel_end = self.cursor

    def inject_text(self, s: str) -> None:
        self.user_type(s)

    def replace_text(self, backspaces: int, s: str) -> None:
        if backspaces > 0:
            self.backspaces_sent += backspaces
            start = max(0, self.cursor - backspaces)
            self.text = self.text[:start] + self.text[self.sel_end :]
            self.cursor = start
            self.sel_end = start
        self.user_type(s)

    def execute_command(self, cmd: VoiceCommand) -> None:
        if cmd == VoiceCommand.BACKSPACE:
            self.replace_text(1, "")
        elif cmd == VoiceCommand.ENTER:
            self.inject_text("\n")

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        pass


def _make_ctrl(
    monkeypatch: pytest.MonkeyPatch,
    editor: CaretAwareEditor,
    *,
    live_type: bool | None = True,
    now_ref: list[float] | None = None,
    events: list[Any] | None = None,
) -> DesktopCompanionController:
    if live_type is None:
        cfg = DesktopConfig(lan_token="p" * 32, audio_duck_mode="keep", append_trailing_space=False)
    else:
        cfg = DesktopConfig(
            lan_token="p" * 32,
            live_type_enabled=live_type,
            audio_duck_mode="keep",
            append_trailing_space=False,
        )
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: editor.hwnd)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", editor.focus_token)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_region_token", editor.region_token)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_edit_tail_digest", editor.tail_digest)
    return DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=editor,
        clock=(lambda: now_ref[0]) if now_ref is not None else time.monotonic,
        on_state_change=(events.append if events is not None else None),
    )


def test_rc7_p0_05_horizontal_caret_move_same_line_preserves_1234(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = CaretAwareEditor("Mã 1234 ")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="h1")
    assert ed.text == "Mã 1234 bản nháp"
    # Move caret right after '4' on the exact same line (top_hwnd, focus, caret_hwnd, caret_top unchanged!)
    ed.move_caret(len("Mã 1234"))
    res = ctrl.inject_remote_text("bản chính", session_id="h1")
    assert "1234" in ed.text
    assert ed.backspaces_sent == 0
    assert res["saved_fallback"] is True
    assert ctrl._last_inject_skip_reason == "caret_moved"
    latest_entry = ctrl.transcript_history.latest()
    assert latest_entry is not None
    assert latest_entry.text == "bản chính"


def test_rc7_p0_05_concurrent_typing_1234_and_selection_never_backspaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed1 = CaretAwareEditor("")
    ctrl1 = _make_ctrl(monkeypatch, ed1, live_type=True)
    ctrl1.update_phone_status("listening", partial_text="bản nháp", session_id="t1")
    ed1.user_type("1234")
    r1 = ctrl1.inject_remote_text("bản chính", session_id="t1")
    assert ed1.text == "bản nháp1234"
    assert ed1.backspaces_sent == 0
    assert r1["saved_fallback"] is True
    assert ctrl1._last_inject_skip_reason == "external_edit"

    ed2 = CaretAwareEditor("")
    ctrl2 = _make_ctrl(monkeypatch, ed2, live_type=True)
    ctrl2.update_phone_status("listening", partial_text="bản nháp", session_id="s1")
    ed2.select_range(0, 4)
    r2 = ctrl2.inject_remote_text("bản chính", session_id="s1")
    assert ed2.text == "bản nháp"
    assert ed2.backspaces_sent == 0
    assert r2["saved_fallback"] is True
    assert ctrl2._last_inject_skip_reason == "selection_changed"


def test_rc7_p0_05_unverifiable_editor_uses_pill_caption_and_single_final_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = CaretAwareEditor("Mã 1234 ", exposes_region=False)
    events: list[Any] = []
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True, events=events)

    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="u1")
    assert ed.text == "Mã 1234 "
    assert any(getattr(e, "live_caption", "") == "bản nháp" for e in events)

    ed.move_caret(len("Mã 1234"))
    res = ctrl.inject_remote_text("bản chính", session_id="u1")
    assert res["action"] == "text"
    assert "1234" in ed.text
    assert ed.backspaces_sent == 0


def test_rc7_p0_05_default_live_type_off_keeps_pill_caption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = CaretAwareEditor("Mã 1234 ")
    events: list[Any] = []
    ctrl = _make_ctrl(monkeypatch, ed, live_type=None, events=events)

    assert ctrl.config.live_type_enabled is False
    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="d1")
    assert ed.text == "Mã 1234 "
    assert any(getattr(e, "live_caption", "") == "bản nháp" for e in events)

    res = ctrl.inject_remote_text("bản chính", session_id="d1")
    assert res["action"] == "text"
    assert ed.text == "Mã 1234 bản chính"
    assert ed.backspaces_sent == 0


@pytest.mark.parametrize("delay_s", [0.0, 30.0, 300.0])
def test_rc7_p1_explicit_canceled_frees_pwa_immediately_and_blocks_late_final(
    monkeypatch: pytest.MonkeyPatch,
    delay_s: float,
) -> None:
    now = [1000.0]
    ed = CaretAwareEditor("")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True, now_ref=now)

    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="c1")
    cancel_res = ctrl.update_phone_status("canceled", session_id="c1")
    assert cancel_res["state"] == "canceled"
    assert ctrl.state == AppState.IDLE
    assert ed.backspaces_sent == 0  # never erase uncertain partial on remote cancel

    now[0] += delay_s
    r_pwa = ctrl.inject_remote_text("PWA", manual=True)
    assert r_pwa["action"] == "text"
    assert r_pwa.get("kept_draft") is not True

    r_late = ctrl.inject_remote_text("final muộn", session_id="c1")
    assert r_late["action"] == "stale_ignored"
    assert r_late["reason"] == "session_canceled"
    assert "final muộn" not in ed.text


def test_rc7_p1_canceled_after_idle_clears_pending_and_ignores_unrelated_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = CaretAwareEditor("")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    # Canceled arriving AFTER idle promotes pending session -> still clears pending cleanly.
    ctrl.update_phone_status("listening", partial_text="bản nháp", session_id="p1")
    ctrl.update_phone_status("idle", session_id="p1")
    assert ctrl.inject_remote_text("blocked", manual=True)["action"] == "deferred_recording_active"
    ctrl.update_phone_status("canceled", session_id="p1")
    assert ctrl.inject_remote_text("allowed", manual=True)["action"] == "text"
    assert ctrl.inject_remote_text("late p1", session_id="p1")["action"] == "stale_ignored"

    # Stale canceled from session X must NOT kill active session Y.
    ctrl.update_phone_status("listening", partial_text="giữ Y", session_id="y1")
    res_stale = ctrl.update_phone_status("canceled", session_id="p1")
    assert res_stale["state"] == "ignored_stale"
    assert ctrl.state == AppState.RECORDING
    assert ctrl.inject_remote_text("giữ Y chốt", session_id="y1")["action"] == "text"


def test_rc7_p1_mid_session_live_type_toggle_applies_next_session_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ON -> OFF mid-session: finishes cleanly with ON snapshot, next session uses OFF.
    ed1 = CaretAwareEditor("")
    ctrl1 = _make_ctrl(monkeypatch, ed1, live_type=True)
    ctrl1.update_phone_status("listening", partial_text="bản nháp", session_id="m1")
    ctrl1.set_live_type_enabled(False, persist=False)
    ctrl1.inject_remote_text("bản chính", session_id="m1")
    assert ed1.text == "bản chính"
    assert "bản nhápbản chính" not in ed1.text

    # Next session picks up False.
    ed1.text = ""
    ed1.cursor = 0
    ed1.sel_end = 0
    ctrl1.update_phone_status("listening", partial_text="tạm mới", session_id="m1b")
    assert ed1.text == ""
    ctrl1.inject_remote_text("cuối mới", session_id="m1b")
    assert ed1.text == "cuối mới"

    # OFF -> ON mid-session: stays single-insert for current session, next session uses ON.
    ed2 = CaretAwareEditor("")
    ctrl2 = _make_ctrl(monkeypatch, ed2, live_type=False)
    ctrl2.update_phone_status("listening", partial_text="nháp", session_id="m2")
    ctrl2.set_live_type_enabled(True, persist=False)
    ctrl2.update_phone_status("listening", partial_text="nháp hai", session_id="m2")
    assert ed2.text == ""
    ctrl2.inject_remote_text("bản chính", session_id="m2")
    assert ed2.text == "bản chính"
    assert ed2.backspaces_sent == 0

    ed2.text = ""
    ed2.cursor = 0
    ed2.sel_end = 0
    ctrl2.update_phone_status("listening", partial_text="phiên sau", session_id="m2b")
    assert ed2.text == "phiên sau"
