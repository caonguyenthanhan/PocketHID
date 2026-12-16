"""Unit tests for DesktopCompanionController, PhoneBridgeSession, and CLI helpers."""

from __future__ import annotations

import ctypes
import io
from pathlib import Path
import threading
import time
import wave

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop import __version__
from pockethid_desktop.app import (
    AppState,
    ControllerEvent,
    DesktopCompanionController,
    PHONE_SESSION_TTL_SECONDS,
    PhoneBridgeSession,
)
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
    assert injector.texts == ["Xin chào Việt Nam! "]
    assert injector.commands == []
    assert controller.last_transcript == "Xin chào Việt Nam! "
    assert [e.state for e in events] == [
        AppState.RECORDING,
        AppState.TRANSCRIBING,
        AppState.IDLE,
    ]


def test_controller_trailing_space_toggle_and_pill_labels(tmp_path: Path) -> None:
    from pockethid_desktop.ui_tray import format_pill_ready_label

    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(transcript="câu một"),
        injector=injector,
        config_path=tmp_path / "cfg.json",
    )

    # Default append_trailing_space=True prevents glued consecutive utterances
    controller.inject_remote_text("xem xét lại cái mạng lan", auto_commands=True)
    controller.inject_remote_text("vì người dùng", auto_commands=True)
    assert "".join(injector.texts) == "xem xét lại cái mạng lan vì người dùng "

    # Runtime toggle off updates both PC mic parser and remote injection
    controller.set_append_trailing_space(False, persist=True)
    assert controller.get_status()["append_trailing_space"] is False
    controller.inject_remote_text("không dấu cách", auto_commands=True)
    assert injector.texts[-1] == "không dấu cách"

    controller.toggle_recording()
    controller.toggle_recording()
    assert controller.wait_until_idle(timeout=3.0)
    assert injector.texts[-1] == "câu một"

    # Floating pill ready labels across all idle states
    assert format_pill_ready_label(
        active_source="phone", phone_connected=True, phone_transport="bluetooth"
    )[1] == "📱 Ghi âm (BT)"
    assert format_pill_ready_label(
        active_source="phone", phone_connected=True, phone_transport="lan"
    )[1] == "📱 Ghi âm (LAN)"
    assert format_pill_ready_label(
        active_source="pc", phone_connected=False, phone_transport=""
    )[1] == "💻 Ghi âm (PC)"
    assert format_pill_ready_label(
        active_source="phone", phone_connected=False, phone_transport=""
    )[1] == "📱 Chờ ĐT (⚙)"


def test_controller_emits_whisper_loading_message_when_model_unloaded(
    base_config: DesktopConfig,
) -> None:
    class _LazyFakeSTT(FakeSTTEngine):
        is_loaded = False

    events: list[ControllerEvent] = []
    controller = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=_LazyFakeSTT(transcript="Chào buổi sáng"),
        injector=FakeTextInjector(),
        on_state_change=events.append,
    )
    controller.toggle_recording()
    controller.toggle_recording()
    assert controller.wait_until_idle(timeout=3.0)
    transcribing_events = [e for e in events if e.state == AppState.TRANSCRIBING]
    assert len(transcribing_events) == 1
    assert "Whisper" in transcribing_events[0].message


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
    assert injector.texts == ["Đã xong "]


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
    assert injector.texts == ["Phục hồi thành công "]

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


def test_phone_bridge_session_ttl_and_instant_poll_wakeup() -> None:
    now = [100.0]
    session = PhoneBridgeSession(ttl_seconds=PHONE_SESSION_TTL_SECONDS, clock=lambda: now[0])

    assert session.is_connected() is False
    assert session.device_name == ""

    session.register("Galaxy S24")
    assert session.is_connected() is True
    assert session.device_name == "Galaxy S24"

    # Still connected right before TTL expiry, disconnected at TTL boundary
    now[0] = 100.0 + PHONE_SESSION_TTL_SECONDS - 0.1
    assert session.is_connected() is True
    now[0] = 100.0 + PHONE_SESSION_TTL_SECONDS
    assert session.is_connected() is False

    # Re-register with real monotonic clock and verify < 50ms instant poll wakeup
    live_session = PhoneBridgeSession()
    live_session.register("Pixel 9")

    poll_result: list[str] = []
    elapsed_ms: list[float] = []
    started = threading.Event()

    def _poller() -> None:
        started.set()
        t0 = time.perf_counter()
        cmd = live_session.poll(timeout_s=10.0)
        elapsed_ms.append((time.perf_counter() - t0) * 1000.0)
        poll_result.append(cmd)

    t = threading.Thread(target=_poller, daemon=True)
    t.start()
    assert started.wait(timeout=1.0)
    time.sleep(0.015)

    t_trigger = time.perf_counter()
    live_session.enqueue_command("start_voice")
    t.join(timeout=1.0)
    wakeup_ms = (time.perf_counter() - t_trigger) * 1000.0

    assert poll_result == ["start_voice"]
    assert wakeup_ms < 50.0, f"Expected instant wakeup < 50ms, got {wakeup_ms:.1f}ms"

    # Verify unregister wakes blocked poller immediately with "noop"
    poll_result.clear()
    started.clear()
    t2 = threading.Thread(target=_poller, daemon=True)
    t2.start()
    assert started.wait(timeout=1.0)
    time.sleep(0.015)

    t_unreg = time.perf_counter()
    live_session.unregister()
    t2.join(timeout=1.0)
    unreg_ms = (time.perf_counter() - t_unreg) * 1000.0
    assert poll_result == ["noop"]
    assert unreg_ms < 50.0
    assert live_session.is_connected() is False


def test_controller_phone_auto_switch_and_instant_toggle_wakeup(
    tmp_path: Path,
) -> None:
    events: list[ControllerEvent] = []
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Từ micro PC")
    injector = FakeTextInjector()
    cfg = DesktopConfig(lan_token="a" * 32, mic_source="auto")
    controller = DesktopCompanionController(
        config=cfg,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        on_state_change=events.append,
        config_path=tmp_path / "cfg.json",
    )

    # Initially disconnected -> auto selects PC mic
    st0 = controller.get_status()
    assert st0["version"] == __version__
    assert st0["phone_connected"] is False
    assert st0["mic_source"] == "auto"
    assert st0["active_source"] == "pc"

    # Register Android phone -> auto switches immediately to Phone mic
    reg = controller.register_phone("Xiaomi 14")
    assert reg["connected"] is True
    assert reg["language"] == "vi"
    assert controller.is_phone_connected() is True
    assert controller.get_status()["active_source"] == "phone"
    assert controller.get_status()["phone_device"] == "Xiaomi 14"

    # Start long-poll on worker thread and verify toggle_recording() wakes it < 50ms
    poll_out: list[dict[str, object]] = []
    poll_ready = threading.Event()

    def _run_poll() -> None:
        poll_ready.set()
        poll_out.append(controller.poll_phone_command(timeout_s=15.0))

    worker = threading.Thread(target=_run_poll, daemon=True)
    worker.start()
    assert poll_ready.wait(timeout=1.0)
    time.sleep(0.015)

    t0 = time.perf_counter()
    state_after_start = controller.toggle_recording()
    worker.join(timeout=1.0)
    wakeup_ms = (time.perf_counter() - t0) * 1000.0

    assert state_after_start == "recording"
    assert recorder.start_calls == 0  # PC mic MUST NOT start when using phone mic!
    assert poll_out == [{"command": "start_voice", "language": "vi"}]
    assert wakeup_ms < 50.0, f"Expected < 50ms poll wakeup, got {wakeup_ms:.1f}ms"

    # Live partial status from phone updates controller state & emits partial preview
    controller.update_phone_status("listening", partial_text="Xin chào mọi người")
    assert controller.state == AppState.RECORDING
    assert "Xin chào mọi người" in events[-1].message

    # Second toggle while listening sends stop_voice
    assert controller.toggle_recording() == "idle"
    assert controller.poll_phone_command(timeout_s=1.0) == {
        "command": "stop_voice",
        "language": "vi",
    }

    # Unregister phone -> auto falls back seamlessly to PC mic!
    controller.unregister_phone()
    assert controller.is_phone_connected() is False
    assert controller.get_status()["active_source"] == "pc"

    assert controller.toggle_recording() == "recording"
    assert recorder.start_calls == 1
    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert injector.texts == ["Từ micro PC "]

    # Explicit mic_source="phone" when phone disconnected -> clear Vietnamese error
    controller.set_mic_source("phone", persist=True)
    assert controller.toggle_recording() == "error"
    assert "Chưa kết nối Mic ĐT" in controller.last_error
    assert recorder.start_calls == 1

    # Explicit mic_source="pc" forces PC mic even while phone is connected
    controller.register_phone("Samsung S24")
    controller.set_mic_source("pc", persist=True)
    assert controller.get_status()["active_source"] == "pc"
    assert controller.toggle_recording() == "recording"
    assert recorder.start_calls == 2
    assert controller.cancel_recording() == "idle"


def test_controller_phone_status_transitions(base_config: DesktopConfig) -> None:
    events: list[ControllerEvent] = []
    controller = DesktopCompanionController(
        config=base_config,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        on_state_change=events.append,
    )
    controller.register_phone("Pixel")

    controller.update_phone_status("listening", partial_text="đang nói")
    assert controller.state == AppState.RECORDING
    assert events[-1].message == "📱 đang nói"

    controller.update_phone_status("processing")
    assert controller.state == AppState.TRANSCRIBING

    controller.update_phone_status("error", error="No speech detected")
    assert controller.state == AppState.ERROR
    assert controller.last_error == "No speech detected"

    controller.update_phone_status("idle")
    assert controller.state == AppState.IDLE

    with pytest.raises(ValueError, match="state"):
        controller.update_phone_status("sleeping")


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
    assert "Discovery" in out


def test_cli_self_test_flag_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    from pockethid_desktop.__main__ import main

    exit_code = main(["--self-test"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "SELF_TEST_OK" in out


def test_single_instance_mutex_and_rotating_log(tmp_path: Path) -> None:
    import secrets
    import sys
    from pockethid_desktop.__main__ import (
        _WindowsSingleInstanceGuard,
        configure_logging,
    )

    log_file = tmp_path / "logs" / "desktop.log"
    returned = configure_logging(verbose=False, log_path=log_file)
    assert returned == log_file
    assert log_file.exists()

    if sys.platform == "win32":
        unique_name = f"Local\\PocketHID_Test_{secrets.token_hex(8)}"
        first = _WindowsSingleInstanceGuard(unique_name)
        second = _WindowsSingleInstanceGuard(unique_name)
        try:
            assert first.acquire() is True
            assert second.acquire() is False
        finally:
            second.release()
            first.release()

        third = _WindowsSingleInstanceGuard(unique_name)
        try:
            assert third.acquire() is True
        finally:
            third.release()

