"""P0 safety tests for integrated RC: fail-closed Agent confirmation, defaults, and clipboard."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.service_api import SERVICE_TOKEN_HEADER, create_service_app


def _make_ctrl(base_config: DesktopConfig) -> tuple[DesktopCompanionController, FakeTextInjector]:
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
    )
    return ctrl, inj


def test_p0_safe_defaults_are_all_off() -> None:
    cfg = DesktopConfig()
    assert cfg.tiny_ai_mode == "off"
    assert cfg.agent_ai_fallback is False
    assert cfg.eval_logging_enabled is False


def test_p0_confirm_agent_fails_closed_on_id_source_hwnd_and_focus(
    base_config: DesktopConfig,
    monkeypatch,
) -> None:
    tok = [100, 101, 101, 200]
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: tok[0])
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: tuple(tok))

    ctrl, inj = _make_ctrl(base_config)

    # 1. Missing / empty / stale plan_id -> rejected without firing or clearing valid plan
    r1 = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    assert r1["action"] == "agent_confirm"
    pid = r1["plan_id"]
    assert ctrl.confirm_pending_agent_action()["reason"] == "missing_plan_id"
    assert ctrl.confirm_pending_agent_action(plan_id="   ", source="pc")["reason"] == "missing_plan_id"
    assert ctrl.confirm_pending_agent_action(plan_id=pid)["reason"] == "missing_source"
    assert ctrl.confirm_pending_agent_action(plan_id="stale123", source="pc")["reason"] == "plan_id_mismatch"
    assert ctrl.confirm_pending_agent_action(plan_id=pid, source="phone")["reason"] == "source_mismatch"
    assert inj.hotkeys == []

    # 2. Exact plan_id + source + matching token -> executes
    ok = ctrl.confirm_pending_agent_action(plan_id=pid, source="pc")
    assert ok["action"] == "agent_executed"
    assert inj.hotkeys == [("alt", "f4")]

    # 3. Unknown target hwnd (0) -> aborts fail-closed
    tok[:] = [0, 0, 0, 0]
    r2 = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    ab_unk = ctrl.confirm_pending_agent_action(plan_id=r2["plan_id"], source="pc")
    assert ab_unk == {"action": "agent_confirm_aborted", "reason": "target_unknown"}
    assert inj.hotkeys == [("alt", "f4")]

    # 4. Switched top-level window -> aborts
    tok[:] = [100, 101, 101, 200]
    r3 = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    tok[0] = 200
    ab_win = ctrl.confirm_pending_agent_action(plan_id=r3["plan_id"], source="pc")
    assert ab_win == {"action": "agent_confirm_aborted", "reason": "window_switched"}
    assert inj.hotkeys == [("alt", "f4")]

    # 5. Switched child input field inside SAME top-level window -> aborts
    tok[:] = [100, 101, 101, 200]
    r4 = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    tok[1] = 202
    ab_fld = ctrl.confirm_pending_agent_action(plan_id=r4["plan_id"], source="pc")
    assert ab_fld == {"action": "agent_confirm_aborted", "reason": "focus_changed"}
    assert inj.hotkeys == [("alt", "f4")]

    # 6. Moved caret vertically inside SAME control -> aborts
    tok[:] = [100, 101, 101, 200]
    r5 = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    tok[3] = 224
    ab_line = ctrl.confirm_pending_agent_action(plan_id=r5["plan_id"], source="pc")
    assert ab_line == {"action": "agent_confirm_aborted", "reason": "focus_changed"}
    assert inj.hotkeys == [("alt", "f4")]


def test_p0_service_confirm_endpoint_rejects_missing_or_invalid_body(
    tmp_path: Path,
    base_config: DesktopConfig,
    monkeypatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 555)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: (555, 556, 556, 10))
    ctrl, inj = _make_ctrl(base_config)
    token = "k" * 64
    app = create_service_app(
        controller=ctrl,
        service_token=token,
        config_path=tmp_path / "config.json",
        log_path=tmp_path / "desktop.log",
        stats_export_path=tmp_path / "stats.csv",
        list_audio_devices_fn=lambda: [],
        startup_get_fn=lambda: False,
        startup_set_fn=lambda _v: True,
    )
    client = TestClient(app)
    headers = {SERVICE_TOKEN_HEADER: token}
    plan = ctrl.execute_agent_utterance("đóng cửa sổ", source="pc")
    pid = plan["plan_id"]

    assert client.post("/api/action/confirm-agent", headers=headers).status_code == 400
    assert client.post("/api/action/confirm-agent", headers=headers, json={}).status_code == 400
    assert client.post("/api/action/confirm-agent", headers=headers, json={"plan_id": "  "}).status_code == 400
    assert client.post("/api/action/confirm-agent", headers=headers, content=b"{bad").status_code == 400
    assert inj.hotkeys == []

    ok = client.post(
        "/api/action/confirm-agent",
        headers=headers,
        json={"plan_id": pid, "source": "pc"},
    )
    assert ok.status_code == 200
    assert ok.json()["action"] == "agent_executed"
    assert inj.hotkeys == [("alt", "f4")]


def test_p0_main_and_tray_never_auto_overwrite_clipboard() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "pockethid_desktop"
    main_src = (root / "__main__.py").read_text(encoding="utf-8")
    tray_src = (root / "ui_tray.py").read_text(encoding="utf-8")
    assert "set_unfocused_dictation_callback(copy_text_to_clipboard)" not in main_src
    assert "def _handle_unfocused_dictation(self, text: str) -> None:\n        # P0:" in tray_src
    fn_block = tray_src.split("def _handle_unfocused_dictation", 1)[1].split("\n    def ", 1)[0]
    assert "copy_to_clipboard" not in fn_block
