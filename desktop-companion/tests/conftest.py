"""Shared pytest fixtures and Protocol-compliant test doubles."""

from __future__ import annotations

import logging
from pathlib import Path
import threading
from typing import Any

import pytest

from pockethid_desktop.audio_recorder import encode_pcm16_wav
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.voice_commands import VoiceCommand


class FakeAudioRecorder:
    """In-memory test double implementing ``AudioRecorder`` without a real mic."""

    def __init__(
        self,
        *,
        wav_bytes: bytes | None = None,
        start_error: Exception | None = None,
        stop_error: Exception | None = None,
    ) -> None:
        self._recording = False
        self.wav_bytes = (
            encode_pcm16_wav([0.0, 0.25, -0.25, 0.1], sample_rate=16000)
            if wav_bytes is None
            else wav_bytes
        )
        self.start_error = start_error
        self.stop_error = stop_error
        self.start_calls = 0
        self.stop_calls = 0
        self.cancel_calls = 0
        self.device: int | str | None = None

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> None:
        self.start_calls += 1
        if self.start_error is not None:
            raise self.start_error
        if self._recording:
            raise RuntimeError("Recorder already started.")
        self._recording = True

    def stop(self) -> bytes:
        self.stop_calls += 1
        if self.stop_error is not None:
            self._recording = False
            raise self.stop_error
        if not self._recording:
            raise RuntimeError("Recorder not recording.")
        self._recording = False
        return self.wav_bytes

    def cancel(self) -> None:
        self.cancel_calls += 1
        self._recording = False


class FakeSTTEngine:
    """Deterministic test double implementing ``SpeechToTextEngine``."""

    def __init__(
        self,
        *,
        transcript: str = "Xin chào Tiếng Việt có dấu ư ơ đ",
        error: Exception | None = None,
        gate: threading.Event | None = None,
        entered: threading.Event | None = None,
    ) -> None:
        self.transcript = transcript
        self.error = error
        self.gate = gate
        self.entered = entered
        self.calls: list[tuple[bytes, str]] = []

    @property
    def name(self) -> str:
        return "fake-stt"

    def transcribe(self, wav_bytes: bytes, language: str = "vi") -> str:
        self.calls.append((wav_bytes, language))
        if self.entered is not None:
            self.entered.set()
        if self.gate is not None:
            self.gate.wait(timeout=5.0)
        if self.error is not None:
            raise self.error
        return self.transcript


class FakeTextInjector:
    """In-memory test double implementing ``TextInjector`` without OS keystrokes."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.texts: list[str] = []
        self.commands: list[VoiceCommand] = []
        self.hotkeys: list[tuple[str, ...]] = []

    def inject_text(self, text: str) -> None:
        if self.error is not None:
            raise self.error
        self.texts.append(text)

    def execute_command(self, cmd: VoiceCommand) -> None:
        if self.error is not None:
            raise self.error
        self.commands.append(cmd)

    def inject_hotkey(self, keys: tuple[str, ...] | list[str]) -> None:
        if self.error is not None:
            raise self.error
        self.hotkeys.append(tuple(keys))


@pytest.fixture
def base_config() -> DesktopConfig:
    """Return a validated default DesktopConfig with a fixed test token."""
    return DesktopConfig(lan_token="a" * 32)


@pytest.fixture(autouse=True)
def _isolate_pockethid_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Prevent unit tests (including subprocesses) from touching real ~/.pockethid/ logs."""
    isolated_log = tmp_path / "isolated_desktop.log"
    isolated_eval = tmp_path / "isolated_eval_traces.jsonl"
    monkeypatch.setenv("POCKETHID_LOG_PATH", str(isolated_log))
    monkeypatch.setenv("POCKETHID_EVAL_LOG_PATH", str(isolated_eval))
    monkeypatch.setattr(
        "pockethid_desktop.config.default_log_path",
        lambda: isolated_log,
    )
    monkeypatch.setattr(
        "pockethid_desktop.__main__.default_log_path",
        lambda: isolated_log,
    )
    monkeypatch.setattr(
        "pockethid_desktop.service_api.default_log_path",
        lambda: isolated_log,
    )
    monkeypatch.setattr(
        "pockethid_desktop.eval_log.default_eval_log_path",
        lambda: isolated_eval,
    )
    root_logger = logging.getLogger()
    before_handlers = list(root_logger.handlers)
    yield
    for handler in list(root_logger.handlers):
        if handler not in before_handlers:
            root_logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
