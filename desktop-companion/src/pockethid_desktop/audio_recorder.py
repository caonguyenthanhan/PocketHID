"""PC microphone audio capture and 16-bit PCM WAV encoding.

Provides an ``AudioRecorder`` protocol for dependency injection and unit testing,
plus ``SoundDeviceRecorder`` capturing 16 kHz mono float32 audio via ``sounddevice``.
"""

from __future__ import annotations

from array import array
import io
import logging
import math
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
    name_counts: dict[str, int] = {}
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
        name_counts[clean_name] = name_counts.get(clean_name, 0) + 1

    result: list[tuple[int, str]] = []
    for idx, clean_name, api_label in raw_entries:
        if name_counts[clean_name] > 1 and api_label:
            result.append((idx, f"{clean_name} [{api_label}]"))
        else:
            result.append((idx, clean_name))
    return result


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
        self.on_max_duration = on_max_duration
        self.device = device

        self._lock = threading.Lock()
        self._stream: Any = None
        self._chunks: list[Any] = []
        self._captured_frames: int = 0
        self._max_frames: int = sample_rate * max_record_seconds
        self._recording: bool = False
        self._max_triggered: bool = False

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

                if should_notify_max:
                    # Dispatch outside the PortAudio callback thread to avoid deadlock.
                    threading.Thread(
                        target=self._handle_max_duration_reached,
                        name="pockethid-max-duration",
                        daemon=True,
                    ).start()

            resolved_device = _resolve_input_device(self.device)
            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                device=resolved_device,
                callback=_audio_callback,
            )
            stream.start()
            self._stream = stream
            self._recording = True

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

        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

        if not chunks:
            return encode_pcm16_wav([], sample_rate=self.sample_rate)

        import numpy as np

        combined = np.concatenate(chunks)
        normalized = normalize_quiet_audio(combined)
        return encode_pcm16_wav(normalized, sample_rate=self.sample_rate)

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
