"""Speech-to-text engine protocol and backends for PocketHID Desktop Companion.

Defaults to 100% offline local transcription via ``faster-whisper`` with lazy model
initialization. Also provides an optional stdlib-only OpenAI-compatible HTTP
fallback (works with OpenAI, Groq Whisper, or self-hosted Whisper servers).
"""

from __future__ import annotations

from dataclasses import dataclass
import gc
import io
import json
import logging
import os
import secrets
import threading
import time
from typing import Any, Protocol, runtime_checkable
import urllib.error
import urllib.request

from pockethid_desktop.config import (
    DEFAULT_API_BASE_URL,
    DEFAULT_API_MODEL,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_INITIAL_PROMPT,
    DEFAULT_WHISPER_MODEL,
    DesktopConfig,
    VALID_LANGUAGES,
)

logger = logging.getLogger(__name__)

VIETNAMESE_INITIAL_PROMPT: str = DEFAULT_WHISPER_INITIAL_PROMPT
AGENT_INITIAL_PROMPT: str = (
    "Lệnh phím tắt Windows: Windows V, Win V, Ctrl C, Ctrl V, Ctrl X, Ctrl Z, Ctrl Y, "
    "Ctrl A, Ctrl S, Ctrl F, Ctrl W, Ctrl T, Ctrl Shift T, "
    "Ctrl+Z, Ctrl+Y, Ctrl+A, Ctrl+C, Ctrl+V, "
    "Alt Tab, Alt F4, Win Shift S, Win D, Win E, Win L, F5, F11, Escape, Enter, "
    "Shift Enter, Tab, Shift Tab, Backspace, Delete, Home, End, "
    "thu hồi, hoàn tác, chọn hết, sao chép, dán, "
    "xuống hàng, xuống dòng, khoảng cách, dấu cách, xóa từ, "
    "đầu dòng, cuối dòng, mũi tên trái phải lên xuống, chọn dòng, đổi bộ gõ."
)


def build_dictation_prompt(base_prompt: str, keywords: list[str] | tuple[str, ...] = ()) -> str:
    """Merge user's domain keywords into the Whisper initial prompt cleanly."""
    base = base_prompt.strip()
    extras: list[str] = []
    lower_base = base.lower()
    for kw in keywords[:25]:
        item = " ".join(str(kw).strip().split())
        if item and item.lower() not in lower_base:
            extras.append(item)
            lower_base += " " + item.lower()
    if not extras:
        return base
    if not base:
        return ", ".join(extras)
    return f"{base} Từ khóa: {', '.join(extras)}."
DEFAULT_VAD_PARAMETERS: dict[str, int] = {
    "min_silence_duration_ms": 450,
    "speech_pad_ms": 300,
}
DEFAULT_NO_SPEECH_THRESHOLD: float = 0.6
DEFAULT_LOG_PROB_THRESHOLD: float = -1.0
DEFAULT_COMPRESSION_RATIO_THRESHOLD: float = 2.4


@dataclass(frozen=True)
class SttResult:
    """Transcription output bundled with decoder quality signals for abstention."""

    text: str
    detected_language: str
    elapsed_ms: float
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    compression_ratio: float | None = None


def is_phowhisper_model(model_size: str) -> bool:
    """Return True when ``model_size`` refers to a VinAI PhoWhisper checkpoint."""
    lowered = model_size.strip().lower()
    return "pho-whisper" in lowered or "phowhisper" in lowered


@runtime_checkable
class SpeechToTextEngine(Protocol):
    """Protocol implemented by speech-to-text backends."""

    @property
    def name(self) -> str:
        """Human-readable backend identifier."""
        ...

    def transcribe(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt_override: str | None = None,
    ) -> str:
        """Transcribe 16-bit PCM WAV audio bytes into text.

        Args:
            wav_bytes: Raw WAV file bytes.
            language: Target language code (``"vi"``, ``"en"``, or ``"auto"``).

        Returns:
            Recognized UTF-8 text (empty string if no speech was recognized).
        """
        ...


def _validate_transcribe_inputs(wav_bytes: bytes, language: str) -> str:
    if not isinstance(wav_bytes, (bytes, bytearray)) or len(wav_bytes) == 0:
        raise ValueError("wav_bytes must be non-empty bytes.")
    normalized_lang = language.strip().lower()
    if normalized_lang not in VALID_LANGUAGES:
        raise ValueError(
            f"language must be one of {sorted(VALID_LANGUAGES)}, got {language!r}."
        )
    return normalized_lang


class FasterWhisperEngine:
    """Offline local Whisper engine backed by ``faster-whisper``.

    The underlying CTranslate2 model is loaded lazily on the first transcription
    call so desktop companion startup stays instantaneous.
    """

    def __init__(
        self,
        model_size: str = DEFAULT_WHISPER_MODEL,
        device: str = DEFAULT_WHISPER_DEVICE,
        compute_type: str = DEFAULT_WHISPER_COMPUTE_TYPE,
        *,
        beam_size: int = 5,
        vad_filter: bool = True,
        initial_prompt: str = DEFAULT_WHISPER_INITIAL_PROMPT,
    ) -> None:
        """Configure the lazy-loaded ``faster-whisper`` engine.

        Args:
            model_size: Whisper model name or local path (e.g. ``"small"``, ``"base"``).
            device: Target device (``"auto"``, ``"cpu"``, ``"cuda"``).
            compute_type: Quantization type (e.g. ``"int8"``, ``"float16"``).
            beam_size: Beam search width (must be >= 1).
            vad_filter: Enable built-in Silero VAD filtering to skip silence.
            initial_prompt: Optional Vietnamese/tech vocabulary hint for multilingual
                Whisper models (automatically ignored for VinAI PhoWhisper models).
        """
        if not model_size.strip():
            raise ValueError("model_size must not be empty.")
        if beam_size < 1:
            raise ValueError(f"beam_size must be >= 1, got {beam_size}.")

        self.model_size = model_size.strip()
        self.device = device.strip()
        self.compute_type = compute_type.strip()
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.initial_prompt = initial_prompt.strip() if isinstance(initial_prompt, str) else ""
        self._model: Any = None
        self._load_lock = threading.Lock()

    @property
    def name(self) -> str:
        """Return descriptive backend identifier."""
        return f"faster-whisper ({self.model_size})"

    @property
    def is_loaded(self) -> bool:
        """Return whether the Whisper model has been loaded into memory."""
        with self._load_lock:
            return self._model is not None

    def set_model_size(self, new_model_size: str) -> None:
        """Switch Whisper model size thread-safely and invalidate any loaded model."""
        clean = new_model_size.strip() if isinstance(new_model_size, str) else ""
        if not clean:
            raise ValueError("new_model_size must not be empty.")
        with self._load_lock:
            if clean != self.model_size:
                self.model_size = clean
                self._model = None

    def set_initial_prompt(self, prompt: str) -> None:
        """Update the custom Vietnamese/tech initial prompt for standard Whisper models."""
        if not isinstance(prompt, str):
            raise ValueError("initial_prompt must be a string.")
        with self._load_lock:
            self.initial_prompt = prompt.strip()

    def _get_model(self, *, local_only: bool = False) -> Any:
        with self._load_lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise RuntimeError(
                    "faster-whisper is not installed. "
                    "Install it with: pip install faster-whisper"
                ) from exc

            model_kwargs: dict[str, Any] = {
                "device": self.device,
                "compute_type": self.compute_type,
            }
            if self.device.lower() in ("auto", "cpu"):
                model_kwargs["cpu_threads"] = min(8, os.cpu_count() or 4)

            t0 = time.perf_counter()
            try:
                self._model = WhisperModel(
                    self.model_size,
                    local_files_only=True,
                    **model_kwargs,
                )
                logger.info(
                    "Loaded STT model %r from local offline cache in %.2fs.",
                    self.model_size,
                    time.perf_counter() - t0,
                )
                return self._model
            except TypeError:
                # Fallback for test doubles or custom wrappers without local_files_only kwarg
                self._model = WhisperModel(
                    self.model_size,
                    **model_kwargs,
                )
                return self._model
            except Exception as cache_exc:
                if local_only:
                    logger.debug(
                        "Offline pre-warm skipped for %r (not cached locally: %s).",
                        self.model_size,
                        cache_exc,
                    )
                    return None
                logger.info(
                    "Model %r not found in local cache (%s); downloading from HuggingFace...",
                    self.model_size,
                    type(cache_exc).__name__,
                )

            t1 = time.perf_counter()
            self._model = WhisperModel(
                self.model_size,
                local_files_only=False,
                **model_kwargs,
            )
            logger.info(
                "Downloaded & loaded STT model %r in %.2fs.",
                self.model_size,
                time.perf_counter() - t1,
            )
            return self._model

    def prewarm_if_cached(self) -> bool:
        """Load the configured model into RAM ONLY if already present in local cache."""
        if self.is_loaded:
            return True
        return self._get_model(local_only=True) is not None

    def unload(self) -> bool:
        """Release the loaded CTranslate2 Whisper model from RAM."""
        with self._load_lock:
            was_loaded = self._model is not None
            self._model = None
        if was_loaded:
            gc.collect()
            logger.info("Unloaded STT model %r from RAM.", self.model_size)
        return was_loaded

    def transcribe(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt_override: str | None = None,
    ) -> str:
        """Transcribe WAV bytes locally using ``faster-whisper``."""
        return self.transcribe_with_meta(
            wav_bytes,
            language=language,
            initial_prompt_override=initial_prompt_override,
        ).text

    def transcribe_with_meta(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt_override: str | None = None,
    ) -> SttResult:
        """Transcribe WAV bytes locally and return text + confidence signals.

        Uses deterministic decoding (``temperature=0.0``), anti-hallucination
        conditioning (``condition_on_previous_text=False``), Whisper quality
        thresholds, and tuned Silero VAD padding so initial Vietnamese
        consonants are not clipped. For standard multilingual Whisper models,
        injects a concise Vietnamese diacritic prompt when ``language == "vi"``;
        for VinAI PhoWhisper models, passes ``initial_prompt=None``.
        """
        lang = _validate_transcribe_inputs(wav_bytes, language)
        model = self._get_model()
        buffer = io.BytesIO(bytes(wav_bytes))
        buffer.name = "recording.wav"

        with self._load_lock:
            prompt_text = (
                initial_prompt_override.strip()
                if isinstance(initial_prompt_override, str) and initial_prompt_override.strip()
                else self.initial_prompt
            )
            active_model_name = self.model_size

        use_vi_prompt = (
            (lang == "vi" or bool(initial_prompt_override))
            and not is_phowhisper_model(active_model_name)
            and bool(prompt_text)
        )
        t0 = time.perf_counter()
        segments, info = model.transcribe(
            buffer,
            language=None if lang == "auto" else lang,
            vad_filter=self.vad_filter,
            vad_parameters=dict(DEFAULT_VAD_PARAMETERS),
            beam_size=self.beam_size,
            temperature=0.0,
            condition_on_previous_text=False,
            no_speech_threshold=DEFAULT_NO_SPEECH_THRESHOLD,
            log_prob_threshold=DEFAULT_LOG_PROB_THRESHOLD,
            compression_ratio_threshold=DEFAULT_COMPRESSION_RATIO_THRESHOLD,
            initial_prompt=prompt_text if use_vi_prompt else None,
        )
        parts: list[str] = []
        logprobs: list[float] = []
        no_speeches: list[float] = []
        comp_ratios: list[float] = []
        for seg in segments:
            seg_text = getattr(seg, "text", "").strip()
            if seg_text:
                parts.append(seg_text)
            lp = getattr(seg, "avg_logprob", None)
            if isinstance(lp, (int, float)):
                logprobs.append(float(lp))
            nsp = getattr(seg, "no_speech_prob", None)
            if isinstance(nsp, (int, float)):
                no_speeches.append(float(nsp))
            cr = getattr(seg, "compression_ratio", None)
            if isinstance(cr, (int, float)):
                comp_ratios.append(float(cr))

        result = " ".join(parts).strip()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        detected_lang = getattr(info, "language", lang) if info is not None else lang
        avg_lp = (sum(logprobs) / len(logprobs)) if logprobs else None
        max_nsp = max(no_speeches) if no_speeches else None
        max_cr = max(comp_ratios) if comp_ratios else None
        logger.info(
            "STT [%s] lang=%s(detected=%s) elapsed=%.0fms chars=%d avg_lp=%s",
            active_model_name,
            lang,
            detected_lang,
            elapsed_ms,
            len(result),
            f"{avg_lp:.3f}" if avg_lp is not None else "n/a",
        )
        return SttResult(
            text=result,
            detected_language=detected_lang,
            elapsed_ms=elapsed_ms,
            avg_logprob=avg_lp,
            no_speech_prob=max_nsp,
            compression_ratio=max_cr,
        )


def build_multipart_form_data(
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: str = "audio/wav",
    boundary: str | None = None,
) -> tuple[bytes, str]:
    """Encode form fields and one binary file as ``multipart/form-data``.

    Args:
        fields: Mapping of form field names to string values.
        file_field: Multipart field name for the uploaded file (e.g. ``"file"``).
        filename: Uploaded filename (e.g. ``"recording.wav"``).
        file_bytes: Raw binary content of the file.
        content_type: MIME type of the uploaded file.
        boundary: Optional explicit boundary string for deterministic tests.

    Returns:
        Tuple of ``(body_bytes, content_type_header_value)``.
    """
    actual_boundary = boundary or f"----PocketHIDBoundary{secrets.token_hex(12)}"
    crlf = b"\r\n"
    chunks: list[bytes] = []

    for key, value in fields.items():
        chunks.extend(
            [
                f"--{actual_boundary}".encode("ascii"),
                f'Content-Disposition: form-data; name="{key}"'.encode("utf-8"),
                b"",
                value.encode("utf-8"),
            ]
        )

    chunks.extend(
        [
            f"--{actual_boundary}".encode("ascii"),
            (
                f'Content-Disposition: form-data; name="{file_field}"; '
                f'filename="{filename}"'
            ).encode("utf-8"),
            f"Content-Type: {content_type}".encode("ascii"),
            b"",
            file_bytes,
            f"--{actual_boundary}--".encode("ascii"),
            b"",
        ]
    )

    body = crlf.join(chunks)
    header = f"multipart/form-data; boundary={actual_boundary}"
    return body, header


class OpenAICompatibleSTTEngine:
    """Optional fallback STT engine for OpenAI / Groq / self-hosted Whisper APIs.

    Uses only Python stdlib ``urllib.request`` and never hardcodes credentials.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_API_BASE_URL,
        model: str = DEFAULT_API_MODEL,
        *,
        timeout_seconds: float = 30.0,
    ) -> None:
        """Initialize the OpenAI-compatible transcription client.

        Args:
            api_key: Bearer token from config or ``POCKETHID_API_KEY`` env var.
            base_url: API root URL (e.g. ``https://api.openai.com/v1``).
            model: Remote Whisper model identifier.
            timeout_seconds: HTTP request timeout in seconds.
        """
        if not api_key or not api_key.strip():
            raise ValueError(
                "api_key is required for openai_compatible STT backend. "
                "Set POCKETHID_API_KEY in the environment or config."
            )
        clean_base = base_url.strip().rstrip("/")
        if not (clean_base.startswith("http://") or clean_base.startswith("https://")):
            raise ValueError(
                f"base_url must start with http:// or https://, got {base_url!r}."
            )
        if not model.strip():
            raise ValueError("model must not be empty.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")

        self._api_key = api_key.strip()
        self.base_url = clean_base
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds

    @property
    def name(self) -> str:
        """Return descriptive backend identifier without exposing secrets."""
        return f"openai-compatible ({self.model})"

    def __repr__(self) -> str:
        return (
            f"OpenAICompatibleSTTEngine(base_url={self.base_url!r}, "
            f"model={self.model!r}, api_key='***')"
        )

    def transcribe(
        self,
        wav_bytes: bytes,
        language: str = "vi",
        *,
        initial_prompt_override: str | None = None,
    ) -> str:
        """Upload WAV bytes to ``/audio/transcriptions`` and return recognized text.

        Args:
            wav_bytes: Valid WAV audio bytes.
            language: ``"vi"``, ``"en"``, or ``"auto"``.

        Returns:
            Recognized UTF-8 text.

        Raises:
            RuntimeError: If the remote API returns an HTTP error or invalid JSON.
        """
        lang = _validate_transcribe_inputs(wav_bytes, language)
        fields: dict[str, str] = {
            "model": self.model,
            "response_format": "json",
        }
        if lang != "auto":
            fields["language"] = lang

        body, content_type = build_multipart_form_data(
            fields=fields,
            file_field="file",
            filename="recording.wav",
            file_bytes=bytes(wav_bytes),
            content_type="audio/wav",
        )
        endpoint = f"{self.base_url}/audio/transcriptions"
        request = urllib.request.Request(
            endpoint,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": content_type,
                "Accept": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:256]
            raise RuntimeError(
                f"STT API request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"STT API network error: {exc.reason}") from exc

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("STT API returned non-JSON response.") from exc

        text = parsed.get("text", "")
        if not isinstance(text, str):
            raise RuntimeError("STT API response missing string 'text' field.")
        return text.strip()


def create_stt_engine(config: DesktopConfig) -> SpeechToTextEngine:
    """Instantiate the configured speech-to-text backend from ``DesktopConfig``.

    Args:
        config: Validated desktop companion configuration.

    Returns:
        An object implementing ``SpeechToTextEngine``.
    """
    if config.stt_backend == "faster_whisper":
        return FasterWhisperEngine(
            model_size=config.whisper_model,
            device=config.whisper_device,
            compute_type=config.whisper_compute_type,
            initial_prompt=config.whisper_initial_prompt,
        )
    if config.stt_backend == "sherpa_zipformer":
        from pockethid_desktop.sherpa_stt_engine import SherpaZipformerEngine

        return SherpaZipformerEngine()
    if config.stt_backend == "openai_compatible":
        return OpenAICompatibleSTTEngine(
            api_key=config.api_key,
            base_url=config.api_base_url,
            model=config.api_model,
        )
    raise ValueError(f"Unsupported stt_backend: {config.stt_backend!r}")
