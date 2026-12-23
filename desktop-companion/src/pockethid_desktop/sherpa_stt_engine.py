"""Lightweight Vietnamese offline/chunked STT backend powered by ``sherpa-onnx`` Zipformer.

Supports the quantized ``sherpa-onnx-zipformer-vi-30M-int8-2026-02-09`` transducer
model (~30M params, trained on ~6,000 hours of Vietnamese speech). Because it runs
far faster on CPU than Whisper, pairing it with ``EnergyVadSegmenter`` (pause
splitting + ~1.5s preview windows) delivers near-real-time Live Text with low RAM
and CPU overhead.

The ``sherpa-onnx`` Python package and model archive are loaded lazily so the app
keeps working cleanly (falling back to ``faster-whisper``) when either is absent.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
import tarfile
import threading
import time
from typing import Any, Callable
import urllib.request
import wave

import numpy as np

from pockethid_desktop.stt_engine import SttResult

logger = logging.getLogger(__name__)

SHERPA_VI_MODEL_NAME: str = "sherpa-onnx-zipformer-vi-30M-int8-2026-02-09"
SHERPA_VI_MODEL_URL: str = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    f"{SHERPA_VI_MODEL_NAME}.tar.bz2"
)
REQUIRED_MODEL_FILES: tuple[str, ...] = (
    "encoder.int8.onnx",
    "decoder.onnx",
    "joiner.int8.onnx",
    "tokens.txt",
)


def default_sherpa_models_root() -> Path:
    """Return ``~/.pockethid/models`` directory for downloaded ONNX speech models."""
    return Path.home() / ".pockethid" / "models"


def resolve_sherpa_model_dir(
    model_name: str = SHERPA_VI_MODEL_NAME,
    *,
    models_root: Path | None = None,
) -> Path:
    """Return the local directory where ``model_name`` is stored."""
    root = models_root if models_root is not None else default_sherpa_models_root()
    return root / model_name


def is_sherpa_package_installed() -> bool:
    """Return True if the optional ``sherpa_onnx`` Python runtime is importable."""
    try:
        import sherpa_onnx  # type: ignore[import-not-found]  # noqa: F401

        return True
    except Exception:
        return False


def is_sherpa_model_ready(model_dir: Path | None = None) -> bool:
    """Return True if all required Zipformer int8 model files exist locally."""
    target = model_dir if model_dir is not None else resolve_sherpa_model_dir()
    if not target.is_dir():
        return False
    return all((target / rel).is_file() for rel in REQUIRED_MODEL_FILES)


def download_sherpa_vi_model(
    *,
    models_root: Path | None = None,
    url: str = SHERPA_VI_MODEL_URL,
    progress_cb: Callable[[int, int], None] | None = None,
    timeout_s: float = 120.0,
) -> Path:
    """Download and safely extract the Vietnamese Zipformer 30M int8 model archive."""
    root = models_root if models_root is not None else default_sherpa_models_root()
    root.mkdir(parents=True, exist_ok=True)
    target_dir = root / SHERPA_VI_MODEL_NAME
    if is_sherpa_model_ready(target_dir):
        return target_dir

    archive_path = root / f".{SHERPA_VI_MODEL_NAME}.tar.bz2.part"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PocketHID-Desktop"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with archive_path.open("wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)

        root_resolved = root.resolve()
        with tarfile.open(archive_path, mode="r:bz2") as tf:
            for member in tf.getmembers():
                dest = (root / member.name).resolve()
                if not str(dest).startswith(str(root_resolved)):
                    raise ValueError(f"Unsafe archive entry blocked: {member.name!r}")
                if member.issym() or member.islnk():
                    raise ValueError(f"Symlink archive entry blocked: {member.name!r}")
            tf.extractall(path=root)
    finally:
        try:
            archive_path.unlink(missing_ok=True)
        except OSError:
            pass

    if not is_sherpa_model_ready(target_dir):
        raise RuntimeError(
            f"Downloaded archive did not contain required files in {target_dir}"
        )
    return target_dir


def _decode_wav_to_float32_mono(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    """Decode PCM16 WAV bytes into mono float32 samples in ``[-1.0, 1.0]``."""
    if not wav_bytes:
        return np.zeros(0, dtype=np.float32), 16000
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = int(wf.getframerate())
        channels = max(1, int(wf.getnchannels()))
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros(0, dtype=np.float32), sr
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return pcm, sr


class SherpaZipformerEngine:
    """Thread-safe ``SpeechToTextEngine`` backed by ``sherpa-onnx`` Zipformer Vi 30M int8."""

    def __init__(
        self,
        *,
        model_dir: Path | None = None,
        num_threads: int = 2,
        recognizer_factory: Callable[[Path, int], Any] | None = None,
    ) -> None:
        self._model_dir = model_dir if model_dir is not None else resolve_sherpa_model_dir()
        self._num_threads = max(1, int(num_threads))
        self._recognizer_factory = recognizer_factory
        self._lock = threading.Lock()
        self._recognizer: Any | None = None
        self.name = f"sherpa-onnx:{self._model_dir.name}"

    @property
    def model_dir(self) -> Path:
        return self._model_dir

    @property
    def is_loaded(self) -> bool:
        with self._lock:
            return self._recognizer is not None

    @property
    def is_ready_to_load(self) -> bool:
        if self._recognizer_factory is not None:
            return True
        return is_sherpa_package_installed() and is_sherpa_model_ready(self._model_dir)

    def _ensure_loaded(self) -> Any:
        with self._lock:
            if self._recognizer is not None:
                return self._recognizer
            if self._recognizer_factory is not None:
                rec = self._recognizer_factory(self._model_dir, self._num_threads)
                self._recognizer = rec
                return rec
            if not is_sherpa_package_installed():
                raise RuntimeError(
                    "Gói 'sherpa-onnx' chưa được cài đặt. Vui lòng dùng faster-whisper hoặc cài sherpa-onnx."
                )
            if not is_sherpa_model_ready(self._model_dir):
                raise RuntimeError(
                    f"Chưa tìm thấy model {self._model_dir.name} tại {self._model_dir}."
                )
            import sherpa_onnx  # type: ignore[import-not-found]

            rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(self._model_dir / "encoder.int8.onnx"),
                decoder=str(self._model_dir / "decoder.onnx"),
                joiner=str(self._model_dir / "joiner.int8.onnx"),
                tokens=str(self._model_dir / "tokens.txt"),
                num_threads=self._num_threads,
                sample_rate=16000,
                feature_dim=80,
                decoding_method="greedy_search",
            )
            self._recognizer = rec
            logger.info("Loaded sherpa-onnx Zipformer model from %s", self._model_dir)
            return rec

    def unload(self) -> None:
        """Release the ONNX recognizer session and free RAM."""
        with self._lock:
            self._recognizer = None

    def transcribe_pcm_float32(
        self,
        samples: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str = "vi",
    ) -> SttResult:
        """Run fast greedy Zipformer transcription on mono float32 audio samples."""
        if samples is None or samples.size == 0:
            return SttResult(text="", detected_language=language, elapsed_ms=0.0)
        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        if arr.size == 0:
            return SttResult(text="", detected_language=language or "vi", elapsed_ms=0.0)
        rms = float(np.sqrt(np.mean(np.square(arr))))
        if rms < 0.002:
            return SttResult(text="", detected_language=language or "vi", elapsed_ms=0.0)
        t0 = time.perf_counter()
        rec = self._ensure_loaded()
        with self._lock:
            stream = rec.create_stream()
            stream.accept_waveform(int(sample_rate), arr)
            rec.decode_stream(stream)
            raw_text = str(getattr(stream.result, "text", "") or "").strip()
        # Filter stray delimiter artifacts (e.g. '<' emitted on pure digital silence).
        text = raw_text.strip("<>| \t\r\n")
        if text and all(ch in "<>|.,!?;:-_~" for ch in text):
            text = ""
        # Zipformer Vi 30M int8 vocabulary emits ALL-CAPS tokens; normalize to sentence case.
        if text and text == text.upper() and any(ch.isalpha() for ch in text):
            lowered = text.lower()
            text = lowered[0].upper() + lowered[1:]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        logger.debug(
            "Sherpa Zipformer transcribed %.2fs audio in %.0fms (%d chars)",
            arr.size / max(1, int(sample_rate)),
            elapsed_ms,
            len(text),
        )
        return SttResult(
            text=text,
            detected_language=language or "vi",
            elapsed_ms=elapsed_ms,
        )

    def transcribe(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt: str = "",
    ) -> str:
        """Transcribe WAV bytes via Zipformer (matches ``SpeechToTextEngine`` protocol)."""
        del initial_prompt  # Transducer models do not consume Whisper-style prompts.
        pcm, sr = _decode_wav_to_float32_mono(wav_bytes)
        if pcm.size == 0:
            return ""
        return self.transcribe_pcm_float32(pcm, sample_rate=sr, language=language).text

    def transcribe_with_meta(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt: str = "",
    ) -> SttResult:
        del initial_prompt
        pcm, sr = _decode_wav_to_float32_mono(wav_bytes)
        if pcm.size == 0:
            return SttResult(text="", detected_language=language, elapsed_ms=0.0)
        return self.transcribe_pcm_float32(pcm, sample_rate=sr, language=language)
