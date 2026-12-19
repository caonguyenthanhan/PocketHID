"""Tests for phone-mic-busy auto-detection and seamless PC mic fallback."""

from __future__ import annotations

import base64
import numpy as np

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import (
    AppState,
    ControllerEvent,
    DesktopCompanionController,
    PHONE_MIC_BUSY_TOAST,
    PHONE_SILENT_AUDIO_TOAST,
)
from pockethid_desktop.bt_server import DesktopBluetoothServer
from pockethid_desktop.config import DesktopConfig


def _make_controller(
    base_config: DesktopConfig,
    *,
    mic_source: str = "auto",
    clock_box: list[float] | None = None,
) -> tuple[
    DesktopCompanionController,
    FakeAudioRecorder,
    FakeSTTEngine,
    FakeTextInjector,
    list[ControllerEvent],
]:
    base_config.mic_source = mic_source
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Xin chào từ Mic PC")
    injector = FakeTextInjector()
    events: list[ControllerEvent] = []
    clock_fn = (lambda: clock_box[0]) if clock_box is not None else None
    kwargs = {}
    if clock_fn is not None:
        kwargs["clock"] = clock_fn
    controller = DesktopCompanionController(
        config=base_config,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        on_state_change=events.append,
        **kwargs,
    )
    return controller, recorder, stt, injector, events


def test_bt_server_forwards_mic_busy_phone_status_cleanly(
    base_config: DesktopConfig,
) -> None:
    controller, recorder, _stt, _injector, events = _make_controller(base_config)
    sent_frames: list[dict] = []
    server = DesktopBluetoothServer(target=controller)

    controller.register_phone(
        "Pixel",
        transport="bluetooth",
        send_command_fn=lambda _cmd, _lang: True,
    )
    assert controller.toggle_recording() == AppState.RECORDING.value

    server._handle_incoming_line(
        b'{"cmd":"phone_status","state":"mic_busy","error":"call_active"}\n',
        send_frame=lambda payload: (sent_frames.append(dict(payload)) or True),
        push_command=lambda _cmd, _lang: True,
    )

    assert not any(f.get("cmd") == "error" for f in sent_frames)
    assert recorder.start_calls == 1
    assert recorder.is_recording is True
    assert controller.state == AppState.RECORDING
    assert controller.config.mic_source == "auto"
    assert events[-1].active_source == "pc"
    assert events[-1].message == PHONE_MIC_BUSY_TOAST


def test_mic_busy_falls_back_to_pc_preserving_mode_and_persisted_source(
    base_config: DesktopConfig,
) -> None:
    controller, recorder, stt, injector, events = _make_controller(
        base_config, mic_source="phone"
    )
    controller.register_phone(
        "Android",
        transport="bluetooth",
        send_command_fn=lambda _cmd, _lang: True,
    )
    assert controller.toggle_recording(mode="agent") == AppState.RECORDING.value
    assert controller.get_status()["capture_mode"] == "agent"

    # Seed buffered phone audio chunks to verify they are discarded cleanly
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi", mode="agent")
    controller._phone_audio_chunks.append(np.zeros(1600, dtype=np.float32))
    controller._phone_audio_samples = 1600

    res = controller.update_phone_status("mic_busy", error="mic_muted")

    assert res["state"] == "mic_busy"
    assert res["fallback_to_pc"] is True
    assert controller.config.mic_source == "phone"  # persisted preference unchanged
    assert controller._phone_audio_active is False
    assert controller._phone_audio_chunks == []
    assert controller._phone_audio_samples == 0
    assert controller.state == AppState.RECORDING
    assert controller.get_status()["active_capture_source"] == "pc"
    assert controller.get_status()["capture_mode"] == "agent"
    assert recorder.start_calls == 1
    assert events[-1].message == PHONE_MIC_BUSY_TOAST
    assert events[-1].capture_mode == "agent"

    # Duplicate mic_busy frame must NOT restart PC recording or recurse
    dup = controller.update_phone_status("mic_busy", error="silenced_by_os")
    assert dup["fallback_to_pc"] is False
    assert recorder.start_calls == 1

    # Trailing audio_end(commit=False) arriving after fallback must NOT clobber PC recording
    events_before = len(events)
    assert controller.finish_phone_audio_stream(commit=False) == AppState.RECORDING.value
    assert len(events) == events_before
    assert recorder.is_recording is True

    # Dictation-mode fallback end-to-end completes via PC STT
    controller.cancel_recording()
    assert controller.toggle_recording(mode="dictation") == AppState.RECORDING.value
    controller.update_phone_status("mic_busy", error="call_active")
    assert recorder.start_calls == 2
    assert controller.stop_recording() == AppState.TRANSCRIBING.value
    assert controller.wait_until_idle(timeout=3.0)
    assert len(stt.calls) == 1
    assert any("Xin chào từ Mic PC" in t for t in injector.texts)


def test_mic_busy_after_audio_end_abort_still_falls_back_preserving_mode(
    base_config: DesktopConfig,
) -> None:
    clock = [100.0]
    controller, recorder, _stt, _injector, events = _make_controller(
        base_config, mic_source="auto", clock_box=clock
    )
    controller.register_phone(
        "Android",
        transport="bluetooth",
        send_command_fn=lambda _cmd, _lang: True,
    )
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi", mode="agent")
    # LockScreenAudioStreamer sends audio_end(commit=false) right before phone_status(mic_busy)
    assert controller.finish_phone_audio_stream(commit=False) == AppState.IDLE.value
    clock[0] = 100.2

    res = controller.update_phone_status("mic_busy", error="silenced_by_os")

    assert res["fallback_to_pc"] is True
    assert recorder.start_calls == 1
    assert controller.state == AppState.RECORDING
    assert controller.get_status()["active_capture_source"] == "pc"
    assert controller.get_status()["capture_mode"] == "agent"
    assert events[-1].message == PHONE_MIC_BUSY_TOAST


def test_mic_busy_ignored_when_idle_or_after_explicit_cancel(
    base_config: DesktopConfig,
) -> None:
    controller, recorder, _stt, _injector, _events = _make_controller(base_config)
    controller.register_phone(
        "Android",
        transport="bluetooth",
        send_command_fn=lambda _cmd, _lang: True,
    )

    res_idle = controller.update_phone_status("mic_busy", error="call_active")
    assert res_idle["fallback_to_pc"] is False
    assert recorder.start_calls == 0
    assert controller.state == AppState.IDLE

    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    assert controller.cancel_recording() == AppState.IDLE.value
    res_cancelled = controller.update_phone_status("mic_busy", error="silenced_by_os")
    assert res_cancelled["fallback_to_pc"] is False
    assert recorder.start_calls == 0
    assert controller.state == AppState.IDLE


def test_finish_phone_audio_stream_skips_stt_for_float32_and_int16_silence(
    base_config: DesktopConfig,
) -> None:
    controller, _recorder, stt, _injector, events = _make_controller(base_config)

    # 1. Float32 pure zeros / quantization floor (<= 2 / 32768.0)
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    controller._phone_audio_chunks.append(
        np.full(1600, 2.0 / 32768.0, dtype=np.float32)
    )
    assert controller.finish_phone_audio_stream(commit=True) == AppState.IDLE.value
    assert stt.calls == []
    assert events[-1].message == PHONE_SILENT_AUDIO_TOAST

    # 2. Int16 digital silence (<= 2)
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    controller._phone_audio_chunks.append(np.array([0, 1, -2, 2, -1], dtype=np.int16))
    assert controller.finish_phone_audio_stream(commit=True) == AppState.IDLE.value
    assert stt.calls == []
    assert events[-1].message == PHONE_SILENT_AUDIO_TOAST

    # 3. Int16 Short.MIN_VALUE (-32768) must NOT overflow into false silence
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    controller._phone_audio_chunks.append(
        np.array([-32768, 0, 1000, -1000], dtype=np.int16)
    )
    assert controller.finish_phone_audio_stream(commit=True) == AppState.TRANSCRIBING.value
    assert controller.wait_until_idle(timeout=3.0)
    assert len(stt.calls) == 1

    # 4. Real float32 audio chunk proceeds to STT normally
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    real_pcm = np.sin(np.linspace(0, 20 * np.pi, 1600, dtype=np.float32)) * 0.25
    controller._phone_audio_chunks.append(real_pcm)
    assert controller.finish_phone_audio_stream(commit=True) == AppState.TRANSCRIBING.value
    assert controller.wait_until_idle(timeout=3.0)
    assert len(stt.calls) == 2


def test_bt_server_audio_end_zero_adpcm_skips_stt(
    base_config: DesktopConfig,
) -> None:
    controller, _recorder, stt, _injector, events = _make_controller(base_config)
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi")
    # All-zero IMA-ADPCM payload decodes to pure digital silence (zeros)
    zero_b64 = base64.b64encode(bytes(800)).decode("ascii")
    assert controller.append_phone_audio_chunk(
        seq=0, data_b64=zero_b64, predictor=0, step_index=0, samples=1600
    )
    assert controller.finish_phone_audio_stream(commit=True) == AppState.IDLE.value
    assert stt.calls == []
    assert events[-1].message == PHONE_SILENT_AUDIO_TOAST
