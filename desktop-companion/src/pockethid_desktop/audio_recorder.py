"""PC microphone audio capture and 16-bit PCM WAV encoding.

Provides an ``AudioRecorder`` protocol for dependency injection and unit testing,
plus ``SoundDeviceRecorder`` capturing 16 kHz mono float32 audio via ``sounddevice``.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
import io
import logging
import math
import sys
import threading
from typing import Any, Callable, Protocol, Sequence, runtime_checkable
import wave

from pockethid_desktop.config import (
    DEFAULT_MAX_RECORD_SECONDS,
    DEFAULT_SAMPLE_RATE,
    MAX_RECORD_SECONDS,
    MAX_SAMPLE_RATE,
    MIN_RECORD_SECONDS,
    MIN_SAMPLE_RATE,
)

logger = logging.getLogger(__name__)

QUIET_PEAK_MIN: float = 0.005
QUIET_PEAK_MAX: float = 0.25
NORMALIZE_TARGET_PEAK: float = 0.7
NORMALIZE_MAX_GAIN: float = 6.0

HIGHPASS_CUTOFF_HZ: float = 80.0
HIGHPASS_FIR_TAPS: int = 101
RESAMPLE_FIR_TAPS: int = 31
AGC_TARGET_SPEECH_RMS: float = 0.14
AGC_SILENCE_RMS_FLOOR: float = 0.003
AGC_MAX_GAIN: float = 10.0
SOFT_LIMIT_KNEE: float = 0.85


@dataclass(frozen=True)
class AudioDspStats:
    """Diagnostic telemetry for a single PC microphone capture & DSP pass."""

    duration_s: float
    capture_rate: int
    output_rate: int
    raw_rms: float
    raw_peak: float
    post_rms: float
    post_peak: float
    gain_applied: float
    device_label: str = ""


def list_input_devices() -> list[tuple[int, str]]:
    """Return available ``(device_index, display_name)`` microphone input devices.

    Safely queries ``sounddevice.query_devices()`` and keeps only devices with
    ``max_input_channels > 0``. Duplicate device names across host APIs (e.g.
    DirectSound vs WASAPI) are disambiguated with ``[<HostAPI>]`` suffixes.
    Returns ``[]`` gracefully if ``sounddevice`` is unavailable or fails.
    """
    try:
        import sounddevice as sd

        devices = sd.query_devices()
    except Exception:
        logger.debug("Could not query audio input devices", exc_info=True)
        return []

    hostapis: list[Any] = []
    try:
        hostapis = list(sd.query_hostapis())
    except Exception:
        hostapis = []

    raw_entries: list[tuple[int, str, str]] = []
    for idx, dev in enumerate(devices):
        try:
            max_in = int(dev.get("max_input_channels", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if max_in <= 0:
            continue
        clean_name = " ".join(str(dev.get("name", f"Input {idx}")).split())
        if not clean_name:
            clean_name = f"Input {idx}"
        api_label = ""
        api_idx = dev.get("hostapi")
        if isinstance(api_idx, int) and 0 <= api_idx < len(hostapis):
            api_label = " ".join(str(hostapis[api_idx].get("name", "")).split())
        raw_entries.append((idx, clean_name, api_label))

    # Hide low-level WDM-KS kernel entries (which include loopback/unnamed nodes)
    # whenever clean WASAPI / DirectSound / MME input devices are available.
    non_wdmks = [e for e in raw_entries if "wdm-ks" not in e[2].lower()]
    filtered_entries = non_wdmks if non_wdmks else raw_entries

    name_counts: dict[str, int] = {}
    for _idx, clean_name, _api_label in filtered_entries:
        name_counts[clean_name] = name_counts.get(clean_name, 0) + 1

    result: list[tuple[int, str]] = []
    for idx, clean_name, api_label in filtered_entries:
        if name_counts[clean_name] > 1 and api_label:
            result.append((idx, f"{clean_name} [{api_label}]"))
        else:
            result.append((idx, clean_name))
    return result


def _select_preferred_wasapi_default_device() -> tuple[int, str] | None:
    """Return Windows WASAPI default input ``(index, label)`` when available.

    Windows WASAPI engages hardware DSP (e.g. Intel Smart Sound / Realtek
    beamforming and noise suppression) and avoids legacy MME 44.1 kHz resampling.
    Returns ``None`` on non-Windows platforms or when no WASAPI input exists.
    """
    if sys.platform != "win32":
        return None
    try:
        import sounddevice as sd

        hostapis = list(sd.query_hostapis())
        devices = list(sd.query_devices())
    except Exception:
        return None

    for api in hostapis:
        api_name = str(api.get("name", ""))
        if "wasapi" not in api_name.lower():
            continue
        default_idx = api.get("default_input_device", -1)
        if not isinstance(default_idx, int) or not (0 <= default_idx < len(devices)):
            continue
        dev = devices[default_idx]
        if int(dev.get("max_input_channels", 0)) <= 0:
            continue
        clean_name = " ".join(str(dev.get("name", f"Input {default_idx}")).split())
        return default_idx, f"{clean_name} [Windows WASAPI]"
    return None


def _query_device_meta(device: int | str | None) -> tuple[int | None, bool, str]:
    """Return ``(native_sample_rate, is_wasapi, label)`` for a PortAudio device."""
    try:
        import sounddevice as sd

        info = sd.query_devices(device, "input")
        native_sr = int(round(float(info.get("default_samplerate", 0)))) or None
        clean_name = " ".join(str(info.get("name", "Default Input")).split())
        api_name = ""
        api_idx = info.get("hostapi")
        if isinstance(api_idx, int):
            apis = list(sd.query_hostapis())
            if 0 <= api_idx < len(apis):
                api_name = str(apis[api_idx].get("name", ""))
        is_wasapi = "wasapi" in api_name.lower()
        label = f"{clean_name} [{api_name}]" if api_name else clean_name
        return native_sr, is_wasapi, label
    except Exception:
        return None, False, str(device or "default")


def _resolve_input_device(device: int | str | None) -> int | str | None:
    """Resolve configured audio input device specifier into a PortAudio device id/name."""
    if device is None:
        return None
    if isinstance(device, int) and not isinstance(device, bool):
        return device
    text = str(device).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)

    # Match exact display label returned by list_input_devices() first so duplicate
    # device names across DirectSound/WASAPI always open the chosen device index.
    available = list_input_devices()
    for idx, display_name in available:
        if display_name == text:
            return idx

    # Match prefix "<idx>: ..." if provided in indexed display form
    colon_pos = text.find(":")
    if colon_pos > 0 and text[:colon_pos].strip().isdigit():
        candidate_idx = int(text[:colon_pos].strip())
        if any(idx == candidate_idx for idx, _ in available):
            return candidate_idx

    # Case-insensitive fallback match against detected input devices
    lowered = text.lower()
    for idx, display_name in available:
        if lowered in display_name.lower():
            return idx

    return text


def normalize_quiet_audio(samples: Sequence[float] | Any) -> Any:
    """Gently boost quiet laptop microphone audio without amplifying silence or clipping.

    If peak absolute amplitude lies in ``[0.005, 0.25]``, scales samples toward a
    target peak of ``0.7`` capped at ``6.0x`` maximum gain. Pure silence
    (``peak < 0.005``) and already-loud speech (``peak > 0.25``) are returned
    unchanged.
    """
    if hasattr(samples, "dtype") and hasattr(samples, "size"):
        import numpy as np

        arr = np.asarray(samples, dtype=np.float32)
        if arr.size == 0:
            return arr
        peak = float(np.max(np.abs(arr)))
        if QUIET_PEAK_MIN <= peak <= QUIET_PEAK_MAX:
            gain = min(NORMALIZE_MAX_GAIN, NORMALIZE_TARGET_PEAK / peak)
            return np.clip(arr * gain, -1.0, 1.0).astype(np.float32, copy=False)
        return arr

    sample_list = [float(s) for s in samples]
    if not sample_list:
        return sample_list
    peak = max(abs(s) for s in sample_list)
    if QUIET_PEAK_MIN <= peak <= QUIET_PEAK_MAX:
        gain = min(NORMALIZE_MAX_GAIN, NORMALIZE_TARGET_PEAK / peak)
        return [max(-1.0, min(1.0, s * gain)) for s in sample_list]
    return sample_list


def resample_audio_to_16k(
    samples: Any,
    src_rate: int,
    dst_rate: int = DEFAULT_SAMPLE_RATE,
) -> Any:
    """Cleanly resample mono float32 audio to ``dst_rate`` using anti-aliasing FIR.

    Supports exact integer decimation (e.g. Windows WASAPI 48 kHz -> 16 kHz = 3:1)
    and arbitrary rational ratios (e.g. 44.1 kHz -> 16 kHz) in pure NumPy.
    """
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0 or src_rate == dst_rate:
        return arr
    if src_rate <= 0 or dst_rate <= 0:
        raise ValueError(f"Sample rates must be positive, got {src_rate} -> {dst_rate}.")

    work = arr
    if dst_rate < src_rate and arr.size >= RESAMPLE_FIR_TAPS:
        # Linear-phase Hann-windowed low-pass FIR anti-aliasing filter
        cutoff = 0.45 * (dst_rate / float(src_rate))
        half = (RESAMPLE_FIR_TAPS - 1) / 2.0
        n = np.arange(RESAMPLE_FIR_TAPS, dtype=np.float64) - half
        lp = 2.0 * cutoff * np.sinc(2.0 * cutoff * n) * np.hanning(RESAMPLE_FIR_TAPS)
        lp_sum = float(np.sum(lp))
        if lp_sum != 0.0:
            lp /= lp_sum
        work = np.convolve(arr, lp.astype(np.float32), mode="same").astype(
            np.float32, copy=False
        )

    if src_rate > dst_rate and src_rate % dst_rate == 0:
        factor = src_rate // dst_rate
        return np.ascontiguousarray(work[::factor], dtype=np.float32)

    out_len = max(1, int(round(arr.size * (dst_rate / float(src_rate)))))
    src_x = np.arange(work.size, dtype=np.float64)
    dst_x = np.linspace(0.0, float(work.size - 1), num=out_len, dtype=np.float64)
    return np.interp(dst_x, src_x, work).astype(np.float32)


def apply_highpass_filter(
    samples: Any,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    cutoff_hz: float = HIGHPASS_CUTOFF_HZ,
) -> Any:
    """Remove DC offset and low-frequency fan/desk rumble (< ``cutoff_hz``) via FIR."""
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return arr

    centered = (arr - float(np.mean(arr))).astype(np.float32, copy=False)
    if cutoff_hz <= 0 or sample_rate <= 0 or centered.size < HIGHPASS_FIR_TAPS:
        return centered

    norm_fc = min(0.45, cutoff_hz / float(sample_rate))
    half = (HIGHPASS_FIR_TAPS - 1) / 2.0
    n = np.arange(HIGHPASS_FIR_TAPS, dtype=np.float64) - half
    lp = 2.0 * norm_fc * np.sinc(2.0 * norm_fc * n) * np.hanning(HIGHPASS_FIR_TAPS)
    lp_sum = float(np.sum(lp))
    if lp_sum != 0.0:
        lp /= lp_sum
    hp = -lp
    hp[HIGHPASS_FIR_TAPS // 2] += 1.0
    return np.convolve(centered, hp.astype(np.float32), mode="same").astype(
        np.float32, copy=False
    )


def soft_limit_samples(samples: Any, knee: float = SOFT_LIMIT_KNEE) -> Any:
    """Smoothly compress transient spikes above ``knee`` without harsh clipping."""
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32)
    if arr.size == 0:
        return arr
    abs_arr = np.abs(arr)
    mask = abs_arr > knee
    if not np.any(mask):
        return arr
    out = arr.copy()
    headroom = max(1e-4, 1.0 - knee)
    excess = (abs_arr[mask] - knee) / headroom
    out[mask] = np.sign(arr[mask]) * (knee + headroom * np.tanh(excess))
    return out.astype(np.float32, copy=False)


def enhance_speech_audio(
    samples: Any,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    *,
    capture_rate: int | None = None,
    device_label: str = "",
) -> tuple[Any, AudioDspStats]:
    """Run full PC-mic speech DSP: 80 Hz high-pass, spike-immune RMS AGC, soft limiter.

    Unlike single-sample peak normalization, measures active 20 ms speech-frame RMS
    so an isolated mouse click or desk tap NEVER prevents quiet speech from being
    boosted to Whisper/PhoWhisper's optimal level.
    """
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    cap_sr = int(capture_rate or sample_rate)
    if arr.size == 0:
        empty_stats = AudioDspStats(
            duration_s=0.0,
            capture_rate=cap_sr,
            output_rate=sample_rate,
            raw_rms=0.0,
            raw_peak=0.0,
            post_rms=0.0,
            post_peak=0.0,
            gain_applied=1.0,
            device_label=device_label,
        )
        return arr, empty_stats

    raw_rms = float(math.sqrt(float(np.mean(arr * arr))))
    raw_peak = float(np.max(np.abs(arr)))

    filtered = apply_highpass_filter(arr, sample_rate=sample_rate)

    # Frame-based active speech RMS (20 ms windows) immune to isolated click spikes
    frame_len = max(1, sample_rate // 50)
    n_frames = filtered.size // frame_len
    if n_frames >= 1:
        framed = filtered[: n_frames * frame_len].reshape(n_frames, frame_len)
        frame_rms = np.sqrt(np.mean(framed * framed, axis=1))
        p95 = float(np.percentile(frame_rms, 95))
        active_thresh = max(0.004, 0.25 * p95)
        active_frames = frame_rms[frame_rms >= active_thresh]
        speech_rms = (
            float(np.percentile(active_frames, 75))
            if active_frames.size > 0
            else p95
        )
    else:
        speech_rms = float(math.sqrt(float(np.mean(filtered * filtered))))

    gain = 1.0
    if speech_rms >= AGC_SILENCE_RMS_FLOOR:
        desired = AGC_TARGET_SPEECH_RMS / speech_rms
        if desired > 1.05:
            gain = min(AGC_MAX_GAIN, desired)

    if gain > 1.0:
        enhanced = soft_limit_samples(filtered * np.float32(gain), knee=SOFT_LIMIT_KNEE)
    else:
        enhanced = np.clip(filtered, -1.0, 1.0).astype(np.float32, copy=False)

    post_rms = float(math.sqrt(float(np.mean(enhanced * enhanced))))
    post_peak = float(np.max(np.abs(enhanced)))
    stats = AudioDspStats(
        duration_s=round(float(enhanced.size) / float(sample_rate), 3),
        capture_rate=cap_sr,
        output_rate=sample_rate,
        raw_rms=round(raw_rms, 5),
        raw_peak=round(raw_peak, 5),
        post_rms=round(post_rms, 5),
        post_peak=round(post_peak, 5),
        gain_applied=round(gain, 2),
        device_label=device_label,
    )
    return enhanced, stats


@runtime_checkable
class AudioRecorder(Protocol):
    """Protocol for audio recording components."""

    @property
    def is_recording(self) -> bool:
        """Return True while audio capture is active."""
        ...

    def start(self) -> None:
        """Begin capturing microphone audio."""
        ...

    def stop(self) -> bytes:
        """Stop capturing and return encoded 16-bit PCM WAV bytes."""
        ...

    def cancel(self) -> None:
        """Abort recording and discard buffered audio."""
        ...


def encode_pcm16_wav(
    samples: Sequence[float] | Any,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    channels: int = 1,
) -> bytes:
    """Encode normalized float audio samples (``[-1.0, 1.0]``) to 16-bit PCM WAV bytes.

    Supports both ``numpy.ndarray`` and standard Python float sequences so callers
    and unit tests do not strictly require ``numpy`` to encode WAV fixtures.

    Args:
        samples: Mono float audio samples in ``[-1.0, 1.0]``.
        sample_rate: Audio sample rate in Hz.
        channels: Channel count (must be 1 for mono dictation).

    Returns:
        Complete RIFF/WAVE file bytes (16-bit signed little-endian PCM).
    """
    if not (MIN_SAMPLE_RATE <= sample_rate <= MAX_SAMPLE_RATE):
        raise ValueError(
            f"sample_rate must be between {MIN_SAMPLE_RATE} and {MAX_SAMPLE_RATE}."
        )
    if channels != 1:
        raise ValueError(f"Only mono (channels=1) is supported, got {channels}.")

    pcm_bytes: bytes
    if hasattr(samples, "dtype") and hasattr(samples, "tobytes"):
        # Fast path for numpy.ndarray without requiring top-level numpy import
        import numpy as np

        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        clipped = np.clip(arr, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype("<i2")
        pcm_bytes = pcm16.tobytes()
    else:
        pcm_arr = array("h")
        for sample in samples:
            clamped = max(-1.0, min(1.0, float(sample)))
            pcm_arr.append(int(round(clamped * 32767.0)))
        if pcm_arr.itemsize != 2:
            raise RuntimeError("Unexpected 16-bit integer width on host platform.")
        import sys

        if sys.byteorder != "little":
            pcm_arr.byteswap()
        pcm_bytes = pcm_arr.tobytes()

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buffer.getvalue()


class SoundDeviceRecorder:
    """Microphone recorder capturing 16 kHz mono float32 audio via ``sounddevice``."""

    def __init__(
        self,
        *,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        channels: int = 1,
        max_record_seconds: int = DEFAULT_MAX_RECORD_SECONDS,
        on_level: Callable[[float], None] | None = None,
        on_chunk: Callable[[Any, int], None] | None = None,
        on_max_duration: Callable[[], None] | None = None,
        device: int | str | None = None,
    ) -> None:
        """Initialize the microphone recorder.

        Args:
            sample_rate: Sampling rate in Hz (default 16000 for Whisper).
            channels: Number of channels (must be 1).
            max_record_seconds: Maximum capture length before auto-stopping (5..120).
            on_level: Optional callback receiving normalized RMS amplitude (0.0..1.0).
            on_max_duration: Optional callback triggered asynchronously when
                ``max_record_seconds`` is reached (e.g. to trigger controller stop).
            device: Optional ``sounddevice`` input device index or name.
        """
        if not (MIN_SAMPLE_RATE <= sample_rate <= MAX_SAMPLE_RATE):
            raise ValueError(
                f"sample_rate must be between {MIN_SAMPLE_RATE} and {MAX_SAMPLE_RATE}."
            )
        if channels != 1:
            raise ValueError("Only mono recording (channels=1) is supported.")
        if not (MIN_RECORD_SECONDS <= max_record_seconds <= MAX_RECORD_SECONDS):
            raise ValueError(
                f"max_record_seconds must be between {MIN_RECORD_SECONDS} and "
                f"{MAX_RECORD_SECONDS}, got {max_record_seconds}."
            )

        self.sample_rate = sample_rate
        self.channels = channels
        self.max_record_seconds = max_record_seconds
        self.on_level = on_level
        self.on_chunk = on_chunk
        self.on_max_duration = on_max_duration
        self.device = device

        self._lock = threading.Lock()
        self._stream: Any = None
        self._chunks: list[Any] = []
        self._captured_frames: int = 0
        self._capture_sample_rate: int = sample_rate
        self._active_device_label: str = ""
        self._max_frames: int = sample_rate * max_record_seconds
        self._recording: bool = False
        self._max_triggered: bool = False
        self.last_capture_stats: AudioDspStats | None = None

    @property
    def is_recording(self) -> bool:
        """Return True while the microphone stream is actively recording."""
        with self._lock:
            return self._recording

    def start(self) -> None:
        """Open and start the ``sounddevice.InputStream``."""
        with self._lock:
            if self._recording:
                raise RuntimeError("Recorder is already recording.")

            try:
                import numpy as np
                import sounddevice as sd
            except ImportError as exc:
                raise RuntimeError(
                    "sounddevice and numpy are required for PC microphone capture. "
                    "Install them with: pip install sounddevice numpy"
                ) from exc

            self._chunks = []
            self._captured_frames = 0
            self._max_triggered = False

            def _audio_callback(
                indata: Any, frames: int, _time_info: Any, status: Any
            ) -> None:
                if status:
                    logger.warning("Audio input status: %s", status)

                chunk = np.array(indata[:, 0], dtype=np.float32, copy=True)
                rms = float(math.sqrt(float(np.mean(chunk * chunk)))) if frames > 0 else 0.0

                should_notify_max = False
                with self._lock:
                    if not self._recording:
                        return
                    self._chunks.append(chunk)
                    self._captured_frames += frames
                    if (
                        self._captured_frames >= self._max_frames
                        and not self._max_triggered
                    ):
                        self._max_triggered = True
                        should_notify_max = True

                if self.on_level is not None:
                    try:
                        self.on_level(min(1.0, max(0.0, rms)))
                    except Exception:
                        logger.exception("Error inside on_level callback")

                if self.on_chunk is not None:
                    try:
                        self.on_chunk(chunk, self._capture_sample_rate)
                    except Exception:
                        logger.debug("Error inside on_chunk callback", exc_info=True)

                if should_notify_max:
                    # Dispatch outside the PortAudio callback thread to avoid deadlock.
                    threading.Thread(
                        target=self._handle_max_duration_reached,
                        name="pockethid-max-duration",
                        daemon=True,
                    ).start()

            resolved_device = _resolve_input_device(self.device)
            used_wasapi_auto = False
            if resolved_device is None:
                wasapi_pref = _select_preferred_wasapi_default_device()
                if wasapi_pref is not None:
                    resolved_device = wasapi_pref[0]
                    used_wasapi_auto = True

            native_sr, is_wasapi, dev_label = _query_device_meta(resolved_device)

            # Build ordered open attempts:
            # - For Windows WASAPI devices, open at native sample rate first (e.g. 48 kHz)
            #   so PortAudio never rejects 16 kHz with PaErrorCode -9997.
            # - For other devices, try target sample_rate first, then native rate.
            attempts: list[tuple[int | str | None, int]] = []
            if is_wasapi and native_sr and native_sr != self.sample_rate:
                attempts.append((resolved_device, native_sr))
                attempts.append((resolved_device, self.sample_rate))
            else:
                attempts.append((resolved_device, self.sample_rate))
                if native_sr and native_sr != self.sample_rate:
                    attempts.append((resolved_device, native_sr))
            if used_wasapi_auto:
                attempts.append((None, self.sample_rate))

            # Mark recording active while holding lock, then start PortAudio stream
            # outside self._lock so synchronous/immediate audio callbacks never deadlock.
            self._recording = True

        stream = None
        chosen_sr = self.sample_rate
        chosen_label = dev_label
        last_exc: Exception | None = None
        for cand_dev, cand_sr in attempts:
            candidate = None
            try:
                with self._lock:
                    self._chunks = []
                    self._captured_frames = 0
                    self._max_triggered = False
                    self._capture_sample_rate = cand_sr
                    self._max_frames = cand_sr * self.max_record_seconds
                candidate = sd.InputStream(
                    samplerate=cand_sr,
                    channels=self.channels,
                    dtype="float32",
                    device=cand_dev,
                    callback=_audio_callback,
                )
                candidate.start()
                stream = candidate
                chosen_sr = cand_sr
                if cand_dev is None and used_wasapi_auto:
                    _, _, chosen_label = _query_device_meta(None)
                break
            except Exception as exc:
                last_exc = exc
                if candidate is not None:
                    try:
                        candidate.close()
                    except Exception:
                        pass
                logger.debug(
                    "InputStream open failed (device=%r, sr=%d): %s",
                    cand_dev,
                    cand_sr,
                    exc,
                )

        if stream is None:
            with self._lock:
                self._recording = False
                self._chunks = []
                self._captured_frames = 0
            assert last_exc is not None
            raise last_exc

        with self._lock:
            self._stream = stream
            self._capture_sample_rate = chosen_sr
            self._active_device_label = chosen_label
            self._max_frames = chosen_sr * self.max_record_seconds

        logger.info(
            "Started PC mic capture: device=%r capture_sr=%dHz target_sr=%dHz",
            chosen_label,
            chosen_sr,
            self.sample_rate,
        )

    def _handle_max_duration_reached(self) -> None:
        logger.info("Reached max recording duration (%ss).", self.max_record_seconds)
        if self.on_max_duration is not None:
            try:
                self.on_max_duration()
            except Exception:
                logger.exception("Error inside on_max_duration callback")
        else:
            # Close stream safely if no controller callback was wired.
            self._close_stream_only()

    def _close_stream_only(self) -> None:
        with self._lock:
            stream = self._stream
            self._stream = None
            self._recording = False
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

    def stop(self) -> bytes:
        """Stop capturing audio and return 16-bit PCM WAV bytes.

        Returns:
            Encoded WAV bytes (may contain 0 audio frames if stopped immediately).

        Raises:
            RuntimeError: If the recorder is not currently recording.
        """
        with self._lock:
            if not self._recording and not self._chunks:
                raise RuntimeError("Recorder is not currently recording.")
            stream = self._stream
            self._stream = None
            self._recording = False
            chunks = list(self._chunks)
            self._chunks = []
            self._captured_frames = 0
            capture_sr = self._capture_sample_rate
            device_label = self._active_device_label

        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

        if not chunks:
            self.last_capture_stats = AudioDspStats(
                duration_s=0.0,
                capture_rate=capture_sr,
                output_rate=self.sample_rate,
                raw_rms=0.0,
                raw_peak=0.0,
                post_rms=0.0,
                post_peak=0.0,
                gain_applied=1.0,
                device_label=device_label,
            )
            return encode_pcm16_wav([], sample_rate=self.sample_rate)

        import numpy as np

        combined = np.concatenate(chunks)
        resampled = resample_audio_to_16k(
            combined, src_rate=capture_sr, dst_rate=self.sample_rate
        )
        enhanced, stats = enhance_speech_audio(
            resampled,
            sample_rate=self.sample_rate,
            capture_rate=capture_sr,
            device_label=device_label,
        )
        self.last_capture_stats = stats
        return encode_pcm16_wav(enhanced, sample_rate=self.sample_rate)

    def cancel(self) -> None:
        """Stop capturing and discard all buffered audio (idempotent)."""
        with self._lock:
            stream = self._stream
            self._stream = None
            self._recording = False
            self._chunks = []
            self._captured_frames = 0

        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
