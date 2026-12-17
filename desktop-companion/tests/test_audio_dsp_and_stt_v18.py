"""Unit tests for v1.8.0 Audio DSP Pro, offline-first STT loading, timer & log UI."""

from __future__ import annotations

import math
from pathlib import Path
import sys

import numpy as np
import pytest

from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.audio_recorder import (
    AudioDspStats,
    SoundDeviceRecorder,
    apply_highpass_filter,
    enhance_speech_audio,
    list_input_devices,
    resample_audio_to_16k,
    soft_limit_samples,
)
from pockethid_desktop.config import (
    DEFAULT_WHISPER_INITIAL_PROMPT,
    DesktopConfig,
    RECOMMENDED_WHISPER_MODELS,
    load_config,
)
from pockethid_desktop.stt_engine import FasterWhisperEngine
from pockethid_desktop.ui_tray import (
    _format_whisper_model_display,
    _parse_whisper_model_display,
    format_recording_timer,
    open_desktop_log_file,
)
from conftest import FakeAudioRecorder, FakeTextInjector


def test_resample_audio_to_16k_48khz_exact_decimation_and_44100() -> None:
    # 1 second of 1 kHz sine at 48 kHz -> exact 16,000 samples preserving 1 kHz tone
    t48 = np.arange(48000, dtype=np.float32) / 48000.0
    sig48 = 0.5 * np.sin(2.0 * math.pi * 1000.0 * t48)
    out16 = resample_audio_to_16k(sig48, src_rate=48000, dst_rate=16000)
    assert out16.shape == (16000,)
    assert out16.dtype == np.float32
    assert float(np.max(np.abs(out16))) == pytest.approx(0.5, abs=0.05)

    # 1 second at 44.1 kHz -> 16,000 samples cleanly interpolated
    t44 = np.arange(44100, dtype=np.float32) / 44100.0
    sig44 = 0.4 * np.sin(2.0 * math.pi * 800.0 * t44)
    out_from_44 = resample_audio_to_16k(sig44, src_rate=44100, dst_rate=16000)
    assert out_from_44.shape == (16000,)
    assert float(np.max(np.abs(out_from_44))) == pytest.approx(0.4, abs=0.05)


def test_highpass_filter_removes_dc_and_preserves_speech_band() -> None:
    sr = 16000
    t = np.arange(sr, dtype=np.float32) / float(sr)
    # 0.35 DC offset + 1 kHz voice carrier (0.20 amplitude)
    sig = 0.35 + 0.20 * np.sin(2.0 * math.pi * 1000.0 * t)
    filtered = apply_highpass_filter(sig, sample_rate=sr, cutoff_hz=80.0)
    # Trim filter edge transients when checking steady-state DC & amplitude
    core = filtered[200:-200]
    assert abs(float(np.mean(core))) < 0.005
    assert float(np.max(np.abs(core))) == pytest.approx(0.20, abs=0.03)


def test_enhance_speech_audio_is_immune_to_mouse_click_spike_and_preserves_silence() -> None:
    sr = 16000
    t = np.arange(sr * 2, dtype=np.float32) / float(sr)  # 2 seconds
    # Quiet speech (0.04 amplitude @ 500 Hz) + ONE loud mouse-click spike (0.80)
    speech_with_click = (0.04 * np.sin(2.0 * math.pi * 500.0 * t)).astype(np.float32)
    speech_with_click[5000] = 0.80

    enhanced, stats = enhance_speech_audio(
        speech_with_click,
        sample_rate=sr,
        capture_rate=48000,
        device_label="Mic [Windows WASAPI]",
    )
    assert isinstance(stats, AudioDspStats)
    assert stats.capture_rate == 48000
    assert stats.output_rate == 16000
    # Old peak-only normalizer would have applied gain=1.0 because peak=0.80 > 0.25!
    # New speech-envelope AGC must boost quiet speech by >= 3.5x while soft-limiting the spike!
    assert stats.gain_applied >= 3.5
    assert float(np.max(np.abs(enhanced))) <= 1.0
    assert stats.post_rms > stats.raw_rms * 2.5

    # Pure near-silence (< 0.003 RMS) must NOT be amplified into loud hiss
    silence = np.full(sr, 0.0005, dtype=np.float32)
    _, sil_stats = enhance_speech_audio(silence, sample_rate=sr)
    assert sil_stats.gain_applied == 1.0

    # Soft limiter keeps values below knee linear and compresses spikes cleanly into [-1, 1]
    arr = np.array([0.0, 0.5, -0.5, 1.0, 2.5, -3.0], dtype=np.float32)
    limited = soft_limit_samples(arr, knee=0.85)
    assert float(limited[1]) == pytest.approx(0.5)
    assert float(limited[2]) == pytest.approx(-0.5)
    assert 0.85 < float(limited[3]) < 1.0
    assert 0.85 < float(limited[4]) <= 1.0
    assert -1.0 <= float(limited[5]) < -0.85


def test_list_input_devices_hides_wdmks_clutter_when_clean_apis_exist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeSD:
        @staticmethod
        def query_devices() -> list[dict[str, object]]:
            return [
                {"name": "Microphone Array", "max_input_channels": 2, "hostapi": 0},
                {"name": "Input ()", "max_input_channels": 2, "hostapi": 1},
                {"name": "PC Speaker", "max_input_channels": 2, "hostapi": 1},
            ]

        @staticmethod
        def query_hostapis() -> list[dict[str, object]]:
            return [{"name": "Windows WASAPI"}, {"name": "Windows WDM-KS"}]

    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSD)
    devs = list_input_devices()
    assert devs == [(0, "Microphone Array")]


def test_wasapi_recorder_opens_native_48khz_and_resamples_to_16khz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened_rates: list[int] = []

    class _FakeStream:
        def __init__(self, *, samplerate: int, callback: object, **_kwargs: object) -> None:
            if samplerate == 16000:
                raise RuntimeError("Invalid sample rate [PaErrorCode -9997]")
            opened_rates.append(samplerate)
            self._cb = callback

        def start(self) -> None:
            # Push 0.5s of 48 kHz mono float32 tone
            t = np.arange(24000, dtype=np.float32) / 48000.0
            chunk = (0.05 * np.sin(2.0 * math.pi * 600.0 * t)).reshape(-1, 1)
            self._cb(chunk, 24000, None, None)

        def stop(self) -> None:
            return None

        def close(self) -> None:
            return None

    class _FakeSD:
        InputStream = _FakeStream

        @staticmethod
        def query_hostapis() -> list[dict[str, object]]:
            return [{"name": "Windows WASAPI", "default_input_device": 0}]

        @staticmethod
        def query_devices(device: object = None, kind: object = None) -> object:
            dev = {
                "name": "Intel Mic Array",
                "max_input_channels": 2,
                "default_samplerate": 48000.0,
                "hostapi": 0,
            }
            if device is not None or kind is not None:
                return dev
            return [dev]

    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSD)
    rec = SoundDeviceRecorder(sample_rate=16000)
    rec.start()
    wav_bytes = rec.stop()
    assert opened_rates == [48000]
    assert len(wav_bytes) > 44
    assert rec.last_capture_stats is not None
    assert rec.last_capture_stats.capture_rate == 48000
    assert rec.last_capture_stats.output_rate == 16000
    assert rec.last_capture_stats.duration_s == pytest.approx(0.5, abs=0.05)


def test_offline_first_model_loading_and_fallback_and_prewarm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, bool]] = []

    class _CachedOnlyWhisper:
        class WhisperModel:
            def __init__(
                self, model_size: str, *, local_files_only: bool = False, **_kwargs: object
            ) -> None:
                calls.append((model_size, local_files_only))
                if local_files_only and model_size == "uncached-model":
                    raise FileNotFoundError("not in local cache")

    monkeypatch.setitem(sys.modules, "faster_whisper", _CachedOnlyWhisper)

    # 1. Cached model loads strictly offline with ZERO network fallback
    eng_cached = FasterWhisperEngine(model_size="large-v3")
    assert eng_cached.prewarm_if_cached() is True
    assert eng_cached.is_loaded is True
    assert calls == [("large-v3", True)]

    # 2. Uncached model: prewarm_if_cached() returns False and NEVER downloads
    calls.clear()
    eng_miss = FasterWhisperEngine(model_size="uncached-model")
    assert eng_miss.prewarm_if_cached() is False
    assert eng_miss.is_loaded is False
    assert calls == [("uncached-model", True)]

    # 3. Real transcribe/get_model retries with local_files_only=False on cache miss
    calls.clear()
    loaded = eng_miss._get_model()
    assert loaded is not None
    assert calls == [("uncached-model", True), ("uncached-model", False)]


def test_custom_vi_en_prompt_config_controller_and_timer_helpers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Env override for custom prompt
    cfg = load_config(
        config_path=tmp_path / "missing.json",
        env={"POCKETHID_WHISPER_PROMPT": "test, PC, PocketHID, Kubernetes"},
    )
    assert cfg.whisper_initial_prompt == "test, PC, PocketHID, Kubernetes"
    assert DEFAULT_WHISPER_INITIAL_PROMPT != ""
    assert "large-v3" in RECOMMENDED_WHISPER_MODELS
    assert _parse_whisper_model_display(_format_whisper_model_display("large-v3")) == "large-v3"

    # Controller updates prompt live on FasterWhisperEngine and persists it
    engine = FasterWhisperEngine(model_size="large-v3")
    ctrl = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, whisper_model="large-v3"),
        recorder=FakeAudioRecorder(),
        stt_engine=engine,
        injector=FakeTextInjector(),
        config_path=tmp_path / "cfg.json",
    )
    ctrl.set_whisper_initial_prompt("Tiếng Việt + Docker, FastAPI", persist=True)
    assert engine.initial_prompt == "Tiếng Việt + Docker, FastAPI"
    assert ctrl.get_status()["whisper_initial_prompt"] == "Tiếng Việt + Docker, FastAPI"

    # Recording timer formatter
    assert format_recording_timer("pc", 0.0) == "⏹ PC 00:00"
    assert format_recording_timer("pc", 65.8) == "⏹ PC 01:05"
    assert format_recording_timer("phone", 12.2) == "⏹ ĐT 00:12"

    # Open log helper creates missing log file and invokes os.startfile
    opened: list[str] = []
    monkeypatch.setattr("pockethid_desktop.ui_tray.os.startfile", opened.append, raising=False)
    fake_log = tmp_path / "nested" / "desktop.log"
    assert open_desktop_log_file(fake_log) is True
    assert fake_log.exists()
    assert opened == [str(fake_log)]
