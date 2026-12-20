"""Regression tests for RC2 corrective fixes (P0-01, P0-02, P1 UX-01)."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.error
import urllib.request

from fastapi.testclient import TestClient
import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.eval_log import EvalTraceLogger
from pockethid_desktop.lan_server import DesktopLanServer
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.service_api import SERVICE_TOKEN_HEADER, create_service_app
from pockethid_desktop.tiny_ai_editor import TinyAiEditor


def _make_ctrl(
    base_config: DesktopConfig,
    token_box: list[int],
    clock_box: list[float],
    *,
    live_type: bool = True,
) -> tuple[DesktopCompanionController, FakeTextInjector]:
    base_config.live_type_enabled = live_type
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
        clock=lambda: clock_box[0],
    )
    ctrl.live_typer = InPlaceLiveTyper(
        get_focus_token=lambda: tuple(token_box),  # type: ignore[return-value]
        max_backspaces=120,
    )
    return ctrl, inj


def test_p0_01_live_type_latches_across_multiple_partials_and_final(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    # Start session on window A and type partial #1
    ctrl.update_phone_status("listening", partial_text="Xin chào")
    assert inj.texts == ["Xin chào"]

    # Switch to window B -> partial #2, partial #3, and final MUST ALL be blocked
    tok[:] = [200, 201, 201, 300]
    ctrl.update_phone_status("listening", partial_text="Xin chào bạn")
    ctrl.update_phone_status("listening", partial_text="Xin chào bạn khỏe không")
    res = ctrl.inject_remote_text("Xin chào bạn khỏe không ạ")
    assert res.get("saved_fallback") is True
    assert res.get("skip_reason") == "window_switched"
    # Zero injections into window B!
    assert inj.texts == ["Xin chào"]
    assert ctrl.get_latest_transcript_text().strip() == "Xin chào bạn khỏe không ạ"

    # Brand-new valid session on window B works normally
    ctrl.update_phone_status("listening", partial_text="Câu mới")
    res2 = ctrl.inject_remote_text("Câu mới trên B")
    assert res2.get("saved_fallback") is None
    assert "Câu mới" in inj.texts[-2]


def test_p0_01_child_field_switch_and_focus_loss_block_entire_session(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    # Child input field switched inside same top-level window
    ctrl.update_phone_status("listening", partial_text="Mục một")
    tok[1] = 102
    ctrl.update_phone_status("listening", partial_text="Mục một hai")
    r1 = ctrl.inject_remote_text("Mục một hai ba")
    assert r1.get("saved_fallback") is True
    assert r1.get("skip_reason") == "focus_changed"
    assert inj.texts == ["Mục một"]

    # Focus lost (focus_hwnd -> 0) inside same top-level window
    tok[:] = [100, 101, 101, 200]
    ctrl.update_phone_status("listening", partial_text="Mục hai")
    tok[1] = 0
    r2 = ctrl.inject_remote_text("Mục hai ba")
    assert r2.get("saved_fallback") is True
    assert r2.get("skip_reason") == "focus_changed"
    assert inj.texts == ["Mục một", "Mục hai"]


@pytest.mark.parametrize("delay_s", [2.0, 5.0, 6.0, 30.0])
def test_p0_01_late_final_after_idle_blocked_at_all_delays(
    delay_s: float,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    ctrl.update_phone_status("listening", partial_text="Đoạn dài")
    ctrl.update_phone_status("idle")
    tok[:] = [999, 998, 998, 100]
    now[0] += delay_s
    res = ctrl.inject_remote_text("Đoạn dài đến muộn")
    assert res.get("saved_fallback") is True
    assert res.get("skip_reason") == "window_switched"
    assert inj.texts == ["Đoạn dài"]
    assert ctrl.get_latest_transcript_text().strip() == "Đoạn dài đến muộn"


def test_p0_01_live_type_off_still_binds_and_blocks_switched_window(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=False)

    ctrl.update_phone_status("listening", partial_text="")
    tok[:] = [200, 201, 201, 300]
    res = ctrl.inject_remote_text("Không được gõ sang cửa sổ B")
    assert res.get("saved_fallback") is True
    assert res.get("skip_reason") == "window_switched"
    assert inj.texts == []
    assert ctrl.get_latest_transcript_text().strip() == "Không được gõ sang cửa sổ B"


def test_p0_02_confirm_agent_requires_source_across_controller_service_and_lan(
    tmp_path: Path, base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 777)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: (777, 778, 778, 10))
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
    )

    plan = ctrl.execute_agent_utterance("đóng cửa sổ", source="phone")
    pid = plan["plan_id"]
    # Missing / empty / wrong source rejected; plan remains active
    assert ctrl.confirm_pending_agent_action(plan_id=pid)["reason"] == "missing_source"
    assert ctrl.confirm_pending_agent_action(plan_id=pid, source="  ")["reason"] == "missing_source"
    assert ctrl.confirm_pending_agent_action(plan_id=pid, source="pc")["reason"] == "source_mismatch"
    assert inj.hotkeys == []

    # Service API rejects missing/empty source with HTTP 400
    tok = "m" * 64
    app = create_service_app(
        controller=ctrl,
        service_token=tok,
        config_path=tmp_path / "config.json",
        log_path=tmp_path / "desktop.log",
        stats_export_path=tmp_path / "stats.csv",
        list_audio_devices_fn=lambda: [],
        startup_get_fn=lambda: False,
        startup_set_fn=lambda _v: True,
    )
    client = TestClient(app)
    hdr = {SERVICE_TOKEN_HEADER: tok}
    assert client.post("/api/action/confirm-agent", headers=hdr, json={"plan_id": pid}).status_code == 400
    assert client.post("/api/action/confirm-agent", headers=hdr, json={"plan_id": pid, "source": ""}).status_code == 400
    assert inj.hotkeys == []

    # LAN bridge rejects missing source with HTTP 400
    lan_tok = "n" * 32
    lan = DesktopLanServer(host="127.0.0.1", port=0, token=lan_tok, target=ctrl)
    lan.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{lan.port}/agent/confirm",
            data=json.dumps({"plan_id": pid}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-PocketHID-Token": lan_tok,
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=3)
        assert exc_info.value.code == 400
        assert inj.hotkeys == []

        # Valid plan_id + matching source over LAN executes cleanly once
        ok_req = urllib.request.Request(
            f"http://127.0.0.1:{lan.port}/agent/confirm",
            data=json.dumps({"plan_id": pid, "source": "phone"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-PocketHID-Token": lan_tok,
            },
            method="POST",
        )
        with urllib.request.urlopen(ok_req, timeout=3) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200 and body["action"] == "agent_executed"
        assert inj.hotkeys == [("alt", "f4")]
    finally:
        lan.stop()


def test_p1_stale_reject_reason_cleared_and_ux01_no_inference(
    tmp_path: Path, base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: tok[0])
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: tuple(tok))

    editor = TinyAiEditor()
    editor.last_reject_reason = "negation_dropped"
    # Calling edit() in mode="off" MUST reset last_reject_reason immediately
    assert editor.edit("Xin chào mọi người nha", mode="off") == "Xin chào mọi người nha"
    assert editor.last_reject_reason == ""

    # Controller with stale reject reason + tiny_ai_mode="off" must NOT leak it to eval log
    editor.last_reject_reason = "stale_reason_from_prev_turn"
    base_config.tiny_ai_mode = "off"
    base_config.eval_logging_enabled = True
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        tiny_ai_editor=editor,
    )
    ctrl.eval_logger = EvalTraceLogger(tmp_path / "eval.jsonl", enabled=True)
    ctrl.inject_remote_text("Một câu bình thường")
    traces = ctrl.list_eval_traces()
    assert len(traces) == 1
    assert traces[0]["tiny_ai_reject_reason"] == ""
    assert editor.last_reject_reason == ""

    # UX-01 component contract: never fall back to after_glossary or default empty decision to "Đã chèn"
    diff_src = (
        Path(__file__).resolve().parents[1]
        / "web"
        / "src"
        / "components"
        / "tabs"
        / "AiDiffView.tsx"
    ).read_text(encoding="utf-8")
    assert "const beforeAiText = hasPunctSnapshot ? punctOut : '';" in diff_src
    assert "label: 'Chưa xác định'" in diff_src
