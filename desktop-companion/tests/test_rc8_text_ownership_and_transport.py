"""RC8 regressions: same-length content edits (Live-Type ON), selection/caret drift (Live-Type OFF), PC & Phone, tail-digest safety."""

from __future__ import annotations

import hashlib
import unicodedata

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.voice_commands import VoiceCommand
from pockethid_desktop.win32_system import get_foreground_edit_tail_digest


class _NonEmptyAudioRecorder(FakeAudioRecorder):
    def stop(self) -> bytes:
        super().stop()
        return b"RIFF\x24\x00\x00\x00WAVEfmt "


class _FullEditControl:
    def __init__(
        self,
        initial: str = "",
        *,
        hwnd: int = 100,
        focus: int = 101,
        caret_top: int = 200,
        exposes_tail: bool = True,
    ) -> None:
        self.hwnd = hwnd
        self.focus = focus
        self.caret_hwnd = focus
        self.caret_top = caret_top
        self.text = initial
        self.cursor = len(initial)
        self.sel_end = len(initial)
        self.backspaces_sent = 0
        self.exposes_tail = exposes_tail

    def _u16(self, idx: int) -> int:
        return len(self.text[:idx].encode("utf-16-le")) // 2

    def focus_token(self) -> tuple[int, int, int, int]:
        return (self.hwnd, self.focus, self.caret_hwnd, self.caret_top)

    def region_token(self) -> tuple[int, int, int, int, int, int, int, int]:
        s = self._u16(self.cursor)
        e = self._u16(self.sel_end)
        left = 10 + e * 8
        return (self.hwnd, self.focus, self.caret_hwnd, self.caret_top, left, left + 2, s, e)

    def tail_digest(self, hwnd: int, focus: int, sel_end_u16: int, u16_count: int) -> str | None:
        if not self.exposes_tail or hwnd != self.hwnd or focus != self.focus:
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
        if cmd == VoiceCommand.BACKSPACE:
            self.replace_text(1, "")
        elif cmd == VoiceCommand.ENTER:
            self.inject_text("\n")

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        pass


def _make_ctrl(
    monkeypatch: pytest.MonkeyPatch,
    ed: _FullEditControl,
    *,
    live_type: bool,
    transcript: str = "",
) -> DesktopCompanionController:
    cfg = DesktopConfig(
        lan_token="p" * 32,
        live_type_enabled=live_type,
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
        recorder=_NonEmptyAudioRecorder(),
        stt_engine=FakeSTTEngine(transcript=transcript),
        injector=ed,
    )


@pytest.mark.parametrize("via_idle", [False, True])
def test_rc8_case1_live_on_same_length_replacement_blocks_backspace(
    monkeypatch: pytest.MonkeyPatch,
    via_idle: bool,
) -> None:
    ed = _FullEditControl("")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    ctrl.update_phone_status("listening", partial_text="Mã 1234", session_id="c1")
    assert ed.text == "Mã 1234"
    if via_idle:
        ctrl.update_phone_status("idle", session_id="c1")
    # Same length (4 chars), exact same sel_start/sel_end and rcCaret coords!
    ed.replace_range(3, 7, "5678")
    res = ctrl.inject_remote_text("Mã 9000", session_id="c1")
    assert ed.text == "Mã 5678"
    assert ed.backspaces_sent == 0
    assert res["saved_fallback"] is True
    assert ctrl._last_inject_skip_reason == "external_edit"
    latest = ctrl.transcript_history.latest()
    assert latest is not None and latest.text == "Mã 9000"


@pytest.mark.parametrize("via_idle", [False, True])
def test_rc8_case1_live_on_lost_tail_verifier_refuses_backspace(
    monkeypatch: pytest.MonkeyPatch,
    via_idle: bool,
) -> None:
    ed = _FullEditControl("")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    ctrl.update_phone_status("listening", partial_text="Mã 1234", session_id="cu1")
    assert ed.text == "Mã 1234"
    if via_idle:
        ctrl.update_phone_status("idle", session_id="cu1")
    ed.exposes_tail = False
    res = ctrl.inject_remote_text("Mã 9000", session_id="cu1")
    assert ed.text == "Mã 1234"
    assert ed.backspaces_sent == 0
    assert res["saved_fallback"] is True
    assert ctrl._last_inject_skip_reason == "content_unverified"


def test_rc8_case1_live_on_unchanged_matching_digest_replaces_normally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ed = _FullEditControl("")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    ctrl.update_phone_status("listening", partial_text="Mã 1234", session_id="ok1")
    assert ed.text == "Mã 1234"
    res = ctrl.inject_remote_text("Mã 9000", session_id="ok1")
    assert res.get("saved_fallback") is not True
    assert ed.text == "Mã 9000"
    assert ed.backspaces_sent == 4


@pytest.mark.parametrize("mode", ["phone_direct", "phone_idle", "pc"])
def test_rc8_case2_live_off_selection_blocks_overwrite(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    ed = _FullEditControl("Mã 1234")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=False, transcript="ghi chú")
    if mode == "pc":
        ctrl.set_mic_source("pc", persist=False)
        ctrl.start_recording()
        ed.select_range(3, 7)
        ctrl.toggle_recording()
        assert ctrl.wait_until_idle(timeout=3.0)
    else:
        ctrl.update_phone_status("listening", partial_text="", session_id="c2")
        if mode == "phone_idle":
            ctrl.update_phone_status("idle", session_id="c2")
        ed.select_range(3, 7)
        res = ctrl.inject_remote_text("ghi chú", session_id="c2")
        assert res["saved_fallback"] is True
    assert ed.text == "Mã 1234"
    assert ctrl._last_inject_skip_reason == "selection_changed"
    latest = ctrl.transcript_history.latest()
    assert latest is not None and latest.text == "ghi chú"


@pytest.mark.parametrize("mode", ["phone_direct", "phone_idle", "pc"])
def test_rc8_case3_live_off_caret_after_m_blocks_insert(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    ed = _FullEditControl("Mã 1234")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=False, transcript="ghi chú")
    if mode == "pc":
        ctrl.set_mic_source("pc", persist=False)
        ctrl.start_recording()
        ed.move_caret(1)
        ctrl.toggle_recording()
        assert ctrl.wait_until_idle(timeout=3.0)
    else:
        ctrl.update_phone_status("listening", partial_text="", session_id="c3")
        if mode == "phone_idle":
            ctrl.update_phone_status("idle", session_id="c3")
        ed.move_caret(1)
        res = ctrl.inject_remote_text("ghi chú", session_id="c3")
        assert res["saved_fallback"] is True
    assert ed.text == "Mã 1234"
    assert ctrl._last_inject_skip_reason == "caret_moved"
    latest = ctrl.transcript_history.latest()
    assert latest is not None and latest.text == "ghi chú"


@pytest.mark.parametrize("mode", ["phone_direct", "phone_idle", "pc"])
def test_rc8_live_off_unchanged_target_inserts_normally(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    ed = _FullEditControl("Mã 1234 ")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=False, transcript="ghi chú")
    if mode == "pc":
        ctrl.set_mic_source("pc", persist=False)
        ctrl.start_recording()
        ctrl.toggle_recording()
        assert ctrl.wait_until_idle(timeout=3.0)
    else:
        ctrl.update_phone_status("listening", partial_text="", session_id="ok2")
        if mode == "phone_idle":
            ctrl.update_phone_status("idle", session_id="ok2")
        res = ctrl.inject_remote_text("ghi chú", session_id="ok2")
        assert res.get("saved_fallback") is not True
    assert ed.text == "Mã 1234 ghi chú"


def test_rc8_tail_digest_fail_closed_boundaries() -> None:
    assert get_foreground_edit_tail_digest(0, 101, 4, 4) is None
    assert get_foreground_edit_tail_digest(100, 0, 4, 4) is None
    assert get_foreground_edit_tail_digest(100, 101, 3, 4) is None
    assert get_foreground_edit_tail_digest(100, 101, 2000, 2000) is None


@pytest.mark.parametrize("via_idle", [False, True])
def test_rc8_p0_05a_caret_move_before_first_partial_blocks_partial_and_final(
    monkeypatch: pytest.MonkeyPatch,
    via_idle: bool,
) -> None:
    ed = _FullEditControl("Mã 1234")
    ctrl = _make_ctrl(monkeypatch, ed, live_type=True)

    ctrl.update_phone_status("listening", partial_text="", session_id="a1")
    ed.move_caret(1)  # right after 'M', before first non-empty partial
    ctrl.update_phone_status("listening", partial_text="ghi ch", session_id="a1")
    assert ed.text == "Mã 1234"
    if via_idle:
        ctrl.update_phone_status("idle", session_id="a1")
    res = ctrl.inject_remote_text("ghi chú", session_id="a1")
    assert res["saved_fallback"] is True
    assert ed.text == "Mã 1234"
    assert ed.backspaces_sent == 0
    assert ctrl._last_inject_skip_reason == "caret_moved"
    latest = ctrl.transcript_history.latest()
    assert latest is not None and latest.text == "ghi chú"


@pytest.mark.parametrize(
    "live_type,mode",
    [
        (True, "phone_direct"),
        (True, "phone_idle"),
        (True, "pc"),
        (False, "phone_direct"),
        (False, "phone_idle"),
        (False, "pc"),
    ],
)
def test_rc8_p0_05b_selection_becomes_readable_mid_session_blocks_overwrite(
    monkeypatch: pytest.MonkeyPatch,
    live_type: bool,
    mode: str,
) -> None:
    ed = _FullEditControl("Mã 1234", exposes_tail=False)
    sel_readable = [False]

    def _region() -> tuple[int, int, int, int, int, int, int, int]:
        if not sel_readable[0]:
            return (ed.hwnd, ed.focus, ed.caret_hwnd, ed.caret_top, 0, 0, -1, -1)
        s = ed._u16(ed.cursor)
        e = ed._u16(ed.sel_end)
        left = 10 + e * 8
        return (ed.hwnd, ed.focus, ed.caret_hwnd, ed.caret_top, left, left + 2, s, e)

    ctrl = _make_ctrl(monkeypatch, ed, live_type=live_type, transcript="ghi chú")
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_region_token", _region)

    if mode == "pc":
        ctrl.set_mic_source("pc", persist=False)
        ctrl.start_recording()
        sel_readable[0] = True
        ed.select_range(3, 7)
        ctrl.toggle_recording()
        assert ctrl.wait_until_idle(timeout=3.0)
    else:
        ctrl.update_phone_status("listening", partial_text="", session_id="b1")
        if mode == "phone_idle":
            ctrl.update_phone_status("idle", session_id="b1")
        sel_readable[0] = True
        ed.select_range(3, 7)
        res = ctrl.inject_remote_text("ghi chú", session_id="b1")
        assert res["saved_fallback"] is True

    assert ed.text == "Mã 1234"
    assert ed.backspaces_sent == 0
    assert ctrl._last_inject_skip_reason == "selection_changed"
    latest = ctrl.transcript_history.latest()
    assert latest is not None and latest.text == "ghi chú"
