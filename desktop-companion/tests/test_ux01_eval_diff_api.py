"""Tests for UX-01 6-stage AI comparison trace API & live toggle."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.eval_log import EvalTraceLogger
from pockethid_desktop.service_api import SERVICE_TOKEN_HEADER, create_service_app
from pockethid_desktop.shadow_eval import (
    OUTCOME_INSUFFICIENT_EVIDENCE,
    classify_shadow_outcome,
)


def _make_client(tmp_path: Path, base_config: DesktopConfig) -> tuple[TestClient, DesktopCompanionController, dict[str, str]]:
    token = "t" * 64
    base_config.eval_logging_enabled = False
    base_config.inline_voice_punctuation = True
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        config_path=tmp_path / "config.json",
    )
    ctrl.eval_logger = EvalTraceLogger(tmp_path / "eval_traces.jsonl", enabled=False)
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
    return TestClient(app), ctrl, {SERVICE_TOKEN_HEADER: token}


def test_ux01_eval_trace_endpoints_toggle_stages_and_feedback(
    tmp_path: Path, base_config: DesktopConfig, monkeypatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    client, ctrl, headers = _make_client(tmp_path, base_config)

    # Requires token
    assert client.get("/api/eval-traces").status_code == 401

    # Disabled by default -> returns empty honestly
    r0 = client.get("/api/eval-traces", headers=headers)
    assert r0.status_code == 200
    assert r0.json() == {"ok": True, "enabled": False, "items": []}

    # Feedback while disabled -> 409
    r409 = client.post(
        "/api/eval-traces/abc/feedback",
        headers=headers,
        json={"user_status": "accepted"},
    )
    assert r409.status_code == 409

    # Toggle live via /api/settings
    rs = client.post(
        "/api/settings",
        headers=headers,
        json={"eval_logging_enabled": True},
    )
    assert rs.status_code == 200
    assert rs.json()["config"]["eval_logging_enabled"] is True
    assert ctrl.eval_logger.enabled is True

    # Phone dictation records raw_text, after_glossary, and after_punctuation
    ctrl.inject_remote_text("xuống hàng kiểm tra kho", auto_commands=True)
    # Second trace to verify newest-first ordering
    ctrl.inject_remote_text("Tôi cần một chắc list", auto_commands=True)

    r_list = client.get("/api/eval-traces", headers=headers)
    assert r_list.status_code == 200
    data = r_list.json()
    assert data["enabled"] is True
    items = data["items"]
    assert len(items) == 2
    assert "chắc list" in items[0]["raw_text"]
    assert items[0]["after_punctuation"] != ""
    assert "\n" in items[1]["after_punctuation"] or "xuống hàng" in items[1]["after_punctuation"]

    tid_new = items[0]["trace_id"]
    tid_old = items[1]["trace_id"]

    # Unknown trace_id -> 404
    r404 = client.post(
        "/api/eval-traces/missing-id/feedback",
        headers=headers,
        json={"user_status": "accepted"},
    )
    assert r404.status_code == 404

    # Mark wrong_meaning ("Sai nghĩa") and edited ("Sửa lại")
    rf1 = client.post(
        f"/api/eval-traces/{tid_new}/feedback",
        headers=headers,
        json={"user_status": "rejected_undo", "feedback_reason": "wrong_meaning"},
    )
    assert rf1.status_code == 200
    assert rf1.json()["feedback_reason"] == "wrong_meaning"

    rf2 = client.post(
        f"/api/eval-traces/{tid_old}/feedback",
        headers=headers,
        json={"user_status": "edited", "user_edited": "xuống hàng kiểm tra kho"},
    )
    assert rf2.status_code == 200

    refreshed = client.get("/api/eval-traces", headers=headers).json()["items"]
    assert refreshed[0]["user_status"] == "rejected_undo"
    assert refreshed[0]["feedback_reason"] == "wrong_meaning"
    assert refreshed[1]["user_status"] == "edited"
    assert refreshed[1]["user_edited"] == "xuống hàng kiểm tra kho"

    # Backward compatibility with Team 2's shadow_eval classifier
    assert classify_shadow_outcome(refreshed[0]) == OUTCOME_INSUFFICIENT_EVIDENCE

    # Clear ONLY eval traces -> TranscriptHistory remains untouched
    assert len(ctrl.get_recent_transcripts()) == 2
    rd = client.delete("/api/eval-traces", headers=headers)
    assert rd.status_code == 200
    assert client.get("/api/eval-traces", headers=headers).json()["items"] == []
    assert len(ctrl.get_recent_transcripts()) == 2
