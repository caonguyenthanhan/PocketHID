"""RC5 regression suite covering P0-07, P0-06, P0-05, and P0-04.

Uses an EditorInjector simulating real per-window buffers and clipboard so
assertions verify the FINAL text inside window A and window B directly.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import DesktopLanServer
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.voice_commands import VoiceCommand


class EditorInjector:
    """Multi-window simulated editor buffer + clipboard."""

    def __init__(self, tok: list[int], clipboard: str = "CLIP_DATA") -> None:
        self.tok = tok
        self.buffers: dict[int, str] = {100: "", 200: ""}
        self.clipboard = clipboard
        self.hotkeys: list[tuple[int, tuple[str, ...]]] = []

    def inject_text(self, text: str) -> None:
        w = self.tok[0]
        self.buffers[w] = self.buffers.get(w, "") + text

    def replace_text(self, backspaces: int, text: str) -> None:
        w = self.tok[0]
        cur = self.buffers.get(w, "")
        if backspaces > 0:
            cur = cur[:-backspaces] if backspaces <= len(cur) else ""
        self.buffers[w] = cur + text

    def execute_command(self, cmd: VoiceCommand) -> None:
        w = self.tok[0]
        if cmd == VoiceCommand.ENTER:
            self.buffers[w] = self.buffers.get(w, "") + "\n"
        elif cmd == VoiceCommand.BACKSPACE:
            self.buffers[w] = self.buffers.get(w, "")[:-1]

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        w = self.tok[0]
        norm = tuple(k.lower() for k in keys)
        self.hotkeys.append((w, norm))
        if norm == ("ctrl", "v"):
            self.buffers[w] = self.buffers.get(w, "") + self.clipboard


def _make_ctrl(
    base_config: DesktopConfig,
    tok: list[int],
    monkeypatch: pytest.MonkeyPatch,
    *,
    live_type: bool = True,
) -> tuple[DesktopCompanionController, EditorInjector, FakeAudioRecorder]:
    base_config.live_type_enabled = live_type
    base_config.audio_duck_mode = "keep"
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: tok[0])
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: tuple(tok))
    inj = EditorInjector(tok)
    rec = FakeAudioRecorder()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=rec,
        stt_engine=FakeSTTEngine(),
        injector=inj,
    )
    ctrl.live_typer = InPlaceLiveTyper(
        get_focus_token=lambda: tuple(tok),  # type: ignore[return-value]
        max_backspaces=120,
    )
    return ctrl, inj, rec


# ---------------------------------------------------------------------------
# P0-07: Desktop-start & Phone-start matrix (LAN/BT x Dictation/Agent x Live-Type)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("transport", ["lan", "bluetooth"])
@pytest.mark.parametrize("mode", ["dictation", "agent"])
@pytest.mark.parametrize("live_type", [True, False])
def test_p0_07_desktop_start_adopts_android_session_id_and_finishes_cleanly(
    transport: str,
    mode: str,
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=live_type)
    if transport == "lan":
        ctrl.register_phone("Android", transport="lan")
    else:
        ctrl.register_phone("Android", transport="bluetooth", send_command_fn=lambda _c, _l: True)

    start_state = ctrl.toggle_agent_recording() if mode == "agent" else ctrl.toggle_recording()
    assert start_state == "recording"

    sid = f"{transport}-{mode}-001"
    ctrl.update_phone_status(
        "listening",
        partial_text="Xin chào" if (mode == "dictation" and live_type) else "",
        session_id=sid,
    )
    if mode == "dictation":
        res = ctrl.inject_remote_text("Xin chào bạn ơi", session_id=sid)
        assert res["action"] == "text"
        assert inj.buffers[100] == "Xin chào bạn ơi "
    else:
        res = ctrl.execute_agent_utterance("control v", source="phone", session_id=sid)
        assert res["action"] == "agent_executed"
        assert inj.buffers[100] == "CLIP_DATA"
    assert ctrl.state == AppState.IDLE


def test_p0_07_desktop_start_phone_audio_stream_adopts_sid_and_preserves_target(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=False)
    ctrl.register_phone("Android", transport="bluetooth", send_command_fn=lambda _c, _l: True)
    assert ctrl.toggle_recording() == "recording"

    # Window switches between PC click and Android audio_start
    tok[:] = [200, 201, 201, 300]
    res = ctrl.begin_phone_audio_stream(sample_rate=16000, session_id="aud-pcstart-1")
    assert res["ok"] is True and res["session_id"] == "aud-pcstart-1"
    assert ctrl._active_session_id == "aud-pcstart-1"
    assert ctrl._capture_target_token == (100, 101, 101, 200)
    # Final dictation into switched window B must be skipped!
    r_fin = ctrl.inject_remote_text("Không vào B", session_id="aud-pcstart-1")
    assert r_fin.get("saved_fallback") is True
    assert inj.buffers[200] == ""


def test_p0_07_lan_and_bt_report_ok_false_on_stale_or_deferred(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, _, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=True)
    lan_tok = "r" * 32
    with DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl) as lan:
        def _post(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            req = urllib.request.Request(
                f"http://127.0.0.1:{lan.port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-PocketHID-Token": lan_tok},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=3) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode("utf-8"))

        code, body = _post("/inject/text", {"text": "ghost", "session_id": "unreg-5"})
        assert code == 200 and body["ok"] is False and body["action"] == "stale_ignored"

        code2, body2 = _post("/agent/execute", {"text": "control v", "session_id": "unreg-6"})
        assert code2 == 200 and body2["ok"] is False and body2["action"] == "stale_ignored"

        # Active live partial -> manual PWA text returns HTTP 409 ok=False
        assert _post("/phone/status", {"state": "listening", "partial_text": "Đang nói", "session_id": "live1"})[0] == 200
        c_def, b_def = _post("/inject/text", {"text": "Gửi tay", "manual": True})
        assert c_def == 409 and b_def["ok"] is False and b_def["action"] == "deferred_recording_active"
        assert b_def["kept_draft"] is True and "giữ bản nháp" in b_def["message"]


# ---------------------------------------------------------------------------
# P0-06: Agent target-window safety (GREEN Ctrl+V, Ctrl+A, Enter, Backspace)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phrase", ["control v", "control a", "xuống hàng"])
@pytest.mark.parametrize(
    ("new_tok", "expected_reason"),
    [
        ([200, 201, 201, 300], "window_switched"),
        ([100, 102, 102, 200], "focus_changed"),
        ([100, 0, 0, 200], "focus_changed"),
    ],
)
def test_p0_06_green_agent_commands_blocked_on_target_drift(
    phrase: str,
    new_tok: list[int],
    expected_reason: str,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=False)
    ctrl.register_phone("Android", transport="bluetooth", send_command_fn=lambda _c, _l: True)
    assert ctrl.toggle_agent_recording() == "recording"
    ctrl.update_phone_status("listening", session_id="ag-drift")

    tok[:] = new_tok
    res = ctrl.execute_agent_utterance(phrase, source="phone", session_id="ag-drift")
    assert res["action"] == "agent_skipped"
    assert res["reason"] == expected_reason
    assert inj.buffers[200] == ""
    assert inj.hotkeys == []
    assert ctrl.state == AppState.IDLE


def test_p0_06_global_shortcut_allowed_even_after_window_switch(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=False)
    ctrl.update_phone_status("listening", session_id="ag-global")
    tok[:] = [200, 201, 201, 300]
    res = ctrl.execute_agent_utterance("windows d", source="phone", session_id="ag-global")
    assert res["action"] == "agent_executed"
    assert inj.hotkeys == [(200, ("win", "d"))]


# ---------------------------------------------------------------------------
# P0-05: Android partial -> PWA manual send -> Android revised final
# ---------------------------------------------------------------------------


def test_p0_05_android_partial_pwa_manual_android_final_preserves_all_text(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=True)

    # Android streams partial
    ctrl.update_phone_status("listening", partial_text="Xin chào một hai", session_id="and-5")
    assert inj.buffers[100] == "Xin chào một hai"

    # PWA manual send while live partial is active -> deferred, draft kept, zero corruption
    r_pwa = ctrl.inject_remote_text("QUAN TRỌNG PWA", manual=True)
    assert r_pwa["ok"] is False
    assert r_pwa["action"] == "deferred_recording_active"
    assert r_pwa["kept_draft"] is True
    assert inj.buffers[100] == "Xin chào một hai"

    # Manual Ctrl+V Agent command during live partial is also deferred
    r_paste = ctrl.execute_agent_utterance("control v", source="phone", manual=True)
    assert r_paste["ok"] is False
    assert r_paste["action"] == "deferred_recording_active"
    assert inj.buffers[100] == "Xin chào một hai"

    # Android revises final cleanly
    r_and = ctrl.inject_remote_text("Chào bạn", session_id="and-5")
    assert r_and["action"] == "text"
    assert ctrl.state == AppState.IDLE
    assert inj.buffers[100] == "Chào bạn "

    # Now PWA retries manual send and succeeds once, nothing lost or overwritten
    r_pwa2 = ctrl.inject_remote_text("QUAN TRỌNG PWA", manual=True)
    assert r_pwa2["action"] == "text"
    assert ctrl.state == AppState.IDLE
    assert inj.buffers[100] == "Chào bạn QUAN TRỌNG PWA "


# ---------------------------------------------------------------------------
# P0-04: Complete isolation of listening/idle/mic_busy
# ---------------------------------------------------------------------------


def test_p0_04_untagged_events_never_touch_tagged_active_session_b(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, _ = _make_ctrl(base_config, tok, monkeypatch, live_type=True)

    ctrl.update_phone_status("listening", partial_text="B đang nói", session_id="sB")
    assert inj.buffers[100] == "B đang nói"

    for st in ("listening", "processing", "error", "idle"):
        r = ctrl.update_phone_status(st, partial_text="SPAM KHÔNG ID")
        assert r["state"] == "ignored_stale"
        assert r["reason"] == "missing_session_id"

    assert ctrl.state == AppState.RECORDING
    assert ctrl._active_session_id == "sB"
    assert inj.buffers[100] == "B đang nói"

    r_fin = ctrl.inject_remote_text("B đang nói chuẩn xác", session_id="sB")
    assert r_fin["action"] == "text"
    assert inj.buffers[100] == "B đang nói chuẩn xác "
    assert ctrl.state == AppState.IDLE


def test_p0_04_mic_busy_from_a_blocked_while_current_b_fallback_preserved(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok = [100, 101, 101, 200]
    ctrl, inj, rec = _make_ctrl(base_config, tok, monkeypatch, live_type=False)

    # Active tagged session B: mic_busy from A or untagged must NOT trigger PC mic!
    ctrl.update_phone_status("listening", session_id="sB")
    assert ctrl.update_phone_status("mic_busy", error="call", session_id="sA-old")["fallback_to_pc"] is False
    assert ctrl.update_phone_status("mic_busy", error="call")["fallback_to_pc"] is False
    assert rec.start_calls == 0
    assert ctrl._active_session_id == "sB"
    assert ctrl.state == AppState.RECORDING

    # Legitimate mic_busy from current session B triggers PC mic fallback
    r_ok = ctrl.update_phone_status("mic_busy", error="call", session_id="sB")
    assert r_ok["fallback_to_pc"] is True
    assert rec.start_calls == 1
    ctrl.cancel_recording()

    # Legitimate Tier-2 abort (audio_end commit=False) followed by mic_busy with SAME sid
    assert ctrl.begin_phone_audio_stream(sample_rate=16000, session_id="aud-busy")["ok"] is True
    assert ctrl.finish_phone_audio_stream(commit=False, session_id="aud-busy") == "idle"
    # Mismatched sid after abort must NOT trigger PC mic
    assert ctrl.update_phone_status("mic_busy", error="silenced", session_id="aud-other")["fallback_to_pc"] is False
    assert rec.start_calls == 1
    # Matching aborted sid MUST still fall back to PC mic!
    assert ctrl.update_phone_status("mic_busy", error="silenced", session_id="aud-busy")["fallback_to_pc"] is True
    assert rec.start_calls == 2
