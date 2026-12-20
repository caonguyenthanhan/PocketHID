"""Pure offline evaluator for PocketHID Phase 2 Shadow Mode traces.

NOT wired into the live dictation/Agent pipeline (Phase 2 stays disabled by
default). Strictly separates:
- ``true_fix``: AI proposed X != orig, and user actually changed orig -> X.
- ``false_correction``: AI proposed X != orig, and user accepted orig unchanged.
- ``mismatch_or_partial``: AI proposed X != orig, and user edited orig -> Y
  where Y != orig and Y != X (NOT counted as false_correction because Y may be
  a partial fix, alternate phrasing, or a change of user intent).
- ``safe_abstention``: AI abstained, and user accepted orig unchanged.
- ``missed_fix``: AI abstained, and user edited orig -> Y.
- ``insufficient_evidence``: pending feedback, rejected_undo without ground
  truth target text, or missing shadow proposal.

Also keeps **measured TTCR** (``ttcr_measured_ms`` from real user feedback)
strictly separated from **estimated TTCR** (``ttcr_estimated_s`` from offline
audio benchmarks).
"""

from __future__ import annotations

from collections import Counter
import statistics
from typing import Any, Iterable, Mapping

OUTCOME_TRUE_FIX = "true_fix"
OUTCOME_FALSE_CORRECTION = "false_correction"
OUTCOME_MISMATCH_OR_PARTIAL = "mismatch_or_partial"
OUTCOME_SAFE_ABSTENTION = "safe_abstention"
OUTCOME_MISSED_FIX = "missed_fix"
OUTCOME_INSUFFICIENT_EVIDENCE = "insufficient_evidence"


def _norm(text: Any) -> str:
    return " ".join(str(text or "").strip().split()).lower()


def classify_shadow_outcome(entry: Mapping[str, Any]) -> str:
    """Classify one ``EvalTraceEntry`` dict into an honest Shadow Mode outcome."""
    proposal = entry.get("shadow_proposal")
    if not isinstance(proposal, Mapping):
        return OUTCOME_INSUFFICIENT_EVIDENCE

    user_status = str(entry.get("user_status") or "pending").strip().lower()
    if user_status not in ("accepted", "edited"):
        # Includes "pending" and "rejected_undo" (undo alone lacks intended text).
        return OUTCOME_INSUFFICIENT_EVIDENCE

    orig_norm = _norm(entry.get("final_text") or entry.get("raw_text"))
    would_abstain = bool(proposal.get("would_abstain", False))
    cand_norm = _norm(proposal.get("candidate"))
    proposed_change = (not would_abstain) and bool(cand_norm) and (cand_norm != orig_norm)

    if user_status == "accepted":
        return OUTCOME_FALSE_CORRECTION if proposed_change else OUTCOME_SAFE_ABSTENTION

    # user_status == "edited"
    edited_norm = _norm(entry.get("user_edited"))
    if not edited_norm:
        return OUTCOME_INSUFFICIENT_EVIDENCE
    if edited_norm == orig_norm:
        return OUTCOME_FALSE_CORRECTION if proposed_change else OUTCOME_SAFE_ABSTENTION
    if not proposed_change:
        return OUTCOME_MISSED_FIX
    if edited_norm == cand_norm:
        return OUTCOME_TRUE_FIX
    return OUTCOME_MISMATCH_OR_PARTIAL


def summarize_shadow_traces(
    entries: Iterable[Mapping[str, Any]],
    *,
    estimated_ttcr_s: float | None = None,
) -> dict[str, Any]:
    """Aggregate Shadow Mode metrics without conflating mismatches or TTCR kinds."""
    counts: Counter[str] = Counter()
    measured_ttcr_ms: list[float] = []
    shadow_lat_ms: list[float] = []

    for entry in entries:
        outcome = classify_shadow_outcome(entry)
        counts[outcome] += 1

        if int(entry.get("user_feedback_ts", 0) or 0) > 0:
            raw_ttcr = float(entry.get("ttcr_ms", 0.0) or 0.0)
            if raw_ttcr > 0.0:
                measured_ttcr_ms.append(raw_ttcr)

        proposal = entry.get("shadow_proposal")
        if isinstance(proposal, Mapping):
            lat = proposal.get("latency_ms")
            if isinstance(lat, (int, float)) and lat >= 0.0:
                shadow_lat_ms.append(float(lat))

    true_fix = counts[OUTCOME_TRUE_FIX]
    false_corr = counts[OUTCOME_FALSE_CORRECTION]
    mismatch = counts[OUTCOME_MISMATCH_OR_PARTIAL]
    safe_abs = counts[OUTCOME_SAFE_ABSTENTION]
    missed = counts[OUTCOME_MISSED_FIX]
    insufficient = counts[OUTCOME_INSUFFICIENT_EVIDENCE]

    total = sum(counts.values())
    evaluable = total - insufficient
    fix_denom = true_fix + missed + mismatch
    preserve_denom = safe_abs + false_corr

    return {
        "total_traces": total,
        "evaluable_traces": evaluable,
        "insufficient_evidence": insufficient,
        "counts": {
            OUTCOME_TRUE_FIX: true_fix,
            OUTCOME_FALSE_CORRECTION: false_corr,
            OUTCOME_MISMATCH_OR_PARTIAL: mismatch,
            OUTCOME_SAFE_ABSTENTION: safe_abs,
            OUTCOME_MISSED_FIX: missed,
            OUTCOME_INSUFFICIENT_EVIDENCE: insufficient,
        },
        "fix_rate": round(true_fix / fix_denom, 4) if fix_denom else None,
        "false_correction_rate": round(false_corr / preserve_denom, 4) if preserve_denom else None,
        "mismatch_rate": round(mismatch / evaluable, 4) if evaluable else None,
        "abstention_rate": round((safe_abs + missed) / evaluable, 4) if evaluable else None,
        "shadow_latency_p50_ms": round(statistics.median(shadow_lat_ms), 2) if shadow_lat_ms else None,
        "ttcr_measured_ms_median": round(statistics.median(measured_ttcr_ms), 2) if measured_ttcr_ms else None,
        "ttcr_measured_samples": len(measured_ttcr_ms),
        "ttcr_estimated_s": round(float(estimated_ttcr_s), 2) if estimated_ttcr_s is not None else None,
    }
