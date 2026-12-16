"""Unit tests for DesktopCompanionController and core pipeline helpers."""

from __future__ import annotations

import ctypes
import io
from pathlib import Path
import sys
import threading
import wave

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import AppState, ControllerEvent, DesktopCompanionController
from pockethid_desktop.audio_recorder import encode_pcm16_wav
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.stt_engine import (
    FasterWhisperEngine,
    OpenAICompatibleSTTEngine,
    build_multipart_form_data,
)
from pockethid_desktop.voice_commands import VoiceCommand
from pockethid_desktop.win32_injector import (
    INPUT,
    KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE,
    VK_BACK,
    VK_CONTROL,
    VK_RETURN,
    Win32TextInjector,
    build_command_inputs,
    build_text_inputs,
    utf16_code_units,
)


def test_controller_dictation_lifecycle(base_config: DesktopConfig) -> None:
    events: list[ControllerEvent] = []
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Xin chào Việt Nam!")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        on_state_change=events.append,
    )

    assert controller.state == AppState.IDLE
    assert controller.toggle_recording() == "recording"
    assert controller.state == AppState.RECORDING
    assert recorder.start_calls == 1

    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert controller.state == AppState.IDLE
    assert injector.texts == ["Xin chào Việt Nam!"]
    assert injector.commands == []
    assert controller.last_transcript == "Xin chào Việt Nam!"
    assert [e.state for e in events] == [
        AppState.RECORDING,
        AppState.TRANSCRIBING,
        AppState.IDLE,
    ]


def test_controller_executes_voice_command(base_config: DesktopConfig) -> None:
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Xóa từ.")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
    )

    controller.start_recording()
    controller.stop_recording()
    assert controller.wait_until_idle(timeout=3.0)
    assert controller.state == AppState.IDLE
    assert injector.commands == [VoiceCommand.DELETE_WORD]
    assert injector.texts == []


def test_controller_prevents_double_start_and_reentrant_transcription(
    base_config: DesktopConfig,
) -> None:
    gate = threading.Event()
    entered = threading.Event()
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Đã xong", gate=gate, entered=entered)
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
    )

    # Second start_recording while recording must be ignored
    assert controller.start_recording() == "recording"
    assert controller.start_recording() == "recording"
    assert recorder.start_calls == 1

    # Stop triggers background transcription; toggles during TRANSCRIBING must be ignored
    assert controller.stop_recording() == "transcribing"
    assert entered.wait(timeout=3.0)
    assert controller.toggle_recording() == "transcribing"
    assert controller.start_recording() == "transcribing"
    assert recorder.start_calls == 1

    gate.set()
    assert controller.wait_until_idle(timeout=3.0)
    assert controller.state == AppState.IDLE
    assert injector.texts == ["Đã xong"]


def test_controller_recovers_after_recorder_and_stt_errors(
    base_config: DesktopConfig,
) -> None:
    recorder = FakeAudioRecorder(start_error=RuntimeError("No mic found"))
    stt = FakeSTTEngine(transcript="Phục hồi thành công")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
    )

    assert controller.toggle_recording() == "error"
    assert controller.state == AppState.ERROR
    assert "No mic found" in controller.last_error

    # Fix mic and verify next toggle recovers seamlessly
    recorder.start_error = None
    assert controller.toggle_recording() == "recording"
    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert controller.state == AppState.IDLE
    assert injector.texts == ["Phục hồi thành công"]

    # Simulate STT exception -> ERROR -> recover on next toggle
    stt.error = RuntimeError("Model download failed")
    assert controller.toggle_recording() == "recording"
    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert controller.state == AppState.ERROR
    assert "Model download failed" in controller.last_error


def test_controller_cancel_recording_skips_stt(base_config: DesktopConfig) -> None:
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Should not run")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
    )

    assert controller.start_recording() == "recording"
    assert controller.cancel_recording() == "idle"
    assert recorder.cancel_calls == 1
    assert stt.calls == []
    assert injector.texts == []


def test_encode_pcm16_wav_produces_valid_mono_16khz_wav() -> None:
    wav_bytes = encode_pcm16_wav([0.0, 0.5, -0.5, 1.5, -1.5], sample_rate=16000)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 5


def test_win32_injector_abi_size_and_vietnamese_utf16_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected_size

    vi_sample = "Tiếng Việt ư ơ đ\n🎤"
    units = utf16_code_units("ưđ🎤")
    # 'ư' (1 unit), 'đ' (1 unit), '🎤' (surrogate pair = 2 units)
    assert len(units) == 4
    assert units[0] == ord("ư")
    assert units[1] == ord("đ")

    events = build_text_inputs(vi_sample)
    # Verify newline emitted as VK_RETURN press+release rather than raw LF
    vk_returns = [e for e in events if e.ki.wVk == VK_RETURN]
    assert len(vk_returns) == 2
    assert vk_returns[0].ki.dwFlags == 0
    assert vk_returns[1].ki.dwFlags == KEYEVENTF_KEYUP

    # Verify Vietnamese character 'đ' emitted with KEYEVENTF_UNICODE
    d_stroke_events = [e for e in events if e.ki.wScan == ord("đ")]
    assert len(d_stroke_events) == 2
    assert d_stroke_events[0].ki.dwFlags == KEYEVENTF_UNICODE
    assert d_stroke_events[1].ki.dwFlags == (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)

    # Verify Ctrl+Backspace chord ordering for DELETE_WORD
    cmd_events = build_command_inputs(VoiceCommand.DELETE_WORD)
    assert [(e.ki.wVk, e.ki.dwFlags) for e in cmd_events] == [
        (VK_CONTROL, 0),
        (VK_BACK, 0),
        (VK_BACK, KEYEVENTF_KEYUP),
        (VK_CONTROL, KEYEVENTF_KEYUP),
    ]

    # Guard non-Windows invocation without crashing on import
    monkeypatch.setattr("pockethid_desktop.win32_injector.sys.platform", "linux")
    with pytest.raises(RuntimeError, match="Windows"):
        Win32TextInjector().inject_text("abc")


def test_stt_engines_validation_and_multipart_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = FasterWhisperEngine(model_size="small")
    assert engine.is_loaded is False
    assert "small" in engine.name
    with pytest.raises(ValueError, match="wav_bytes"):
        engine.transcribe(b"", language="vi")

    # Mock lazy-loaded faster-whisper model to verify language="auto" -> None
    recorded_calls: list[dict[str, object]] = []

    class _FakeSeg:
        def __init__(self, text: str) -> None:
            self.text = text

    class _FakeModel:
        def transcribe(self, buf: object, **kwargs: object) -> tuple[list[_FakeSeg], None]:
            assert isinstance(buf, io.BytesIO)
            recorded_calls.append(kwargs)
            return [_FakeSeg("Xin chào"), _FakeSeg("Việt Nam")], None

    engine._model = _FakeModel()
    assert engine.is_loaded is True
    assert engine.transcribe(b"RIFFwav", language="vi") == "Xin chào Việt Nam"
    assert recorded_calls[-1]["language"] == "vi"
    assert recorded_calls[-1]["vad_filter"] is True
    assert recorded_calls[-1]["beam_size"] == 5

    assert engine.transcribe(b"RIFFwav", language="auto") == "Xin chào Việt Nam"
    assert recorded_calls[-1]["language"] is None

    with pytest.raises(ValueError, match="POCKETHID_API_KEY"):
        OpenAICompatibleSTTEngine(api_key="")

    remote = OpenAICompatibleSTTEngine(api_key="secret-token-123")
    assert "secret-token-123" not in repr(remote)
    assert "secret-token-123" not in remote.name

    body, content_type = build_multipart_form_data(
        fields={"model": "whisper-1", "language": "vi"},
        file_field="file",
        filename="recording.wav",
        file_bytes=b"RIFFtest",
        boundary="TESTBOUNDARY",
    )
    assert content_type == "multipart/form-data; boundary=TESTBOUNDARY"
    assert b'name="language"\r\n\r\nvi\r\n' in body
    assert b'filename="recording.wav"' in body
    assert b"RIFFtest" in body

    class _FakeHttpResp:
        def __enter__(self) -> _FakeHttpResp:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"text": "  Xin ch\\u00e0o API  "}'

    captured_req: list[object] = []

    def _fake_urlopen(req: object, timeout: float = 30.0) -> _FakeHttpResp:
        captured_req.append((req, timeout))
        return _FakeHttpResp()

    monkeypatch.setattr("pockethid_desktop.stt_engine.urllib.request.urlopen", _fake_urlopen)
    assert remote.transcribe(b"RIFFwav", language="vi") == "Xin chào API"
    assert len(captured_req) == 1


def test_cli_show_token_creates_config_and_prints_token(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from pockethid_desktop.__main__ import main

    cfg_path = tmp_path / "cli_config.json"
    exit_code = main(["--config", str(cfg_path), "--show-token"])
    assert exit_code == 0
    assert cfg_path.exists()
    out = capsys.readouterr().out
    assert "X-PocketHID-Token" in out
    assert "Auth Token" in out

