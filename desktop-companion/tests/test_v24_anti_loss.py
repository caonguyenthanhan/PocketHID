"""Unit tests for v2.4.0 Anti-Loss Transcript Vault & Desktop-shell unfocused guard."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.transcript_history import TranscriptHistory
from pockethid_desktop.win32_system import is_non_text_shell_window


def test_transcript_history_persists_bounds_and_clears(tmp_path: Path) -> None:
    hist_path = tmp_path / "recent_transcripts.json"
    hist = TranscriptHistory(history_path=hist_path, max_entries=3)

    assert hist.latest() is None
    hist.record("Câu một", source="phone", timestamp=100)
    hist.record("Câu hai", source="pc", timestamp=101)
    hist.record("Câu ba", source="phone", timestamp=102, unfocused_fallback=True)
    hist.record("Câu bốn", source="phone", timestamp=103)

    # Reload from disk and verify bounded FIFO ring (max 3, newest first in list_items)
    reloaded = TranscriptHistory(history_path=hist_path, max_entries=3)
    items = reloaded.list_items()
    assert [i["text"] for i in items] == ["Câu bốn", "Câu ba", "Câu hai"]
    assert reloaded.latest() is not None and reloaded.latest().text == "Câu bốn"
    assert items[1]["unfocused_fallback"] is True

    reloaded.clear()
    assert reloaded.list_items() == []
    assert not hist_path.exists()


def test_is_non_text_shell_window_class_detection() -> None:
    for shell_cls in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        assert is_non_text_shell_window(shell_cls) is True
    for editor_cls in ("Chrome_WidgetWin_1", "Notepad", "CabinetWClass", ""):
        assert is_non_text_shell_window(editor_cls) is False


def test_controller_saves_every_dictation_and_guards_desktop_shell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hist = TranscriptHistory(history_path=tmp_path / "hist.json")
    injector = FakeTextInjector()
    fallback_clips: list[str] = []

    controller = DesktopCompanionController(
        config=DesktopConfig(append_trailing_space=True),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
        transcript_history=hist,
    )
    controller.set_unfocused_dictation_callback(fallback_clips.append)

    # 1. Normal focused window -> injects AND saves in history
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    res1 = controller.inject_remote_text("đoạn văn bình thường")
    assert res1["action"] == "text"
    assert not res1.get("saved_fallback", False)
    assert injector.texts == ["đoạn văn bình thường "]
    assert fallback_clips == []
    assert controller.get_latest_transcript_text() == "đoạn văn bình thường "

    # 2. Desktop shell (no cursor) -> does NOT type stray keys, saves in history & triggers clipboard fallback!
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: True)
    res2 = controller.inject_remote_text("đoạn ghi âm dài không có con trỏ")
    assert res2["action"] == "text"
    assert res2["saved_fallback"] is True
    assert injector.texts == ["đoạn văn bình thường "]  # NOT typed into Desktop icons!
    assert fallback_clips == ["đoạn ghi âm dài không có con trỏ "]
    assert controller.get_latest_transcript_text() == "đoạn ghi âm dài không có con trỏ "
    assert len(controller.get_recent_transcripts()) == 2
