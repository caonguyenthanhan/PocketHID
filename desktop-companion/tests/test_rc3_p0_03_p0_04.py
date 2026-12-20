"""Regression tests for RC3 corrective fixes (P0-03, P0-04, LAN HTTP 413)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Any

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.bt_server import DesktopBluetoothServer
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import DesktopLanServer
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.voice_commands import VoiceCommand


class _RecordingLiveTyper(InPlaceLiveTyper):
    """Tracks live-type erase counts cleanly via FakeTextInjector.commands."""


def _make_ctrl(
    base_config: DesktopConfig,
    tok: list[int],
    now: list[float],
    *,
    live_type: bool = True,
    stt_engine: Any | None = None,
    tiny_ai_editor: Any | None = None,
) -> tuple[DesktopCompanionController, FakeTextInjector]:
    base_config.live_type_enabled = live_type
    base_config.audio_duck_mode = "off"
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=stt_engine or FakeSTTEngine(),
        injector=inj,
        tiny_ai_editor=tiny_ai_editor,
        clock=lambda: now[0],
    )
    ctrl.live_typer = _RecordingLiveTyper(
        get_focus_token=lambda: tuple(tok),  # type: ignore[return-value]
        max_backspaces=120,
    )
    return ctrl, inj


# ---------------------------------------------------------------------------
# P0-03: Voice CommandAction target-window & focus safety
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("live_type", [True, False])
@pytest.mark.parametrize(
    ("drift_kind", "new_tok", "expected_reason"),
    [
        ("window_switch", [200, 201, 201, 300], "window_switched"),
        ("child_field_switch", [100, 102, 102, 200], "focus_changed"),
        ("focus_loss", [100, 0, 0, 200], "focus_changed"),
    ],
)
def test_p0_03_phone_command_action_blocked_on_target_drift(
    live_type: bool,
    drift_kind: str,
    new_tok: list[int],
    expected_reason: str,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    ctrl.update_phone_status(
        "listening",
        partial_text="Nội dung A" if live_type else "",
        session_id="sA",
    )
    inj.texts.clear()
    inj.commands.clear()

    tok[:] = new_tok
    res = ctrl.inject_remote_text("xuống dòng", session_id="sA")
    assert res["action"] == "command_skipped", f"failed for {drift_kind}"
    assert res["reason"] == expected_reason
    assert inj.commands == []
    assert inj.texts == []
    assert ctrl.state == AppState.IDLE


def test_p0_03_pc_worker_command_action_blocked_on_window_switch(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    stt = FakeSTTEngine(transcript="xuống dòng")
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=False, stt_engine=stt)

    sid = ctrl._begin_capture_target_binding(source="pc")
    with ctrl._lock:
        ctrl._state = AppState.TRANSCRIBING
        ctrl._active_capture_source = "pc"

    # User switches from Word (100) to chat window (200) while STT runs
    tok[:] = [200, 201, 201, 300]
    ctrl._transcribe_and_inject(b"fake-wav", "vi", "pc", 1.0, "dictation", sid)
    assert inj.commands == []
    assert ctrl.state == AppState.IDLE


def test_p0_03_inject_remote_command_blocked_on_drift_and_releases_state(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=False)

    ctrl.update_phone_status("listening", session_id="sA")
    tok[:] = [200, 201, 201, 300]
    res = ctrl.inject_remote_command("enter", session_id="sA")
    assert res["action"] == "command_skipped"
    assert res["reason"] == "window_switched"
    assert inj.commands == []
    assert ctrl.state == AppState.IDLE


def test_p0_03_same_window_command_action_still_executes(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    ctrl.update_phone_status("listening", session_id="sA")
    res = ctrl.inject_remote_text("xuống dòng", session_id="sA")
    assert res["action"] == "command"
    assert inj.commands == [VoiceCommand.ENTER]


# ---------------------------------------------------------------------------
# P0-04: A/B Recording Session Identity Matrix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("live_type", [True, False])
def test_p0_04_cancel_a_switch_b_blocks_late_final_a_tagged_and_legacy(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    # Tagged session A canceled -> switch to B -> late final A must be dropped
    ctrl.update_phone_status("listening", partial_text="Câu A" if live_type else "", session_id="sA")
    ctrl.cancel_recording()
    tok[:] = [200, 201, 201, 300]
    inj.texts.clear()
    inj.commands.clear()

    res_tagged = ctrl.inject_remote_text("Câu A đến muộn", session_id="sA")
    assert res_tagged["action"] == "stale_ignored"
    assert res_tagged["reason"] == "session_canceled"
    assert inj.texts == []
    assert inj.commands == []

    # Legacy untagged result after cancel must also be dropped
    res_legacy = ctrl.inject_remote_text("Câu A không gắn ID")
    assert res_legacy["action"] == "stale_ignored"
    assert res_legacy["reason"] == "session_canceled"
    assert inj.texts == []
    assert ctrl.state == AppState.IDLE


@pytest.mark.parametrize("live_type", [True, False])
def test_p0_04_a_idle_then_b_recording_drops_late_final_a_and_b_completes(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    # A runs and goes idle while STT is still pending
    ctrl.update_phone_status("listening", partial_text="Nội dung A" if live_type else "", session_id="sA")
    ctrl.update_phone_status("idle", session_id="sA")

    # B begins on same or different window and types live partial B
    ctrl.update_phone_status("listening", partial_text="Câu B đang" if live_type else "", session_id="sB")
    texts_before = list(inj.texts)
    cmds_before = list(inj.commands)

    # Late final A arrives while B is actively recording (dictation & command)
    r_text = ctrl.inject_remote_text("Nội dung A đầy đủ", session_id="sA")
    r_cmd = ctrl.inject_remote_text("xuống dòng", session_id="sA")
    assert r_text["action"] == "stale_ignored"
    assert r_cmd["action"] == "stale_ignored"
    # Zero Backspaces, zero injected text, B still recording!
    assert inj.texts == texts_before
    assert inj.commands == cmds_before
    assert ctrl.state == AppState.RECORDING
    if live_type:
        assert ctrl.live_typer.active_text == "Câu B đang"

    # Now valid final B arrives and completes cleanly
    r_b = ctrl.inject_remote_text("Câu B đang gõ xong", session_id="sB")
    assert r_b["action"] == "text"
    assert ctrl.state == AppState.IDLE
    assert any("gõ xong" in t for t in inj.texts)


def test_p0_04_duplicate_and_out_of_order_events_during_b(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    ctrl.update_phone_status("listening", partial_text="A", session_id="sA")
    r1 = ctrl.inject_remote_text("Câu A", session_id="sA")
    assert r1["action"] == "text"
    r_dup = ctrl.inject_remote_text("Câu A lặp", session_id="sA")
    assert r_dup["action"] == "stale_ignored"
    assert r_dup["reason"] == "duplicate_session"

    # Start session B and blast out-of-order events from completed sA and unknown sOld
    ctrl.update_phone_status("listening", partial_text="B đang nói", session_id="sB")
    for st in ("listening", "processing", "error", "idle"):
        resp = ctrl.update_phone_status(st, partial_text="SPAM A", session_id="sA")
        assert resp.get("stale_session") is True
    assert ctrl.state == AppState.RECORDING
    assert ctrl.live_typer.active_text == "B đang nói"
    assert "SPAM A" not in "".join(inj.texts)


def test_p0_04_disconnect_and_error_tombstone_legacy_and_tagged(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    ctrl.register_phone("TestPhone", transport="lan")
    ctrl.update_phone_status("listening", partial_text="Chưa xong", session_id="sDisc")
    assert ctrl.unregister_phone(transport="lan") is True
    assert ctrl.inject_remote_text("Đến sau ngắt kết nối", session_id="sDisc")["action"] == "stale_ignored"
    assert ctrl.inject_remote_text("Không ID sau ngắt kết nối")["action"] == "stale_ignored"
    assert "Đến sau" not in "".join(inj.texts)

    # Error state tombstones session
    ctrl.update_phone_status("listening", partial_text="Sắp lỗi", session_id="sErr")
    ctrl.update_phone_status("error", error="mic_failed", session_id="sErr")
    assert ctrl.inject_remote_text("Đến sau lỗi", session_id="sErr")["action"] == "stale_ignored"
    assert ctrl.inject_remote_text("Không ID sau lỗi")["action"] == "stale_ignored"


def test_p0_04_phone_idle_or_error_does_not_clobber_active_pc_session(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    pc_sid = ctrl._begin_capture_target_binding(source="pc")
    with ctrl._lock:
        ctrl._state = AppState.RECORDING
        ctrl._active_capture_source = "pc"
    ctrl.live_typer.plan_partial("PC đang thu")

    ctrl.update_phone_status("idle")
    assert ctrl.state == AppState.RECORDING
    assert ctrl._active_session_id == pc_sid
    assert ctrl._capture_target_token == (100, 101, 101, 200)
    assert ctrl.live_typer.active_text == "PC đang thu"

    ctrl.update_phone_status("error", error="phone_glitch")
    assert ctrl._active_session_id == pc_sid
    assert ctrl._capture_target_token == (100, 101, 101, 200)
    assert ctrl.live_typer.active_text == "PC đang thu"
    assert inj.commands == []


def test_p0_04_pc_canceled_while_stt_and_tiny_ai_in_flight(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]

    # Part 1: canceled during STT
    entered = threading.Event()
    gate = threading.Event()
    stt = FakeSTTEngine(transcript="Câu A bị hủy", gate=gate, entered=entered)
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=False, stt_engine=stt)
    sid_a = ctrl._begin_capture_target_binding(source="pc")
    with ctrl._lock:
        ctrl._state = AppState.TRANSCRIBING
        ctrl._active_capture_source = "pc"

    t = threading.Thread(
        target=ctrl._transcribe_and_inject,
        args=(b"wav", "vi", "pc", 1.0, "dictation", sid_a),
        daemon=True,
    )
    t.start()
    assert entered.wait(timeout=2.0)
    ctrl.cancel_recording()
    gate.set()
    t.join(timeout=2.0)
    assert inj.texts == []

    # Part 2: canceled and replaced by B while Tiny AI is running
    class _CancelingEditor:
        last_reject_reason = ""

        def edit(self, text: str, **_: Any) -> str:
            ctrl.cancel_recording()
            ctrl._begin_capture_target_binding(source="pc")
            with ctrl._lock:
                ctrl._state = AppState.RECORDING
                ctrl._active_capture_source = "pc"
            return text + " edited"

    base_config.tiny_ai_mode = "format"
    stt2 = FakeSTTEngine(transcript="Câu A qua AI")
    ctrl, inj = _make_ctrl(
        base_config, tok, now, live_type=False, stt_engine=stt2, tiny_ai_editor=_CancelingEditor()
    )
    sid_a2 = ctrl._begin_capture_target_binding(source="pc")
    with ctrl._lock:
        ctrl._state = AppState.TRANSCRIBING
        ctrl._active_capture_source = "pc"
    ctrl._transcribe_and_inject(b"wav", "vi", "pc", 1.0, "dictation", sid_a2)
    assert inj.texts == []
    assert ctrl.state == AppState.RECORDING


def test_p0_04_agent_late_result_from_canceled_a_preserves_pending_b(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 777)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: (777, 778, 778, 10))
    tok = [777, 778, 778, 10]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=False)

    ctrl.update_phone_status("listening", session_id="sA")
    ctrl.cancel_recording()
    ctrl.update_phone_status("listening", session_id="sB")
    plan_b = ctrl.execute_agent_utterance("đóng cửa sổ", source="phone", session_id="sB")
    assert plan_b["action"] == "agent_confirm"
    pid_b = plan_b["plan_id"]

    # Late Agent result from canceled sA must NOT execute or clear B's pending plan
    stale_res = ctrl.execute_agent_utterance("đóng tab", source="phone", session_id="sA")
    assert stale_res["action"] == "stale_ignored"
    assert inj.hotkeys == []
    assert ctrl.confirm_pending_agent_action(plan_id=pid_b, source="phone")["action"] == "agent_executed"
    assert inj.hotkeys == [("alt", "f4")]


def test_p0_04_manual_pwa_text_never_disturbs_active_session_b(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell_flag = [False]
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: shell_flag[0])
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    # Works with no active session
    assert ctrl.inject_remote_text("Gõ tay", manual=True)["action"] == "text"
    assert inj.texts[-1] == "Gõ tay "

    # Still blocks unfocused shell even when manual=True
    shell_flag[0] = True
    res_shell = ctrl.inject_remote_text("Không chèn shell", manual=True)
    assert res_shell.get("saved_fallback") is True
    assert res_shell.get("skip_reason") == "unfocused_shell"
    shell_flag[0] = False

    # Manual text during active live-typed session B is deferred to protect PWA text
    ctrl.update_phone_status("listening", partial_text="B đang ghi", session_id="sB")
    res_m = ctrl.inject_remote_text("Chèn nhanh PWA", manual=True)
    assert res_m["ok"] is False
    assert res_m["action"] == "deferred_recording_active"
    assert res_m["kept_draft"] is True
    assert ctrl.state == AppState.RECORDING
    assert ctrl.live_typer.active_text == "B đang ghi"


def test_p0_04_phone_audio_stream_session_isolation(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, _ = _make_ctrl(base_config, tok, now, live_type=False)

    start_a = ctrl.begin_phone_audio_stream(sample_rate=16000, session_id="audA")
    assert start_a["ok"] is True and start_a["session_id"] == "audA"
    assert ctrl.finish_phone_audio_stream(commit=False, session_id="audA") == AppState.IDLE.value

    start_b = ctrl.begin_phone_audio_stream(sample_rate=16000, session_id="audB")
    assert start_b["ok"] is True and start_b["session_id"] == "audB"
    # Stale audio_start/audio_end from audA must be ignored
    assert ctrl.begin_phone_audio_stream(sample_rate=16000, session_id="audA")["ok"] is False
    assert ctrl.finish_phone_audio_stream(commit=False, session_id="audA") == AppState.RECORDING.value
    assert ctrl.state == AppState.RECORDING
    assert ctrl.finish_phone_audio_stream(commit=False, session_id="audB") == AppState.IDLE.value


# ---------------------------------------------------------------------------
# LAN/BT protocol forwarding & deterministic HTTP 413 drain fix
# ---------------------------------------------------------------------------


def test_lan_forwards_session_id_manual_and_returns_clean_413_five_times(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok_box = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok_box, now, live_type=True)

    lan_tok = "z" * 32
    lan = DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl)
    lan.start()
    try:
        def _post(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            req = urllib.request.Request(
                f"http://127.0.0.1:{lan.port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-PocketHID-Token": lan_tok,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=3) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode("utf-8"))

        # Strict boolean validation on manual field
        code_bad, body_bad = _post("/inject/text", {"text": "abc", "manual": "yes"})
        assert code_bad == 400 and body_bad["error"] == "field_manual_must_be_boolean"
        code_bad_c, body_bad_c = _post("/inject/command", {"command": "enter", "manual": 1})
        assert code_bad_c == 400 and body_bad_c["error"] == "field_manual_must_be_boolean"

        # End-to-end A idle -> B listening -> late A dropped -> B succeeds
        assert _post("/phone/status", {"state": "listening", "session_id": "sA"})[0] == 200
        assert _post("/phone/status", {"state": "idle", "session_id": "sA"})[0] == 200
        assert (
            _post(
                "/phone/status",
                {"state": "listening", "partial_text": "B partial", "session_id": "sB"},
            )[0]
            == 200
        )
        c_stale, b_stale = _post("/inject/text", {"text": "Late A", "session_id": "sA"})
        assert c_stale == 200 and b_stale["action"] == "stale_ignored"
        c_stale_cmd, b_stale_cmd = _post("/inject/command", {"command": "enter", "session_id": "sA"})
        assert c_stale_cmd == 200 and b_stale_cmd["action"] == "stale_ignored"
        assert inj.commands == []
        c_ok_b, b_ok_b = _post("/inject/text", {"text": "B partial xong", "session_id": "sB"})
        assert c_ok_b == 200 and b_ok_b["action"] == "text"

        # Oversized body HTTP 413 must succeed cleanly 5/5 times without WinError 10053
        big_body = json.dumps({"text": "x" * 200000}).encode("utf-8")
        for i in range(5):
            req = urllib.request.Request(
                f"http://127.0.0.1:{lan.port}/inject/text",
                data=big_body,
                headers={
                    "Content-Type": "application/json",
                    "X-PocketHID-Token": lan_tok,
                },
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req, timeout=3)
            assert exc_info.value.code == 413, f"iteration {i}"
            err_json = json.loads(exc_info.value.read().decode("utf-8"))
            assert err_json["error"] == "payload_too_large"
    finally:
        lan.stop()


def test_bt_forwards_session_id_and_manual_on_status_text_cmd_and_audio() -> None:
    import socket
    from pockethid_desktop.bt_server import encode_bt_frame

    calls: list[tuple[str, dict[str, Any]]] = []

    class _SpyTarget:
        def get_status(self) -> dict[str, Any]:
            return {"language": "vi"}

        def register_phone(self, device_name: str = "Android Phone", **kw: Any) -> dict[str, Any]:
            return {"ok": True, "device_name": device_name}

        def unregister_phone(self, **kw: Any) -> bool:
            return True

        def refresh_phone_heartbeat(self, **kw: Any) -> bool:
            return True

        def update_phone_status(self, **kw: Any) -> dict[str, Any]:
            calls.append(("status", kw))
            return {"state": kw.get("state")}

        def inject_remote_text(self, **kw: Any) -> dict[str, Any]:
            calls.append(("text", kw))
            return {"action": "text"}

        def execute_agent_utterance(self, **kw: Any) -> dict[str, Any]:
            calls.append(("agent", kw))
            return {"action": "agent_executed"}

        def inject_remote_command(self, cmd: str, **kw: Any) -> dict[str, Any]:
            calls.append(("cmd", {"cmd": cmd, **kw}))
            return {"action": "command"}

        def begin_phone_audio_stream(self, **kw: Any) -> dict[str, Any]:
            calls.append(("audio_start", kw))
            return {"ok": True}

        def finish_phone_audio_stream(self, **kw: Any) -> str:
            calls.append(("audio_end", kw))
            return "idle"

    def _read_line(sock: socket.socket) -> dict[str, Any]:
        buf = bytearray()
        while not buf.endswith(b"\n"):
            chunk = sock.recv(1)
            assert chunk
            buf.extend(chunk)
        return json.loads(buf.decode("utf-8"))

    bt = DesktopBluetoothServer(target=_SpyTarget())  # type: ignore[arg-type]
    srv_sock, cli_sock = socket.socketpair()
    srv_sock.settimeout(3.0)
    cli_sock.settimeout(3.0)
    worker = threading.Thread(
        target=bt.serve_client_socket,
        args=(srv_sock, "TestBT"),
        daemon=True,
    )
    worker.start()
    try:
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Pixel Test"}))
        assert _read_line(cli_sock)["cmd"] == "welcome"

        cli_sock.sendall(
            encode_bt_frame({"cmd": "phone_status", "state": "listening", "session_id": "bt1"})
        )
        payloads = [
            {"cmd": "inject_text", "text": "Xin chào", "session_id": "bt1", "manual": True},
            {"cmd": "inject_text", "text": "đóng tab", "mode": "agent", "session_id": "bt2"},
            {"cmd": "inject_agent", "text": "control c", "session_id": "bt2b", "manual": False},
            {"cmd": "inject_command", "command": "enter", "session_id": "bt3", "manual": False},
            {"cmd": "audio_start", "sample_rate": 16000, "session_id": "bt4"},
            {"cmd": "audio_end", "commit": False, "session_id": "bt4"},
        ]
        for msg in payloads:
            cli_sock.sendall(encode_bt_frame(msg))
            ack = _read_line(cli_sock)
            assert ack["cmd"] == "ack" and ack["ok"] is True
    finally:
        cli_sock.close()
        worker.join(timeout=2.0)

    assert calls[0] == ("status", {"state": "listening", "partial_text": "", "error": "", "session_id": "bt1"})
    assert calls[1] == ("text", {"text": "Xin chào", "auto_commands": True, "session_id": "bt1", "manual": True})
    assert calls[2] == ("agent", {"text": "đóng tab", "source": "phone", "session_id": "bt2", "manual": False})
    assert calls[3] == ("agent", {"text": "control c", "source": "phone", "session_id": "bt2b", "manual": False})
    assert calls[4] == ("cmd", {"cmd": "enter", "session_id": "bt3", "manual": False})
    assert calls[5] == ("audio_start", {"sample_rate": 16000, "language": None, "mode": None, "session_id": "bt4"})
    assert calls[6] == ("audio_end", {"commit": False, "session_id": "bt4"})
