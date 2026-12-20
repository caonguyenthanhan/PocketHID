"""Phase 1 regression tests: P0 safety hardening, privacy-safe 4-stage eval log."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.agent_engine import AgentCommandEngine, AgentSafetyLevel
from pockethid_desktop.app import AppState, DesktopCompanionController, PhoneBridgeSession
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.context_glossary import (
    DomainContextWindow,
    strip_deprecated_default_aliases,
)
from pockethid_desktop.eval_log import EvalTraceLogger, classify_app_class
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.tiny_ai_editor import check_ai_edit_reason
from pockethid_desktop.transcript_history import TranscriptHistory
from pockethid_desktop.voice_commands import CommandAction, DictationText, VoiceCommandParser


# ---------------------------------------------------------------------------
# 1. voice_commands: negation, cargo & quote guards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("đừng xuống hàng", "đừng xuống hàng"),
        ("không xuống hàng", "không xuống hàng"),
        ("chớ xuống hàng", "chớ xuống hàng"),
        ("tôi không nói xuống dòng", "tôi không nói xuống dòng"),
        ("không dấu phẩy ở đây", "không dấu phẩy ở đây"),
        ("hôm nay cần xuống hàng ở kho", "hôm nay cần xuống hàng ở kho"),
        ("xuống hàng hóa rất chậm", "xuống hàng hóa rất chậm"),
        ('đừng nói "xuống dòng"', 'đừng nói "xuống dòng"'),
        ("xin chào xuống dòng tạm biệt", "xin chào\nTạm biệt"),
    ],
)
def test_inline_punctuation_guards_negation_cargo_and_quotes(
    raw: str, expected: str
) -> None:
    parser = VoiceCommandParser(enable_commands=True, enable_inline_punctuation=True)
    res = parser.parse(raw)
    assert isinstance(res, DictationText)
    assert res.text == expected


@pytest.mark.parametrize("quoted", ['"dán"', '"hủy"', "“xuống hàng”", "'sao chép'"])
def test_quoted_single_command_phrase_stays_dictation(quoted: str) -> None:
    parser = VoiceCommandParser(enable_commands=True, enable_inline_punctuation=True)
    res = parser.parse(quoted)
    assert isinstance(res, DictationText)


# ---------------------------------------------------------------------------
# 2. agent_engine: no silent chain truncation, negation guard, expanded RED,
#    and Tier-2 LLM always YELLOW
# ---------------------------------------------------------------------------


def test_agent_rejects_chain_over_max_steps_instead_of_truncating() -> None:
    engine = AgentCommandEngine(ai_fallback_enabled=False)
    plan = engine.plan(
        "chọn tất cả rồi sao chép rồi dán rồi xuống hàng rồi xóa từ rồi hoàn tác"
    )
    assert plan.tier == "blocked"
    assert plan.safety == AgentSafetyLevel.RED
    assert plan.steps == ()
    assert "6 bước" in plan.blocked_reason


def test_agent_blocks_expanded_red_patterns_and_negation_never_hits_llm() -> None:
    mock_ai = MagicMock()
    mock_ai.plan_agent_steps.return_value = [{"keys": ["ctrl", "w"], "label": "Đóng tab"}]
    engine = AgentCommandEngine(tiny_ai_editor=mock_ai, ai_fallback_enabled=True)

    for dangerous in ("cmd.exe", "powershell", "taskkill /f", "winget install x", "đăng xuất", "log off"):
        plan = engine.plan(dangerous)
        assert plan.tier == "blocked"
        assert plan.safety == AgentSafetyLevel.RED
        assert plan.steps == ()

    for negated in ("đừng đóng tab", "không chọn tất cả", "chớ xóa từ", "don't close tab"):
        plan = engine.plan(negated)
        assert plan.tier == "unmatched"
        assert plan.steps == ()
    assert mock_ai.plan_agent_steps.call_count == 0


def test_agent_tier2_red_label_is_blocked() -> None:
    mock_ai = MagicMock()
    mock_ai.plan_agent_steps.return_value = [{"keys": ["win", "r"], "label": "Mở powershell"}]
    engine = AgentCommandEngine(tiny_ai_editor=mock_ai, ai_fallback_enabled=True)
    plan = engine.plan("làm giúp tôi thao tác lạ")
    assert plan.tier == "blocked"
    assert plan.safety == AgentSafetyLevel.RED
    assert plan.steps == ()


# ---------------------------------------------------------------------------
# 3. live_typer + app: skip reasons surfaced, focus-lost safe, yellow hwnd bind
# ---------------------------------------------------------------------------


def test_live_typer_focus_lost_and_controller_skip_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {"hwnd": 100}
    typer = InPlaceLiveTyper(get_hwnd=lambda: state["hwnd"])
    assert typer.plan_partial("xin chào", hwnd=100) == (0, "xin chào")
    state["hwnd"] = 0  # lost focus / lock screen
    assert typer.plan_commit("xin chào bạn") == (0, "")
    assert typer.last_commit_skipped_reason == "window_switched"

    clips: list[str] = []
    injector = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=DesktopConfig(live_type_enabled=True, append_trailing_space=False),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
        transcript_history=TranscriptHistory(history_path=tmp_path / "hist.json"),
    )
    ctrl.set_unfocused_dictation_callback(clips.append)
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    assert ctrl.live_typer.plan_partial("xin chào", hwnd=111) == (0, "xin chào")
    # Simulate foreground switched before final commit
    monkeypatch.setattr(ctrl.live_typer, "_get_hwnd", lambda: 222)
    res = ctrl.inject_remote_text("xin chào bạn")
    assert res["saved_fallback"] is True
    assert res["skip_reason"] == "window_switched"
    assert injector.texts == []
    assert clips == ["xin chào bạn"]


def test_yellow_confirm_binds_plan_id_hwnd_and_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cur_hwnd = {"v": 501}
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: cur_hwnd["v"])
    injector = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=DesktopConfig(mic_source="pc"),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
    )

    res = ctrl.execute_agent_utterance("đóng ứng dụng", source="phone")
    assert res["action"] == "agent_confirm"
    pid = res["plan_id"]
    assert pid

    # Missing source must not execute (P0-02)
    no_src = ctrl.confirm_pending_agent_action(plan_id=pid)
    assert no_src["action"] == "agent_confirm_rejected"
    assert no_src["reason"] == "missing_source"
    assert injector.hotkeys == []

    # Mismatched plan_id must not execute
    bad = ctrl.confirm_pending_agent_action(plan_id="wrongid", source="phone")
    assert bad["action"] == "agent_confirm_mismatch"
    assert injector.hotkeys == []

    # Window switch must abort confirmation without firing Alt+F4
    cur_hwnd["v"] = 999
    aborted = ctrl.confirm_pending_agent_action(plan_id=pid, source="phone")
    assert aborted["action"] == "agent_confirm_aborted"
    assert aborted["reason"] == "window_switched"
    assert injector.hotkeys == []

    # Same hwnd + matching plan_id + matching source executes cleanly
    res2 = ctrl.execute_agent_utterance("đóng ứng dụng", source="pc")
    ok = ctrl.confirm_pending_agent_action(plan_id=res2["plan_id"], source="pc")
    assert ok["action"] == "agent_executed"
    assert injector.hotkeys == [("alt", "f4")]


def test_phone_agent_does_not_clobber_active_pc_recording_and_start_agent_queue() -> None:
    rec = FakeAudioRecorder()
    ctrl = DesktopCompanionController(
        config=DesktopConfig(mic_source="pc"),
        recorder=rec,
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    assert ctrl.start_recording() == AppState.RECORDING.value
    ctrl.execute_agent_utterance("control c", source="phone")
    assert ctrl.state == AppState.RECORDING

    sess = PhoneBridgeSession()
    sess.register(device_name="Phone", transport="lan")
    sess.enqueue_command("start_agent")
    assert sess.poll(timeout_s=0.1) == "start_agent"


def test_stale_capture_mode_resets_on_idle_and_unregister() -> None:
    ctrl = DesktopCompanionController(
        config=DesktopConfig(mic_source="auto"),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    ctrl.register_phone(device_name="Phone", transport="lan")
    with ctrl._lock:
        ctrl._capture_mode = "agent"
        ctrl._active_capture_source = "phone"
        ctrl._state = AppState.RECORDING
    ctrl.update_phone_status(state="idle")
    assert ctrl.get_status()["capture_mode"] == "dictation"

    with ctrl._lock:
        ctrl._capture_mode = "agent"
        ctrl._active_capture_source = "phone"
        ctrl._state = AppState.RECORDING
    ctrl.unregister_phone(transport="lan")
    assert ctrl.get_status()["capture_mode"] == "dictation"


# ---------------------------------------------------------------------------
# 4. context_glossary, tiny_ai_editor & opt-in eval_log
# ---------------------------------------------------------------------------


def test_domain_context_window_long_title_keeps_tail_and_nfc_migration() -> None:
    long_title = "PocketHID - Antigravity IDE - " + "A" * 50
    win = DomainContextWindow(enabled=True)
    win.record_utterance("Câu kiểm thử dài", active_window=long_title)
    hint = win.build_prompt_hint(window_title=long_title, keywords=["PocketHID"])
    assert "Mạch câu trước: Câu kiểm thử dài" in hint

    cleaned, removed = strip_deprecated_default_aliases({"a\u0301p": "app", "áp": "áp suất"})
    assert removed == ["áp"]
    assert cleaned == {"áp": "áp suất"}


def test_tiny_ai_rejects_negation_drop_number_change_and_en_leak() -> None:
    orig_neg = "Đừng gửi tin nhắn này cho sếp ngay lúc này nhé."
    assert check_ai_edit_reason(orig_neg, "Gửi tin nhắn này cho sếp ngay lúc này nhé.") == (
        None,
        "negation_changed",
    )
    orig_num = "Rơ le bảo vệ mất áp thanh cái 220kV lúc 14h."
    assert check_ai_edit_reason(orig_num, "Rơ le bảo vệ mất áp thanh cái 110kV lúc 15h.") == (
        None,
        "number_changed",
    )
    orig_leak = "Tôi cần kiểm tra tại sao hệ thống bị lỗi ngay bước này."
    assert check_ai_edit_reason(
        orig_leak, "Current context: PocketHID IDE | Keywords: Python, Kotlin"
    ) == (None, "context_leak")


def test_eval_logger_opt_in_coarse_domains_ttl_and_clear(tmp_path: Path) -> None:
    assert classify_app_class("PSCAD - Power System") == "electrical"
    assert classify_app_class("CapCut Video") == "video"
    assert classify_app_class("Jira - QA Testing") == "qa"
    assert classify_app_class("Android Studio - PocketHID") == "dev"
    assert classify_app_class("Zalo") == "work_chat"
    assert classify_app_class("ChatGPT - Brave") == "general"

    eval_path = tmp_path / "eval_traces.jsonl"
    logger_off = EvalTraceLogger(log_path=eval_path, enabled=False)
    assert (
        logger_off.record(
            source="pc",
            capture_mode="dictation",
            window_title="Zalo",
            decision="text",
            raw_text="secret",
        )
        is None
    )
    assert not eval_path.exists()

    logger_on = EvalTraceLogger(log_path=eval_path, enabled=True, ttl_days=7, max_entries=2)
    now = int(time.time())
    logger_on.record(
        source="pc",
        capture_mode="dictation",
        window_title="PSCAD - 220kV",
        decision="text",
        raw_text="old",
        timestamp=now - 10 * 86400,
    )
    logger_on.record(
        source="phone",
        capture_mode="dictation",
        window_title="ChatGPT - Browser",
        decision="text",
        raw_text="chắc list",
        after_glossary="chắc list",
        final_text="chắc list",
        timestamp=now,
    )
    entries = logger_on.list_entries(now_ts=now)
    assert len(entries) == 1
    assert entries[0]["app_class"] == "general"
    assert entries[0]["raw_text"] == "chắc list"

    ctrl = DesktopCompanionController(
        config=DesktopConfig(eval_logging_enabled=True),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        transcript_history=TranscriptHistory(history_path=tmp_path / "h.json"),
    )
    ctrl.eval_logger = logger_on
    ctrl.context_window.record_utterance("ngữ cảnh cũ", active_window="Zalo")
    ctrl.clear_recent_transcripts()
    assert not eval_path.exists()
    assert ctrl.context_window.snapshot()["recent_sentences"] == []
