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
from pockethid_desktop.audio_recorder import (
    encode_pcm16_wav,
    list_input_devices,
    normalize_quiet_audio,
)
from pockethid_desktop.config import (
    DesktopConfig,
    PHOWHISPER_LARGE_MODEL,
    PHOWHISPER_MEDIUM_MODEL,
    PHOWHISPER_SMALL_MODEL,
    RECOMMENDED_WHISPER_MODELS,
)
from pockethid_desktop.stt_engine import (
    DEFAULT_VAD_PARAMETERS,
    FasterWhisperEngine,
    OpenAICompatibleSTTEngine,
    VIETNAMESE_INITIAL_PROMPT,
    build_multipart_form_data,
    is_phowhisper_model,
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
    from pockethid_desktop.ui_tray import (
        format_pill_ready_label,
        format_pill_source_badge,
    )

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

    # Floating pill 1-click source badge across all 4 distinct visual states
    bt_badge = format_pill_source_badge(
        active_source="phone", phone_connected=True, phone_transport="bluetooth"
    )
    lan_badge = format_pill_source_badge(
        active_source="phone", phone_connected=True, phone_transport="lan"
    )
    wait_badge = format_pill_source_badge(
        active_source="phone", phone_connected=False, phone_transport=""
    )
    pc_badge = format_pill_source_badge(
        active_source="pc", phone_connected=False, phone_transport=""
    )
    assert bt_badge == ("#0E7490", "#FFFFFF", "ĐT·BT")
    assert lan_badge == ("#0E7490", "#FFFFFF", "ĐT·LAN")
    assert wait_badge == ("#B45309", "#FFFFFF", "ĐT·chờ")
    assert pc_badge == ("#6D28D9", "#FFFFFF", "PC")
    assert len({bt_badge[0], wait_badge[0], pc_badge[0]}) == 3

    # Floating pill ready labels across all idle states
    assert format_pill_ready_label(
        active_source="phone", phone_connected=True, phone_transport="bluetooth"
    )[1] == "Ghi âm ĐT"
    assert format_pill_ready_label(
        active_source="phone", phone_connected=True, phone_transport="lan"
    )[1] == "Ghi âm ĐT"
    assert format_pill_ready_label(
        active_source="pc", phone_connected=False, phone_transport=""
    )[1] == "Ghi âm PC"
    assert format_pill_ready_label(
        active_source="phone", phone_connected=False, phone_transport=""
    )[1] == "Chờ ĐT"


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

    # Live partial status from phone updates Pill Live Caption; with default
    # live_type_enabled=False (RC7), nothing is live-typed before final commit.
    controller.update_phone_status("listening", partial_text="Xin chào mọi người")
    assert controller.state == AppState.RECORDING
    assert controller.config.live_type_enabled is False
    assert "Xin chào mọi người" in events[-1].message
    assert injector.texts == []

    # Second toggle while listening sends finish_voice and transitions to TRANSCRIBING
    assert controller.toggle_recording() == "transcribing"
    assert controller.poll_phone_command(timeout_s=1.0) == {
        "command": "finish_voice",
        "language": "vi",
    }
    controller.update_phone_status("idle")
    assert controller.state == AppState.IDLE

    # Unregister phone -> auto falls back seamlessly to PC mic!
    controller.unregister_phone()
    assert controller.is_phone_connected() is False
    assert controller.get_status()["active_source"] == "pc"

    assert controller.toggle_recording() == "recording"
    assert recorder.start_calls == 1
    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert injector.texts[-1] == "Từ micro PC "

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
    assert events[-1].message == "ĐT: đang nói"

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
    assert recorded_calls[-1]["vad_parameters"] == DEFAULT_VAD_PARAMETERS
    assert recorded_calls[-1]["beam_size"] == 5
    assert recorded_calls[-1]["temperature"] == 0.0
    assert recorded_calls[-1]["condition_on_previous_text"] is False
    assert recorded_calls[-1]["initial_prompt"] == VIETNAMESE_INITIAL_PROMPT

    assert engine.transcribe(b"RIFFwav", language="en") == "Xin chào Việt Nam"
    assert recorded_calls[-1]["language"] == "en"
    assert recorded_calls[-1]["initial_prompt"] is None

    assert engine.transcribe(b"RIFFwav", language="auto") == "Xin chào Việt Nam"
    assert recorded_calls[-1]["language"] is None
    assert recorded_calls[-1]["initial_prompt"] is None

    # VinAI PhoWhisper models omit initial_prompt so Vietnamese decoder isn't biased
    assert is_phowhisper_model(PHOWHISPER_SMALL_MODEL) is True
    assert is_phowhisper_model(PHOWHISPER_MEDIUM_MODEL) is True
    assert is_phowhisper_model("vinai/PhoWhisper-large") is True
    assert is_phowhisper_model("large-v3-turbo") is False
    assert is_phowhisper_model("small") is False

    pho_engine = FasterWhisperEngine(model_size=PHOWHISPER_SMALL_MODEL)
    pho_engine._model = _FakeModel()
    assert pho_engine.transcribe(b"RIFFwav", language="vi") == "Xin chào Việt Nam"
    assert recorded_calls[-1]["language"] == "vi"
    assert recorded_calls[-1]["vad_filter"] is True
    assert recorded_calls[-1]["vad_parameters"] == DEFAULT_VAD_PARAMETERS
    assert recorded_calls[-1]["temperature"] == 0.0
    assert recorded_calls[-1]["condition_on_previous_text"] is False
    assert recorded_calls[-1]["initial_prompt"] is None

    # UI display label round-trip for every recommended PhoWhisper & Whisper model
    from pockethid_desktop.ui_tray import (
        _format_whisper_model_display,
        _parse_whisper_model_display,
    )

    for model_id in RECOMMENDED_WHISPER_MODELS:
        display = _format_whisper_model_display(model_id)
        assert _parse_whisper_model_display(display) == model_id
    assert "PhoWhisper-small" in _format_whisper_model_display(PHOWHISPER_SMALL_MODEL)
    assert "PhoWhisper-medium" in _format_whisper_model_display(PHOWHISPER_MEDIUM_MODEL)
    assert "PhoWhisper-large" in _format_whisper_model_display(PHOWHISPER_LARGE_MODEL)
    assert _parse_whisper_model_display("custom/my-ct2-model") == "custom/my-ct2-model"

    # Hot-reloading model_size resets _model cleanly when changed (no-op if identical)
    engine.set_model_size("small")
    assert engine.is_loaded is True
    engine.set_model_size("large-v3-turbo")
    assert engine.model_size == "large-v3-turbo"
    assert engine.is_loaded is False
    assert "large-v3-turbo" in engine.name
    with pytest.raises(ValueError, match="new_model_size"):
        engine.set_model_size("   ")

    # Verify _get_model() passes cpu_threads (1..8) when device in ("auto", "cpu")
    init_calls: list[tuple[str, dict[str, object]]] = []

    class _FakeFasterWhisperModule:
        class WhisperModel:
            def __init__(self, model_size: str, **kwargs: object) -> None:
                init_calls.append((model_size, kwargs))

    import sys

    monkeypatch.setitem(sys.modules, "faster_whisper", _FakeFasterWhisperModule)
    loaded_model = engine._get_model()
    assert isinstance(loaded_model, _FakeFasterWhisperModule.WhisperModel)
    assert init_calls[-1][0] == "large-v3-turbo"
    cpu_threads = init_calls[-1][1]["cpu_threads"]
    assert isinstance(cpu_threads, int) and 1 <= cpu_threads <= 8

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


def test_switching_mic_source_while_phone_listening_never_errors(
    tmp_path: Path,
) -> None:
    """Regression test for v1.4.0 01:48:51 bug: switching source mid-phone-capture
    must NEVER call PC recorder.stop() or raise 'Recorder is not currently recording'."""
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Nói bằng PC")
    injector = FakeTextInjector()
    pushed: list[tuple[str, str]] = []
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto"),
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        config_path=tmp_path / "cfg.json",
    )
    controller.register_phone(
        "Samsung S24",
        transport="bluetooth",
        send_command_fn=lambda cmd, lang: (pushed.append((cmd, lang)), True)[1],
    )

    # Path A: Phone starts listening, then user switches mic_source -> "pc" cleanly
    assert controller.toggle_recording() == "recording"
    assert pushed == [("start_voice", "vi")]
    assert recorder.start_calls == 0

    controller.set_mic_source("pc", persist=True)
    assert controller.state == AppState.IDLE
    assert pushed[-1] == ("cancel_voice", "vi")
    assert recorder.stop_calls == 0

    # Next toggle starts PC mic cleanly without any Recorder error
    assert controller.toggle_recording() == "recording"
    assert recorder.start_calls == 1
    # Switching back to "phone" while PC is recording cancels PC capture cleanly
    controller.set_mic_source("phone", persist=True)
    assert controller.state == AppState.IDLE
    assert recorder.cancel_calls == 1
    assert recorder.stop_calls == 0

    # Path B: Even if config.mic_source changed while state==RECORDING & source=="phone",
    # toggle_recording() Step 1 handles active phone recording FIRST (never calls recorder.stop!)
    assert controller.toggle_recording() == "recording"
    assert pushed[-1] == ("start_voice", "vi")
    controller.config.mic_source = "pc"  # simulate direct race
    assert controller.toggle_recording() == "transcribing"
    assert pushed[-1] == ("finish_voice", "vi")
    assert recorder.stop_calls == 0
    assert controller.last_error == ""
    controller.update_phone_status("idle")


def test_cycle_quick_mic_source_and_live_model_device_updates(
    tmp_path: Path,
) -> None:
    recorder = FakeAudioRecorder()
    engine = FasterWhisperEngine(model_size="small")
    engine._model = object()  # simulate loaded model
    injector = FakeTextInjector()
    cfg_path = tmp_path / "cfg.json"
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto", whisper_model="small"),
        recorder=recorder,
        stt_engine=engine,
        injector=injector,
        config_path=cfg_path,
    )

    # Disconnected in auto -> effective "pc" -> quick switch flips to "phone" -> "pc"
    assert controller.resolve_active_source() == "pc"
    assert controller.cycle_quick_mic_source(persist=True) == "phone"
    assert controller.config.mic_source == "phone"
    assert controller.resolve_active_source() == "phone"
    assert controller.cycle_quick_mic_source(persist=True) == "pc"
    assert controller.config.mic_source == "pc"
    assert controller.resolve_active_source() == "pc"

    # Connected in auto -> effective "phone" -> quick switch flips immediately to "pc" -> "phone"
    controller.set_mic_source("auto", persist=False)
    controller.register_phone("Pixel 9", transport="bluetooth", send_command_fn=lambda _c, _l: True)
    assert controller.resolve_active_source() == "phone"
    assert controller.cycle_quick_mic_source(persist=True) == "pc"
    assert controller.config.mic_source == "pc"
    assert controller.resolve_active_source() == "pc"
    assert controller.cycle_quick_mic_source(persist=True) == "phone"
    assert controller.config.mic_source == "phone"

    # Hot-reloading Whisper model resets loaded engine cleanly
    assert engine.is_loaded is True
    controller.set_whisper_model("large-v3-turbo", persist=True)
    assert controller.config.whisper_model == "large-v3-turbo"
    assert engine.model_size == "large-v3-turbo"
    assert engine.is_loaded is False
    assert controller.get_status()["whisper_model"] == "large-v3-turbo"

    # Updating audio input device updates both config and recorder live
    controller.set_audio_device("Microphone Array [Windows WASAPI]", persist=True)
    assert controller.config.audio_input_device == "Microphone Array [Windows WASAPI]"
    assert recorder.device == "Microphone Array [Windows WASAPI]"
    assert controller.get_status()["audio_input_device"] == "Microphone Array [Windows WASAPI]"

    controller.set_audio_device(None, persist=True)
    assert controller.config.audio_input_device == ""
    assert recorder.device is None


def test_normalize_quiet_audio_and_list_input_devices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import numpy as np

    # 1. Pure silence (< 0.005 peak) stays completely untouched
    silence = np.array([0.0, 0.001, -0.002, 0.0005], dtype=np.float32)
    out_silence = normalize_quiet_audio(silence)
    assert np.allclose(out_silence, silence)

    # 2. Very quiet laptop speech (peak 0.05) boosted by capped 6.0x -> peak 0.30 (no clipping)
    quiet = np.array([0.0, 0.05, -0.025, 0.01], dtype=np.float32)
    out_quiet = normalize_quiet_audio(quiet)
    assert pytest.approx(float(np.max(np.abs(out_quiet))), rel=1e-4) == 0.30
    assert float(np.max(np.abs(out_quiet))) <= 1.0

    # 3. Moderately quiet speech (peak 0.20) boosted toward target peak 0.70 (3.5x)
    mid_quiet = [0.0, 0.20, -0.10]
    out_mid = normalize_quiet_audio(mid_quiet)
    assert pytest.approx(max(abs(x) for x in out_mid), rel=1e-4) == 0.70

    # 4. Already-normal speech (peak 0.50 > 0.25) left untouched
    normal = np.array([0.0, 0.50, -0.40], dtype=np.float32)
    out_normal = normalize_quiet_audio(normal)
    assert np.allclose(out_normal, normal)

    # 5. list_input_devices() filters inputs, disambiguates duplicates, and handles errors
    class _FakeSD:
        @staticmethod
        def query_devices() -> list[dict[str, object]]:
            return [
                {"name": "Speakers", "max_input_channels": 0, "hostapi": 0},
                {"name": "Mic Array", "max_input_channels": 2, "hostapi": 0},
                {"name": "Mic Array", "max_input_channels": 2, "hostapi": 1},
                {"name": "USB\r\nPodcast Mic", "max_input_channels": 1, "hostapi": 1},
            ]

        @staticmethod
        def query_hostapis() -> list[dict[str, object]]:
            return [{"name": "Windows DirectSound"}, {"name": "Windows WASAPI"}]

    import sys

    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSD)
    devs = list_input_devices()
    assert devs == [
        (1, "Mic Array [Windows DirectSound]"),
        (2, "Mic Array [Windows WASAPI]"),
        (3, "USB Podcast Mic"),
    ]

    class _BrokenSD:
        @staticmethod
        def query_devices() -> list[dict[str, object]]:
            raise OSError("PortAudio unavailable")

    monkeypatch.setitem(sys.modules, "sounddevice", _BrokenSD)
    assert list_input_devices() == []

