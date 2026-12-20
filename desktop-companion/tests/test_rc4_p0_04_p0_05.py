"""RC4 regression suite covering Manager 01 P0-04 and P0-05 requirements."""

from __future__ import annotations

import json
from typing import Any
import urllib.error
import urllib.request

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.iphone_pwa import render_iphone_pwa_html
from pockethid_desktop.lan_server import DesktopLanServer
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.voice_commands import VoiceCommand


def _make_ctrl(
    base_config: DesktopConfig,
    tok: list[int],
    now: list[float],
    *,
    live_type: bool = True,
) -> tuple[DesktopCompanionController, FakeTextInjector]:
    base_config.live_type_enabled = live_type
    base_config.audio_duck_mode = "off"
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
        clock=lambda: now[0],
    )
    ctrl.live_typer = InPlaceLiveTyper(
        get_focus_token=lambda: tuple(tok),  # type: ignore[return-value]
        max_backspaces=120,
    )
    return ctrl, inj


# ---------------------------------------------------------------------------
# Regression #1 & #2: PWA typing isolation (partial -> final, final -> late partial)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("live_type", [True, False])
def test_rc4_reg1_pwa_partial_then_manual_final_never_records_or_doubles(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    r_p = ctrl.update_phone_status(
        "listening", partial_text="Bản nháp PWA", source="pwa_typing"
    )
    assert r_p["isolated_pwa_typing"] is True
    assert ctrl.state == AppState.IDLE
    assert inj.texts == []
    assert inj.commands == []
    assert ctrl.live_typer.has_active_text is False

    r_f = ctrl.inject_remote_text("Bản nháp PWA hoàn chỉnh", manual=True)
    assert r_f["action"] == "text"
    assert ctrl.state == AppState.IDLE
    assert len(inj.texts) == 1
    assert inj.texts[0].strip() == "Bản nháp PWA hoàn chỉnh"


@pytest.mark.parametrize("live_type", [True, False])
def test_rc4_reg2_pwa_manual_final_then_late_partial_stays_idle_with_zero_keys(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    res = ctrl.inject_remote_text("Gửi tay xong", manual=True)
    assert res["action"] == "text"
    assert ctrl.state == AppState.IDLE
    snap_texts = list(inj.texts)

    # Delayed partial from PWA arrives AFTER manual final
    r_late = ctrl.update_phone_status(
        "listening", partial_text="Gửi tay", source="pwa_typing"
    )
    assert r_late["isolated_pwa_typing"] is True
    assert ctrl.state == AppState.IDLE
    assert inj.texts == snap_texts
    assert inj.commands == []
    assert ctrl.live_typer.has_active_text is False


# ---------------------------------------------------------------------------
# Regression #3, #4, #5: Android B recording while PWA drafts / clears / submits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("live_type", [True, False])
def test_rc4_reg3_4_5_android_b_survives_pwa_draft_and_clear_and_completes(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)

    # Android B starts recording
    ctrl.update_phone_status(
        "listening",
        partial_text="Đoạn Android B" if live_type else "",
        session_id="and-b",
    )
    assert ctrl.state == AppState.RECORDING
    texts_after_b_partial = list(inj.texts)
    cmds_after_b_partial = list(inj.commands)

    # Reg #3: PWA types a draft while Android B is recording
    r_draft = ctrl.update_phone_status(
        "listening", partial_text="Nháp từ iPhone", source="pwa_typing"
    )
    assert r_draft["isolated_pwa_typing"] is True
    assert ctrl.state == AppState.RECORDING
    assert ctrl._active_session_id == "and-b"
    assert inj.texts == texts_after_b_partial
    assert inj.commands == cmds_after_b_partial
    if live_type:
        assert ctrl.live_typer.active_text == "Đoạn Android B"

    # Reg #4: PWA user clicks Clear/Cancel while Android B is recording
    r_clear = ctrl.update_phone_status(
        "idle", partial_text="", source="pwa_typing"
    )
    assert r_clear["isolated_pwa_typing"] is True
    assert ctrl.state == AppState.RECORDING
    assert ctrl._active_session_id == "and-b"
    assert inj.texts == texts_after_b_partial
    assert inj.commands == cmds_after_b_partial
    if live_type:
        assert ctrl.live_typer.active_text == "Đoạn Android B"

    # Manual PWA Agent command during B recording must NOT clobber B's RECORDING state
    r_agent = ctrl.execute_agent_utterance("control c", source="phone", manual=True)
    assert r_agent["action"] == "agent_executed"
    assert ctrl.state == AppState.RECORDING
    assert ctrl._active_session_id == "and-b"

    # Reg #5: Android B finishes accurately
    r_final_b = ctrl.inject_remote_text("Đoạn Android B đầy đủ", session_id="and-b")
    assert r_final_b["action"] == "text"
    assert ctrl.state == AppState.IDLE
    assert "đầy đủ" in "".join(inj.texts)


# ---------------------------------------------------------------------------
# Regression #6: A idle -> B recording -> final A (tagged AND missing session_id)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("live_type", [True, False])
def test_rc4_reg6_a_idle_b_recording_final_a_tagged_and_untagged(
    live_type: bool,
    base_config: DesktopConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]

    # Case 6a: Tagged A idle -> Tagged B recording -> final A(sA) rejected, B succeeds
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=live_type)
    ctrl.update_phone_status("listening", partial_text="A1" if live_type else "", session_id="sA")
    ctrl.update_phone_status("idle", session_id="sA")
    ctrl.update_phone_status("listening", partial_text="B1" if live_type else "", session_id="sB")
    snap = list(inj.texts)
    r_a = ctrl.inject_remote_text("Final A", session_id="sA")
    assert r_a["action"] == "stale_ignored"
    assert r_a["reason"] == "session_canceled"
    assert inj.texts == snap
    assert ctrl.state == AppState.RECORDING
    assert ctrl.inject_remote_text("Final B", session_id="sB")["action"] == "text"
    assert ctrl.state == AppState.IDLE

    # Case 6b: Untagged A idle -> Tagged B recording -> untagged final A rejected, B succeeds
    ctrl2, inj2 = _make_ctrl(base_config, tok, now, live_type=live_type)
    ctrl2.update_phone_status("listening", partial_text="A2" if live_type else "")
    ctrl2.update_phone_status("idle")
    ctrl2.update_phone_status("listening", partial_text="B2" if live_type else "", session_id="sB2")
    snap2 = list(inj2.texts)
    r_a2 = ctrl2.inject_remote_text("Untagged A late")
    assert r_a2["action"] == "stale_ignored"
    assert r_a2["reason"] == "missing_session_id"
    assert inj2.texts == snap2
    assert ctrl2.state == AppState.RECORDING
    assert ctrl2.inject_remote_text("Final B2", session_id="sB2")["action"] == "text"
    assert ctrl2.state == AppState.IDLE

    # Case 6c: Untagged A idle -> Untagged B recording -> untagged final fails safe (ambiguous)
    ctrl3, inj3 = _make_ctrl(base_config, tok, now, live_type=live_type)
    ctrl3.update_phone_status("listening", partial_text="A3" if live_type else "")
    ctrl3.update_phone_status("idle")
    ctrl3.update_phone_status("listening", partial_text="B3" if live_type else "")
    snap3 = list(inj3.texts)
    r_ambig = ctrl3.inject_remote_text("Không biết của A hay B")
    assert r_ambig["action"] == "stale_ignored"
    assert r_ambig["reason"] == "ambiguous_session"
    r_ambig_cmd = ctrl3.inject_remote_text("xuống dòng")
    assert r_ambig_cmd["action"] == "stale_ignored"
    assert r_ambig_cmd["reason"] == "ambiguous_session"
    assert inj3.texts == snap3
    assert inj3.commands == []
    assert ctrl3.state == AppState.RECORDING
    # A subsequent clean cancel clears ambiguity
    ctrl3.cancel_recording()
    assert ctrl3.state == AppState.IDLE


# ---------------------------------------------------------------------------
# Regression #7: Unregistered session_id rejected when Desktop is IDLE
# ---------------------------------------------------------------------------


def test_rc4_reg7_unregistered_session_id_rejected_when_idle(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)
    assert ctrl.state == AppState.IDLE

    r_txt = ctrl.inject_remote_text("Văn bản lạ", session_id="ghost-999")
    assert r_txt["action"] == "stale_ignored"
    assert r_txt["reason"] == "unregistered_session"

    r_cmd = ctrl.inject_remote_text("xuống dòng", session_id="ghost-999")
    assert r_cmd["action"] == "stale_ignored"
    assert r_cmd["reason"] == "unregistered_session"

    r_named = ctrl.inject_remote_command("enter", session_id="ghost-999")
    assert r_named["action"] == "stale_ignored"
    assert r_named["reason"] == "unregistered_session"

    r_agent = ctrl.execute_agent_utterance("control c", source="phone", session_id="ghost-999")
    assert r_agent["action"] == "stale_ignored"
    assert r_agent["reason"] == "unregistered_session"

    for st in ("processing", "error", "idle"):
        r_st = ctrl.update_phone_status(st, session_id="ghost-999")
        assert r_st.get("stale_session") is True
        assert r_st.get("reason") == "unregistered_session"

    assert inj.texts == []
    assert inj.commands == []
    assert inj.hotkeys == []
    assert ctrl.state == AppState.IDLE


# ---------------------------------------------------------------------------
# Regression #8: Re-check P0-01..P0-03 end-to-end & PWA wire contract
# ---------------------------------------------------------------------------


def test_rc4_reg8_p0_01_02_03_and_pwa_wire_contract(
    base_config: DesktopConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    tok = [100, 101, 101, 200]
    now = [1000.0]
    ctrl, inj = _make_ctrl(base_config, tok, now, live_type=True)

    # PWA HTML contract: BOTH partial and clear carry source: "pwa_typing", manual sends carry manual: true
    html = render_iphone_pwa_html(pc_name="DEMO", version="3.1.3-rc.4").decode("utf-8")
    assert 'if (mode !== "dictation" || isSending) return;' in html
    assert '{ state: "listening", partial_text: text, source: "pwa_typing" }' in html
    assert '{ state: "idle", partial_text: "", source: "pwa_typing" }' in html
    assert '{ text: sentText, auto_commands: true, manual: true }' in html
    assert '{ text: sentText, manual: true }' in html

    # P0-01 + P0-03 combined over LAN: window switch blocks both dictation and CommandAction
    lan_tok = "k" * 32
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

        assert _post("/phone/status", {"state": "listening", "partial_text": "Xin chào", "session_id": "lan1"})[0] == 200
        tok[:] = [200, 201, 201, 300]
        c1, b1 = _post("/inject/text", {"text": "xuống dòng", "session_id": "lan1"})
        assert c1 == 200 and b1["action"] == "command_skipped" and b1["reason"] == "window_switched"
        assert inj.commands == []

        # P0-02: yellow confirm requires matching source + plan_id
        assert _post("/phone/status", {"state": "listening", "session_id": "lan2"})[0] == 200
        _, plan = _post("/agent/execute", {"text": "đóng cửa sổ", "session_id": "lan2"})
        assert plan["action"] == "agent_confirm"
        c_bad, _ = _post("/agent/confirm", {"plan_id": plan["plan_id"]})
        assert c_bad == 400
        c_ok, b_ok = _post("/agent/confirm", {"plan_id": plan["plan_id"], "source": "phone"})
        assert c_ok == 200 and b_ok["action"] == "agent_executed"
        assert inj.hotkeys == [("alt", "f4")]
