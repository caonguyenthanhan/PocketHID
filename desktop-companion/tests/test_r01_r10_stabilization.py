"""Regression tests for Release Stabilization R01-R10 (release/v3.1.3-v2.4.4)."""

from __future__ import annotations

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import (
    AppState,
    ControllerEvent,
    DesktopCompanionController,
)
from pockethid_desktop.config import (
    CURRENT_GLOSSARY_MIGRATION_VERSION,
    DesktopConfig,
)
from pockethid_desktop.live_typer import InPlaceLiveTyper


def test_r02_r03_merge_glossary_sync_equal_ts_never_falsely_in_sync(
    base_config: DesktopConfig,
) -> None:
    controller = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    controller.set_glossary_settings(
        glossary_enabled=True,
        domain_context_enabled=True,
        user_keywords=["PSCAD"],
        user_aliases={"azern": "Agent"},
        updated_at=200,
        persist=False,
        push_remote=False,
    )

    # Identical content, timestamp, and migration_version -> truly in_sync
    res_same = controller.merge_glossary_sync(
        {
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["PSCAD"],
            "user_aliases": {"azern": "Agent"},
            "updated_at": 200,
            "migration_version": CURRENT_GLOSSARY_MIGRATION_VERSION,
        },
        persist=False,
    )
    assert res_same["action"] == "in_sync"

    # Equal timestamp, same migration_version, DIFFERENT content -> needs_sync (never in_sync)
    res_diff = controller.merge_glossary_sync(
        {
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["PSCAD", "ETAP"],
            "user_aliases": {"azern": "Agent"},
            "updated_at": 200,
            "migration_version": CURRENT_GLOSSARY_MIGRATION_VERSION,
        },
        persist=False,
    )
    assert res_diff["action"] == "needs_sync"

    # Equal timestamp, legacy unmigrated payload containing deprecated default alias -> migrated + ts bump
    res_mig = controller.merge_glossary_sync(
        {
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["PSCAD"],
            "user_aliases": {"áp": "app", "azern": "Agent"},
            "updated_at": 200,
            "migration_version": 0,
        },
        persist=False,
    )
    assert res_mig["action"] == "migrated"
    assert res_mig["glossary"]["updated_at"] == 201
    assert "áp" not in res_mig["glossary"]["user_aliases"]
    assert res_mig["glossary"]["user_aliases"]["azern"] == "Agent"

    # Deliberate user override on already-migrated peer is preserved and never wiped
    res_override = controller.merge_glossary_sync(
        {
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["PSCAD"],
            "user_aliases": {"áp": "app", "azern": "Agent"},
            "updated_at": 205,
            "migration_version": CURRENT_GLOSSARY_MIGRATION_VERSION,
        },
        persist=False,
    )
    assert res_override["action"] == "updated"
    assert res_override["glossary"]["user_aliases"]["áp"] == "app"


def test_r05_live_typer_detects_child_focus_and_caret_line_drift() -> None:
    token = [100, 101, 101, 200]
    typer = InPlaceLiveTyper(get_focus_token=lambda: tuple(token), max_backspaces=120)

    bs1, ins1 = typer.plan_partial("Xin chào")
    assert (bs1, ins1) == (0, "Xin chào")

    # Same top-level HWND (100), switched child input field (101 -> 202)
    token[1] = 202
    bs2, ins2 = typer.plan_commit("Xin chào mọi người")
    assert (bs2, ins2) == (0, "")
    assert typer.last_commit_skipped_reason == "focus_changed"

    # Same top-level HWND and caret HWND, caret jumped vertically to a different line (200 -> 224)
    token[:] = [100, 101, 101, 200]
    bs3, ins3 = typer.plan_partial("Đoạn một")
    assert (bs3, ins3) == (0, "Đoạn một")
    token[3] = 224
    bs4, ins4 = typer.plan_commit("Đoạn một hoàn chỉnh")
    assert (bs4, ins4) == (0, "")
    assert typer.last_commit_skipped_reason == "focus_changed"

    # Top-level window switched -> window_switched
    token[:] = [100, 101, 101, 200]
    typer.plan_partial("Hello")
    token[:] = [999, 1000, 1000, 200]
    bs5, ins5 = typer.plan_commit("Hello world")
    assert (bs5, ins5) == (0, "")
    assert typer.last_commit_skipped_reason == "window_switched"


def test_r04_r07_safe_inject_skip_stale_guard_and_cancel_cleanup(
    base_config: DesktopConfig,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "pockethid_desktop.app.is_non_text_shell_window",
        lambda: False,
    )
    now = [1000.0]
    token = [500, 501, 501, 100]
    injector = FakeTextInjector()
    fallback_texts: list[str] = []
    controller = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
        clock=lambda: now[0],
    )
    controller.set_unfocused_dictation_callback(fallback_texts.append)
    controller.config.live_type_enabled = True
    controller.live_typer = InPlaceLiveTyper(
        get_focus_token=lambda: tuple(token),
        max_backspaces=10,
    )

    # Simulate early phone idle leaving stale partial guard snapshot (4-tuple focus token)
    controller._stale_partial_guard = ("một hai ba bốn năm", (500, 501, 501, 100), now[0])
    # Window switched before final commit arrives -> skip & fallback copy, zero duplicate inject
    token[0] = 600
    injected = controller._safe_inject_dictation(
        "một hai ba bốn năm sáu",
        source="phone",
        window_title="Test",
        use_live_typer=True,
    )
    assert injected is False
    assert controller._last_inject_skip_reason == "window_switched"
    assert fallback_texts == ["một hai ba bốn năm sáu"]
    assert injector.texts == []

    # Same window, active partial diff > max_backspaces -> skip safely without duplicate
    token[0] = 500
    controller.live_typer.plan_partial("0123456789ABCDEF")
    injected2 = controller._safe_inject_dictation(
        "HOÀN TOÀN KHÁC BIỆT",
        source="phone",
        window_title="Test",
        use_live_typer=True,
    )
    assert injected2 is False
    assert controller._last_inject_skip_reason == "diff_too_large"
    assert fallback_texts[-1] == "HOÀN TOÀN KHÁC BIỆT"

    # cancel_recording clears stale partial guard
    controller._stale_partial_guard = ("leftover", 500, now[0])
    with controller._lock:
        controller._state = AppState.RECORDING
        controller._active_capture_source = "pc"
    controller.cancel_recording()
    assert controller._stale_partial_guard is None


def test_r08_clear_recent_transcripts_emits_empty_latest_transcript(
    base_config: DesktopConfig,
) -> None:
    events: list[ControllerEvent] = []
    controller = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    controller.add_listener(events.append)
    controller.transcript_history.record(
        "Câu ghi âm mới nhất",
        source="pc",
        window_title="Notepad",
    )
    assert controller.get_latest_transcript_text() == "Câu ghi âm mới nhất"

    controller.clear_recent_transcripts()
    assert controller.get_latest_transcript_text() == ""
    assert events
    assert events[-1].last_transcript == ""
    assert events[-1].latest_transcript == ""
    assert events[-1].message == "Đã xóa lịch sử"
