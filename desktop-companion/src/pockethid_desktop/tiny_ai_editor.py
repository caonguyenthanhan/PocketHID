"""100% offline local Tiny AI text editor powered by bundled ``ctranslate2.Generator``.

Post-processes Vietnamese/English voice dictation transcripts locally on CPU
using int8-quantized Qwen2.5-Instruct models converted to CTranslate2 format
(zero PyTorch/Transformers dependencies — reuses ``ctranslate2`` and
``tokenizers`` already bundled with ``faster-whisper``).

Safety guarantees:
- Lazy-loaded on first real edit (0 MB RAM when ``tiny_ai_mode == "off"``).
- Instant 0 ms bypass when ``mode == "off"`` or input has fewer than 4 words.
- Deterministic greedy decoding (``sampling_temperature=0.0``, ``beam_size=1``).
- Strict anti-hallucination validator (``validate_ai_edit``) that fails open to
  the original transcript on empty output, chatbot preambles, or runaway length.
- On-demand ``unload()`` frees the CTranslate2 generator & tokenizer from RAM.
"""

from __future__ import annotations

import gc
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

from pockethid_desktop.config import (
    TINY_AI_MODES,
    TINY_AI_SMALL_MODEL,
)

logger = logging.getLogger(__name__)

MIN_WORDS_FOR_AI_EDIT: int = 4
MIN_LENGTH_RATIO: float = 0.45
MAX_LENGTH_RATIO: float = 1.85

_CHATML_TOKEN_RE = re.compile(r"<\|(?:im_start|im_end|endoftext|assistant|user|system)\|>", re.IGNORECASE)

_PREAMBLE_PREFIXES: tuple[str, ...] = (
    "dưới đây",
    "đây là văn bản",
    "đây là bản",
    "văn bản đã chỉnh sửa",
    "văn bản sau khi",
    "bản chỉnh sửa",
    "kết quả:",
    "here is",
    "here's",
    "sure,",
    "sure:",
    "certainly",
    "of course",
    "edited text:",
    "formatted text:",
)

_SYSTEM_PROMPT_FORMAT_VI: str = (
    "Bạn là biên tập viên chính tả tiếng Việt và thuật ngữ kỹ thuật. "
    "Nhiệm vụ: thêm dấu câu tự nhiên, viết hoa đúng chuẩn, ngắt dòng hợp lý, "
    "và sửa lỗi nghe nhầm rõ ràng về công nghệ (ví dụ: 'mua đồ'->'model', "
    "'gram'->'RAM', 'biên giây'->'PC', 'Timmy yêu em'->'Tiny LLM' khi đúng ngữ cảnh). "
    "KHÔNG thêm ý mới, KHÔNG giải thích, KHÔNG chào hỏi. "
    "Chỉ trả về duy nhất văn bản đã sửa."
)

_SYSTEM_PROMPT_POLISH_VI: str = (
    "Bạn là biên tập viên văn bản tiếng Việt ngắn gọn, chuyên nghiệp. "
    "Nhiệm vụ: làm mượt câu chữ tự nhiên, sửa dấu câu và lỗi nghe nhầm công nghệ, "
    "tách các mục liệt kê thành gạch đầu dòng '- ...'. "
    "KHÔNG thêm thông tin mới, KHÔNG giải thích. "
    "Chỉ trả về duy nhất văn bản đã biên soạn."
)

_SYSTEM_PROMPT_FORMAT_EN: str = (
    "You are a concise voice-transcript copy editor. "
    "Fix punctuation, capitalization, natural line breaks, and obvious speech-to-text "
    "tech homophones without changing meaning or adding explanations. "
    "Output ONLY the edited text."
)

_SYSTEM_PROMPT_POLISH_EN: str = (
    "You are a concise copy editor. "
    "Clean phrasing, fix punctuation and capitalization, and split enumerated items "
    "into '- ...' bullet lines without adding new ideas or explanations. "
    "Output ONLY the edited text."
)


_SYSTEM_PROMPT_AGENT: str = (
    "You convert a Vietnamese or English spoken Windows desktop control command into "
    "a compact JSON object with a 'steps' array of keyboard hotkeys. "
    "Allowed modifiers: ctrl, alt, shift, win. "
    "Allowed keys: a-z, 0-9, f1-f12, enter, tab, escape, space, backspace, delete, "
    "home, end, pageup, pagedown, left, right, up, down, plus, minus, period, "
    "volume_up, volume_down, volume_mute, media_play_pause, media_next, media_prev. "
    "Example input: 'mở lại tab vừa tắt' -> "
    "{\"steps\":[{\"keys\":[\"ctrl\",\"shift\",\"t\"],\"label\":\"Mở lại tab vừa đóng\"}]}. "
    "Example input: 'chọn hết rồi copy' -> "
    "{\"steps\":[{\"keys\":[\"ctrl\",\"a\"],\"label\":\"Chọn tất cả\"},"
    "{\"keys\":[\"ctrl\",\"c\"],\"label\":\"Sao chép\"}]}. "
    "If the request is unsafe, destructive (shutdown/format/delete system), or not a "
    "valid keyboard shortcut, output {\"steps\":[]}. Output ONLY valid JSON, nothing else."
)


def build_agent_plan_prompt(utterance: str) -> str:
    """Build a ChatML prompt for structured Windows hotkey planning."""
    return (
        f"<|im_start|>system\n{_SYSTEM_PROMPT_AGENT}<|im_end|>\n"
        f"<|im_start|>user\n{utterance.strip()}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )


def build_tiny_ai_prompt(
    text: str,
    *,
    mode: str = "format",
    language: str = "vi",
    context_hint: str = "",
) -> str:
    """Build a compact Qwen2.5 ChatML prompt for ``format`` or ``polish`` editing."""
    normalized_mode = mode.strip().lower()
    normalized_lang = language.strip().lower()
    if normalized_lang == "en":
        system_msg = (
            _SYSTEM_PROMPT_POLISH_EN
            if normalized_mode == "polish"
            else _SYSTEM_PROMPT_FORMAT_EN
        )
    else:
        system_msg = (
            _SYSTEM_PROMPT_POLISH_VI
            if normalized_mode == "polish"
            else _SYSTEM_PROMPT_FORMAT_VI
        )
    clean_ctx = " ".join(str(context_hint or "").strip().split())
    if clean_ctx:
        system_msg = f"{system_msg}\nNgữ cảnh hiện tại: {clean_ctx}"
    return (
        f"<|im_start|>system\n{system_msg}<|im_end|>\n"
        f"<|im_start|>user\n{text}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )


_CONTEXT_LEAK_MARKERS: tuple[str, ...] = (
    "ứng dụng:",
    "từ khóa chuyên ngành:",
    "từ khóa:",
    "ngữ cảnh hiện tại:",
    "ngữ cảnh:",
    "mạch câu trước:",
    "văn bản gốc:",
    "bản gốc:",
    "kết quả chỉnh sửa:",
    "| từ khóa",
)


def validate_ai_edit(original: str, candidate: str) -> str | None:
    """Validate an AI-edited candidate against strict anti-hallucination rules.

    Strips stray ChatML special tokens and outer wrapper quotes (unless the
    original text was already quoted). Rejects empty strings, chatbot preambles,
    and candidates whose length ratio falls outside ``[0.45, 1.85]``.

    Args:
        original: Original transcript submitted to the model.
        candidate: Raw decoded output from ``ctranslate2.Generator``.

    Returns:
        Cleaned valid edited text, or ``None`` if the candidate should be rejected
        (caller fails open to ``original``).
    """
    if not isinstance(candidate, str):
        return None

    cleaned = _CHATML_TOKEN_RE.sub("", candidate).strip()
    if not cleaned:
        return None

    orig_stripped = original.strip()

    # Strip stray wrapping quotes if the original text was not quoted
    quote_pairs = (('"', '"'), ("'", "'"), ("“", "”"), ("`", "`"))
    for open_q, close_q in quote_pairs:
        if (
            len(cleaned) >= 2
            and cleaned.startswith(open_q)
            and cleaned.endswith(close_q)
            and not (orig_stripped.startswith(open_q) and orig_stripped.endswith(close_q))
        ):
            cleaned = cleaned[1:-1].strip()
            break

    if not cleaned:
        return None

    lowered = cleaned.lower()
    for prefix in _PREAMBLE_PREFIXES:
        if lowered.startswith(prefix):
            return None

    orig_lower = orig_stripped.lower()
    for marker in _CONTEXT_LEAK_MARKERS:
        if marker in lowered and marker not in orig_lower:
            return None

    orig_len = max(1, len(orig_stripped))
    ratio = len(cleaned) / float(orig_len)
    if ratio < MIN_LENGTH_RATIO or ratio > MAX_LENGTH_RATIO:
        return None

    return cleaned


class TinyAiEditor:
    """Offline CPU Tiny LLM post-processor backed by ``ctranslate2.Generator``."""

    def __init__(
        self,
        model_name: str = TINY_AI_SMALL_MODEL,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        inter_threads: int = 1,
        intra_threads: int | None = None,
    ) -> None:
        """Configure the lazy-loaded offline Tiny AI editor.

        Args:
            model_name: HuggingFace CTranslate2 repo ID or local directory path.
            device: Compute device (default ``"cpu"``).
            compute_type: CTranslate2 quantization type (default ``"int8"``).
            inter_threads: CTranslate2 inter-op thread count (default ``1``).
            intra_threads: CTranslate2 intra-op CPU threads (default ``min(8, cpu_count)``).
        """
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("model_name must not be empty.")
        self.model_name = model_name.strip()
        self.device = device.strip()
        self.compute_type = compute_type.strip()
        self.inter_threads = max(1, int(inter_threads))
        self.intra_threads = (
            max(1, int(intra_threads))
            if intra_threads is not None
            else min(8, os.cpu_count() or 4)
        )
        self._generator: Any = None
        self._tokenizer: Any = None
        self._load_lock = threading.Lock()
        self.last_edit_changed: bool = False

    @property
    def name(self) -> str:
        """Return descriptive editor identifier."""
        return f"tiny-ai ({self.model_name})"

    @property
    def is_loaded(self) -> bool:
        """Return True if the CTranslate2 generator and tokenizer are loaded in RAM."""
        with self._load_lock:
            return self._generator is not None and self._tokenizer is not None

    def set_model_name(self, new_model_name: str) -> None:
        """Switch Tiny AI model repo/path thread-safely and unload previous weights."""
        clean = new_model_name.strip() if isinstance(new_model_name, str) else ""
        if not clean:
            raise ValueError("new_model_name must not be empty.")
        changed = False
        with self._load_lock:
            if clean != self.model_name:
                self.model_name = clean
                self._generator = None
                self._tokenizer = None
                changed = True
        if changed:
            gc.collect()

    def unload(self) -> bool:
        """Release the loaded CTranslate2 generator and tokenizer from RAM."""
        with self._load_lock:
            was_loaded = self._generator is not None or self._tokenizer is not None
            self._generator = None
            self._tokenizer = None
        if was_loaded:
            gc.collect()
            logger.info("Unloaded Tiny AI model %r from RAM.", self.model_name)
        return was_loaded

    def _resolve_model_dir(self, *, local_only: bool = False) -> Path | None:
        local_candidate = Path(self.model_name)
        if local_candidate.is_dir():
            return local_candidate

        from huggingface_hub import snapshot_download

        try:
            cached = snapshot_download(self.model_name, local_files_only=True)
            return Path(cached)
        except Exception as cache_exc:
            if local_only:
                logger.debug(
                    "Tiny AI model %r not in local cache (%s).",
                    self.model_name,
                    type(cache_exc).__name__,
                )
                return None
            logger.info(
                "Tiny AI model %r not found in local cache (%s); downloading...",
                self.model_name,
                type(cache_exc).__name__,
            )

        downloaded = snapshot_download(self.model_name, local_files_only=False)
        return Path(downloaded)

    def _ensure_loaded(self, *, local_only: bool = False) -> tuple[Any, Any] | None:
        with self._load_lock:
            if self._generator is not None and self._tokenizer is not None:
                return self._generator, self._tokenizer

            model_dir = self._resolve_model_dir(local_only=local_only)
            if model_dir is None:
                return None

            try:
                import ctranslate2
                from tokenizers import Tokenizer
            except ImportError as exc:
                raise RuntimeError(
                    "ctranslate2 and tokenizers are required for Tiny AI editing."
                ) from exc

            tokenizer_path = model_dir / "tokenizer.json"
            if not tokenizer_path.is_file():
                raise FileNotFoundError(
                    f"tokenizer.json not found in Tiny AI model directory: {model_dir}"
                )

            t0 = time.perf_counter()
            generator = ctranslate2.Generator(
                str(model_dir),
                device=self.device,
                compute_type=self.compute_type,
                inter_threads=self.inter_threads,
                intra_threads=self.intra_threads,
            )
            tokenizer = Tokenizer.from_file(str(tokenizer_path))
            self._generator = generator
            self._tokenizer = tokenizer
            logger.info(
                "Loaded Tiny AI model %r in %.2fs (threads=%d).",
                self.model_name,
                time.perf_counter() - t0,
                self.intra_threads,
            )
            return self._generator, self._tokenizer

    def edit(
        self,
        text: str,
        *,
        mode: str = "format",
        language: str = "vi",
        context_hint: str = "",
    ) -> str:
        """Post-process a dictation transcript locally with strict anti-hallucination guards.

        Returns ``text`` untouched (0 ms) when ``mode == "off"`` or when ``text``
        contains fewer than 4 words. On any runtime error or guardrail rejection,
        fails open by returning ``text``.
        """
        self.last_edit_changed = False
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")

        normalized_mode = mode.strip().lower() if isinstance(mode, str) else "off"
        if normalized_mode == "off" or normalized_mode not in TINY_AI_MODES:
            return text

        stripped = text.strip()
        if len(stripped.split()) < MIN_WORDS_FOR_AI_EDIT:
            return text

        t0 = time.perf_counter()
        try:
            loaded = self._ensure_loaded(local_only=False)
            if loaded is None:
                return text
            generator, tokenizer = loaded

            prompt = build_tiny_ai_prompt(
                stripped,
                mode=normalized_mode,
                language=language,
                context_hint=context_hint,
            )
            encoded = tokenizer.encode(prompt, add_special_tokens=False)
            prompt_tokens = list(getattr(encoded, "tokens", ()))
            if not prompt_tokens:
                return text

            max_length = min(512, max(48, int(len(prompt_tokens) * 1.4) + 40))

            end_tokens: list[str] = ["<|im_end|>", "<|endoftext|>"]
            results = generator.generate_batch(
                [prompt_tokens],
                beam_size=1,
                sampling_topk=1,
                sampling_temperature=0.0,
                repetition_penalty=1.05,
                max_length=max_length,
                end_token=end_tokens,
                include_prompt_in_result=False,
            )
            if not results:
                logger.info(
                    "Tiny AI [%s] elapsed=%.0fms edited=False fallback=True (empty results)",
                    normalized_mode,
                    (time.perf_counter() - t0) * 1000.0,
                )
                return text

            first = results[0]
            raw_candidate = ""
            seq_ids = getattr(first, "sequences_ids", None)
            if seq_ids and seq_ids[0]:
                raw_candidate = tokenizer.decode(seq_ids[0], skip_special_tokens=True)
            else:
                seqs = getattr(first, "sequences", None)
                if seqs and seqs[0]:
                    ids = [
                        tid
                        for tok in seqs[0]
                        if (tid := tokenizer.token_to_id(tok)) is not None
                    ]
                    if ids:
                        raw_candidate = tokenizer.decode(ids, skip_special_tokens=True)
                    else:
                        raw_candidate = "".join(seqs[0])

            validated = validate_ai_edit(stripped, raw_candidate)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if validated is None:
                logger.info(
                    "Tiny AI [%s] elapsed=%.0fms edited=False fallback=True (guardrail rejected)",
                    normalized_mode,
                    elapsed_ms,
                )
                return text

            changed = validated != stripped
            self.last_edit_changed = changed
            logger.info(
                "Tiny AI [%s] elapsed=%.0fms edited=%s fallback=False chars=%d->%d",
                normalized_mode,
                elapsed_ms,
                changed,
                len(stripped),
                len(validated),
            )
            return validated
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            logger.warning(
                "Tiny AI [%s] failed after %.0fms (%s); falling back to raw transcript.",
                normalized_mode,
                elapsed_ms,
                exc,
            )
            return text

    def plan_agent_steps(
        self,
        utterance: str,
        *,
        local_only: bool = True,
    ) -> list[dict[str, Any]] | None:
        """Translate a natural-language desktop command into validated JSON hotkey steps.

        Reuses the same offline ``ctranslate2.Generator`` + ``Tokenizer`` as ``edit()``
        so zero additional model memory is allocated. When ``local_only=True`` (default),
        only runs if the Tiny AI model is already cached locally (never blocks a live
        command with a surprise multi-hundred-MB download).

        Returns:
            List of raw step dicts (``{"keys": [...], "label": "..."}``) or ``None``
            when unavailable / invalid JSON / empty.
        """
        if not isinstance(utterance, str) or not utterance.strip():
            return None

        t0 = time.perf_counter()
        try:
            loaded = self._ensure_loaded(local_only=local_only)
            if loaded is None:
                return None
            generator, tokenizer = loaded

            prompt = build_agent_plan_prompt(utterance)
            encoded = tokenizer.encode(prompt, add_special_tokens=False)
            prompt_tokens = list(getattr(encoded, "tokens", ()))
            if not prompt_tokens:
                return None

            results = generator.generate_batch(
                [prompt_tokens],
                beam_size=1,
                sampling_topk=1,
                sampling_temperature=0.0,
                repetition_penalty=1.02,
                max_length=160,
                end_token=["<|im_end|>", "<|endoftext|>"],
                include_prompt_in_result=False,
            )
            if not results:
                return None

            first = results[0]
            raw_json = ""
            seq_ids = getattr(first, "sequences_ids", None)
            if seq_ids and seq_ids[0]:
                raw_json = tokenizer.decode(seq_ids[0], skip_special_tokens=True)
            else:
                seqs = getattr(first, "sequences", None)
                if seqs and seqs[0]:
                    ids = [
                        tid
                        for tok in seqs[0]
                        if (tid := tokenizer.token_to_id(tok)) is not None
                    ]
                    raw_json = (
                        tokenizer.decode(ids, skip_special_tokens=True)
                        if ids
                        else "".join(seqs[0])
                    )

            cleaned = _CHATML_TOKEN_RE.sub("", raw_json).strip()
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start < 0 or end <= start:
                return None
            parsed = json.loads(cleaned[start : end + 1])
            steps = parsed.get("steps") if isinstance(parsed, dict) else None
            if not isinstance(steps, list) or not steps:
                return None

            valid_steps: list[dict[str, Any]] = []
            for item in steps[:5]:
                if not isinstance(item, dict):
                    continue
                keys = item.get("keys")
                if not isinstance(keys, list) or not keys:
                    continue
                str_keys = [str(k).strip().lower() for k in keys if str(k).strip()]
                if not str_keys:
                    continue
                label = str(item.get("label") or "").strip()
                valid_steps.append({"keys": str_keys, "label": label})

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "Tiny AI Agent planned %d step(s) in %.0fms for %r",
                len(valid_steps),
                elapsed_ms,
                utterance[:60],
            )
            return valid_steps if valid_steps else None
        except Exception as exc:
            logger.warning(
                "Tiny AI Agent planning failed after %.0fms (%s).",
                (time.perf_counter() - t0) * 1000.0,
                exc,
            )
            return None
