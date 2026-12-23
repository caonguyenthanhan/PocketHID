"""Safe patch-only contextual homophone corrector for PocketHID.

Unlike free-form LLM rewriting (which can drop clauses, invert negations, or
leak Context Window text), this module applies ONLY verified phrase-level JSON
replacements ``[{"from": "...", "to": "..."}]`` with strict safety guards:

- ``from`` must appear verbatim (Unicode word boundaries, case-insensitive).
- Rejects any patch touching digits, electrical units/codes (``110 kV``,
  ``50 Hz``, ``87T``, ``IEC 60909``), or numeric metrics.
- Rejects any patch touching negation words (``không``, ``chưa``, ``đừng``,
  ``chẳng``, ``cấm``, ``not``, ``never``, ``no``).
- Rejects prompt-leak labels (``Mạch câu trước:``, ``Ngữ cảnh hiện tại:``,
  ``Ứng dụng:``, ``Từ khóa chuyên ngành:``).
- Fails closed (keeps the original transcript untouched) on malformed JSON,
  runaway replacements, or excessive edit coverage.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Mapping, Sequence
import unicodedata

_CHATML_RE = re.compile(
    r"<\|(?:im_start|im_end|endoftext|assistant|user|system)\|>",
    re.IGNORECASE,
)

_PROTECTED_TOKEN_RE = re.compile(
    r"(?:"
    r"\d"  # Any digit (protects 110 kV, 50 Hz, 87T, IEC 60909, prices, times)
    r"|\b(?:kv|mw|mva|kva|hz|mhz|ghz|ohm|iec|ieee|mb|gb|kb|ms)\b"
    r")",
    re.IGNORECASE | re.UNICODE,
)

_NEGATION_WORDS: frozenset[str] = frozenset(
    {
        "không",
        "chưa",
        "đừng",
        "chẳng",
        "cấm",
        "khỏi",
        "chớ",
        "not",
        "never",
        "no",
        "none",
        "neither",
    }
)

_PROMPT_LEAK_LABELS: tuple[str, ...] = (
    "mạch câu trước:",
    "ngữ cảnh hiện tại:",
    "từ khóa chuyên ngành:",
    "ứng dụng:",
    "kết quả:",
    "edited text:",
)

_MAX_PATCHES: int = 8
_MAX_TOTAL_CHANGE_RATIO: float = 0.45


@dataclass(frozen=True)
class PatchDecision:
    """Audit record for one accepted or rejected contextual patch."""

    src: str
    dst: str
    applied: bool
    reason: str = ""


def parse_patch_response(raw_output: str) -> list[dict[str, str]]:
    """Extract a validated JSON patch array from raw LLM text, failing closed to ``[]``."""
    if not isinstance(raw_output, str) or not raw_output.strip():
        return []
    cleaned = _CHATML_RE.sub("", raw_output).strip()
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except (json.JSONDecodeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []

    patches: list[dict[str, str]] = []
    for item in parsed[:_MAX_PATCHES]:
        if not isinstance(item, Mapping):
            continue
        src = unicodedata.normalize("NFC", str(item.get("from") or "").strip())
        dst = unicodedata.normalize("NFC", str(item.get("to") or "").strip())
        if not src or not dst:
            continue
        patches.append({"from": src, "to": dst})
    return patches


def _contains_negation(phrase: str) -> bool:
    tokens = re.findall(r"\w+", phrase.lower(), re.UNICODE)
    return any(tok in _NEGATION_WORDS for tok in tokens)


def _contains_prompt_leak(phrase: str) -> bool:
    low = phrase.lower()
    return any(label in low for label in _PROMPT_LEAK_LABELS)


def apply_safe_patches(
    original_text: str,
    patches: Sequence[Mapping[str, Any]],
    *,
    max_total_change_ratio: float = _MAX_TOTAL_CHANGE_RATIO,
) -> tuple[str, list[PatchDecision]]:
    """Apply only safe, verbatim phrase patches to ``original_text``.

    Returns ``(resulting_text, decisions)``. If applying accepted patches would
    alter more than ``max_total_change_ratio`` of the sentence, fails closed and
    returns ``original_text``.
    """
    if not isinstance(original_text, str) or not original_text.strip() or not patches:
        return original_text, []

    nfc = unicodedata.normalize("NFC", original_text)
    decisions: list[PatchDecision] = []
    occupied: list[tuple[int, int]] = []
    edits: list[tuple[int, int, str, str]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(start < e and end > s for s, e in occupied)

    for raw in patches[:_MAX_PATCHES]:
        src = unicodedata.normalize("NFC", str(raw.get("from") or "").strip())
        dst = unicodedata.normalize("NFC", str(raw.get("to") or "").strip())
        if not src or not dst:
            continue
        if src.lower() == dst.lower():
            decisions.append(PatchDecision(src=src, dst=dst, applied=False, reason="noop"))
            continue
        if _contains_prompt_leak(dst) or _contains_prompt_leak(src):
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="prompt_leak")
            )
            continue
        if _PROTECTED_TOKEN_RE.search(src) or _PROTECTED_TOKEN_RE.search(dst):
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="protected_number_or_unit")
            )
            continue
        if _contains_negation(src) or _contains_negation(dst):
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="protected_negation")
            )
            continue
        if len(src.split()) > 5:
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="span_too_long")
            )
            continue
        if len(dst) > max(28, len(src) * 3):
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="replacement_too_long")
            )
            continue

        parts = [re.escape(tok) for tok in src.split()]
        body = r"\s+".join(parts)
        pattern = re.compile(
            rf"(?<!\w){body}(?!\w)",
            re.IGNORECASE | re.UNICODE,
        )
        match = pattern.search(nfc)
        if match is None:
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="source_not_found")
            )
            continue

        start, end = match.span()
        if _overlaps(start, end):
            decisions.append(
                PatchDecision(src=src, dst=dst, applied=False, reason="overlap")
            )
            continue

        occupied.append((start, end))
        edits.append((start, end, src, dst))
        decisions.append(PatchDecision(src=src, dst=dst, applied=True, reason="ok"))

    if not edits:
        return nfc, decisions

    total_src_chars = sum(end - start for start, end, _s, _d in edits)
    if total_src_chars > max(12, int(len(nfc.strip()) * max_total_change_ratio)):
        rejected = [
            PatchDecision(src=d.src, dst=d.dst, applied=False, reason="excessive_edit_ratio")
            if d.applied
            else d
            for d in decisions
        ]
        return nfc, rejected

    edits.sort(key=lambda item: item[0])
    out_parts: list[str] = []
    cursor = 0
    for start, end, _src, dst in edits:
        out_parts.append(nfc[cursor:start])
        out_parts.append(dst)
        cursor = end
    out_parts.append(nfc[cursor:])
    return "".join(out_parts), decisions


def build_contextual_patch_prompt(
    text: str,
    *,
    keywords: Sequence[str] = (),
    context_hint: str = "",
) -> str:
    """Build a compact ChatML prompt requesting ONLY phrase-level JSON patches."""
    clean_kw = [str(k).strip() for k in keywords if str(k).strip()][:40]
    kw_line = ", ".join(clean_kw) if clean_kw else "Live Caption, Live-Type, API, repo, GitHub"
    ctx_line = f"\nNgữ cảnh ngắn: {context_hint.strip()[:160]}" if context_hint.strip() else ""
    system_prompt = (
        "Bạn là bộ phát hiện lỗi nghe nhầm thuật ngữ Việt–Anh. "
        "KHÔNG viết lại câu. KHÔNG sửa số liệu, đơn vị, hoặc từ phủ định (không, chưa, đừng). "
        "Chỉ trả về mảng JSON các cụm từ sai chắc chắn theo mẫu "
        '[{"from":"cụm nghe nhầm","to":"thuật ngữ đúng"}]. '
        "Nếu không chắc chắn hoặc câu đã đúng, trả về [].\n"
        f"Thuật ngữ ưu tiên: {kw_line}{ctx_line}"
    )
    return (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{text.strip()}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )
