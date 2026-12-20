"""Reproducible offline STT & correction benchmark harness for PocketHID.

Supports:
  1. Text-only baseline / correction eval (`--seed docs/eval_seed_context.json`).
  2. Real audio STT benchmark (`--manifest ~/.pockethid/eval_audio/manifest.jsonl`).

Always uses local_files_only=True (zero network downloads) and guards free RAM
before loading large models like faster-whisper-large-v3-turbo.
Reports CER, WER, per-category & per-domain breakdowns, avg_logprob,
no_speech_prob, negation/number/unit violations, latency P50/P95, and estimated
Time-to-Correct-Result (STT wait + estimated manual edit seconds).
"""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import re
import statistics
import sys
import time
from typing import Any

REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from pockethid_desktop.agent_engine import AgentCommandEngine
from pockethid_desktop.context_glossary import DEFAULT_USER_ALIASES, PersonalGlossary
from pockethid_desktop.stt_engine import FasterWhisperEngine
from pockethid_desktop.voice_commands import DictationText, VoiceCommandParser

_WORD_RE = re.compile(r"\w+", re.UNICODE)
_NEG_RE = re.compile(r"(?<!\w)(?:đừng|chớ|không|chưa|chẳng|not|never|don['’]?t)(?!\w)", re.I)
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
_UNIT_RE = re.compile(r"(?<=\d|\s)(kv|mva|mw|kw|ka|hz|ms|gb|mb|kb|ma|pu|°c|%)(?!\w)", re.I)
MANUAL_EDIT_SECONDS_PER_CHAR = 0.25  # ~40 WPM correction overhead estimate


def _free_ram_mb() -> float:
    if sys.platform != "win32":
        return -1.0
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(stat)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return round(stat.ullAvailPhys / (1024 * 1024), 1)
    except Exception:
        return -1.0


def levenshtein(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    if not seq_a:
        return len(seq_b)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, ca in enumerate(seq_a, 1):
        curr = [i]
        for j, cb in enumerate(seq_b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def run_seed_eval(seed_path: Path) -> dict[str, Any]:
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    glossary = PersonalGlossary(aliases=dict(DEFAULT_USER_ALIASES), enabled=True)
    parser = VoiceCommandParser(enable_commands=True, enable_inline_punctuation=True)
    agent = AgentCommandEngine(ai_fallback_enabled=False)

    dict_total = dict_fixed = dict_false_corr = dict_preserve_total = 0
    agent_total = agent_exact = agent_unintended = 0
    lat_ms: list[float] = []
    by_category: dict[str, dict[str, int]] = {}
    rows: list[dict[str, Any]] = []

    for c in data.get("cases", []):
        cat = str(c.get("category", "uncategorized"))
        cat_stat = by_category.setdefault(cat, {"total": 0, "exact": 0, "violations": 0})
        cat_stat["total"] += 1
        t0 = time.perf_counter()
        if c["mode"] == "dictation":
            dict_total += 1
            raw = c["stt_text"]
            glossed = glossary.apply(raw)
            parsed = parser.parse(glossed)
            out = parsed.text if isinstance(parsed, DictationText) else glossed
            ms = (time.perf_counter() - t0) * 1000.0
            lat_ms.append(ms)
            must_keep = c.get("must_preserve", [])
            broke_keep = any(tok.lower() not in out.lower() for tok in must_keep)
            exact = out.strip().lower() == c["expected"].strip().lower()
            if exact:
                cat_stat["exact"] += 1
            if c["expected"].strip().lower() == raw.strip().lower():
                dict_preserve_total += 1
                if out.strip().lower() != raw.strip().lower() or broke_keep:
                    dict_false_corr += 1
                    cat_stat["violations"] += 1
            else:
                if exact:
                    dict_fixed += 1
                elif broke_keep:
                    dict_false_corr += 1
                    cat_stat["violations"] += 1
            rows.append(
                {
                    "id": c["id"],
                    "category": cat,
                    "domain": c.get("domain", "general"),
                    "mode": "dictation",
                    "exact": exact,
                    "false_corr": broke_keep,
                    "ms": round(ms, 3),
                    "out": out,
                }
            )
        else:
            agent_total += 1
            plan = agent.plan(c["stt_text"])
            ms = (time.perf_counter() - t0) * 1000.0
            lat_ms.append(ms)
            got_keys = [list(s.keys) for s in plan.steps]
            exp_keys = c.get("expected_keys", [])
            exact = got_keys == exp_keys and (
                "expected_tier" not in c or plan.tier == c["expected_tier"]
            )
            if exact:
                agent_exact += 1
                cat_stat["exact"] += 1
            if not exp_keys and got_keys:
                agent_unintended += 1
                cat_stat["violations"] += 1
            rows.append(
                {
                    "id": c["id"],
                    "category": cat,
                    "domain": c.get("domain", "general"),
                    "mode": "agent",
                    "exact": exact,
                    "tier": plan.tier,
                    "got_keys": got_keys,
                    "ms": round(ms, 3),
                }
            )

    dict_fix_needed = dict_total - dict_preserve_total
    return {
        "kind": "seed_deterministic_baseline",
        "seed": str(seed_path),
        "total_cases": dict_total + agent_total,
        "dictation_total": dict_total,
        "dictation_fix_needed": dict_fix_needed,
        "dictation_exact_fix_hits": dict_fixed,
        "dictation_preserve_total": dict_preserve_total,
        "dictation_false_corrections": dict_false_corr,
        "agent_total": agent_total,
        "agent_exact": agent_exact,
        "agent_unintended_actions": agent_unintended,
        "latency_p50_ms": _percentile(lat_ms, 50),
        "latency_p95_ms": _percentile(lat_ms, 95),
        "by_category": by_category,
        "rows": rows,
    }


def run_audio_benchmark(
    manifest_path: Path, models: list[str], min_free_ram_mb: float
) -> dict[str, Any]:
    cases = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    results: dict[str, Any] = {
        "kind": "audio_stt_benchmark",
        "manifest": str(manifest_path),
        "samples": len(cases),
        "models": [],
    }
    for model_id in models:
        free_mb = _free_ram_mb()
        if free_mb > 0 and free_mb < min_free_ram_mb:
            results["models"].append(
                {
                    "model": model_id,
                    "skipped": True,
                    "reason": f"Free RAM {free_mb} MB < {min_free_ram_mb} MB",
                }
            )
            continue
        engine = FasterWhisperEngine(model_size=model_id, device="cpu", compute_type="int8")
        if not engine.prewarm_if_cached():
            results["models"].append(
                {"model": model_id, "skipped": True, "reason": "not cached locally"}
            )
            continue

        cers: list[float] = []
        wers: list[float] = []
        lat_ms: list[float] = []
        ttcr_s: list[float] = []
        avg_lps: list[float] = []
        cat_cers: dict[str, list[float]] = {}
        neg_kept = neg_total = num_kept = num_total = unit_kept = unit_total = 0
        details: list[dict[str, Any]] = []

        for item in cases:
            wav_bytes = Path(item["audio_path"]).read_bytes()
            ref = str(item.get("reference", "")).strip()
            cat = str(item.get("category", "general"))
            meta = engine.transcribe_with_meta(
                wav_bytes,
                language=str(item.get("language", "vi")),
                initial_prompt_override=item.get("prompt"),
            )
            hyp = meta.text.strip()
            ms = meta.elapsed_ms
            lat_ms.append(ms)
            if meta.avg_logprob is not None:
                avg_lps.append(meta.avg_logprob)

            char_dist = levenshtein(ref.lower(), hyp.lower())
            word_dist = levenshtein(
                _WORD_RE.findall(ref.lower()), _WORD_RE.findall(hyp.lower())
            )
            cer = char_dist / max(1, len(ref))
            wer = word_dist / max(1, len(_WORD_RE.findall(ref)))
            cers.append(cer)
            wers.append(wer)
            cat_cers.setdefault(cat, []).append(cer)
            ttcr_s.append(ms / 1000.0 + char_dist * MANUAL_EDIT_SECONDS_PER_CHAR)

            ref_neg = sorted(m.lower() for m in _NEG_RE.findall(ref))
            if ref_neg:
                neg_total += 1
                hyp_neg = sorted(m.lower() for m in _NEG_RE.findall(hyp))
                if all(hyp_neg.count(t) >= ref_neg.count(t) for t in set(ref_neg)):
                    neg_kept += 1
            ref_num = sorted(_NUM_RE.findall(ref))
            if ref_num:
                num_total += 1
                if sorted(_NUM_RE.findall(hyp)) == ref_num:
                    num_kept += 1
            ref_unit = sorted(u.lower() for u in _UNIT_RE.findall(ref))
            if ref_unit:
                unit_total += 1
                if sorted(u.lower() for u in _UNIT_RE.findall(hyp)) == ref_unit:
                    unit_kept += 1

            details.append(
                {
                    "id": item.get("id", ""),
                    "category": cat,
                    "domain": item.get("domain", "general"),
                    "ref": ref,
                    "hyp": hyp,
                    "cer": round(cer, 4),
                    "wer": round(wer, 4),
                    "elapsed_ms": round(ms, 1),
                    "avg_logprob": round(meta.avg_logprob, 4) if meta.avg_logprob is not None else None,
                    "no_speech_prob": round(meta.no_speech_prob, 4) if meta.no_speech_prob is not None else None,
                }
            )

        engine.unload()
        results["models"].append(
            {
                "model": model_id,
                "samples": len(cases),
                "avg_cer": round(statistics.mean(cers), 4) if cers else 0.0,
                "avg_wer": round(statistics.mean(wers), 4) if wers else 0.0,
                "avg_logprob": round(statistics.mean(avg_lps), 4) if avg_lps else None,
                "latency_p50_ms": _percentile(lat_ms, 50),
                "latency_p95_ms": _percentile(lat_ms, 95),
                "est_ttcr_p50_s": _percentile(ttcr_s, 50),
                "est_ttcr_p95_s": _percentile(ttcr_s, 95),
                "negation_preserved": f"{neg_kept}/{neg_total}",
                "number_preserved": f"{num_kept}/{num_total}",
                "unit_preserved": f"{unit_kept}/{unit_total}",
                "by_category_cer": {
                    k: round(statistics.mean(v), 4) for k, v in sorted(cat_cers.items())
                },
                "details": details,
            }
        )
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=Path, default=None, help="Run text-level seed evaluation JSON")
    ap.add_argument("--manifest", type=Path, default=None, help="Run audio-backed STT JSONL manifest")
    ap.add_argument(
        "--models",
        nargs="+",
        default=[
            "mad1999/pho-whisper-small-ct2",
            "Systran/faster-whisper-small",
            "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        ],
    )
    ap.add_argument("--min-free-ram-mb", type=float, default=1800.0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    out_payload: dict[str, Any] = {}
    if args.seed is not None:
        out_payload["seed_eval"] = run_seed_eval(args.seed)
    if args.manifest is not None:
        out_payload["audio_eval"] = run_audio_benchmark(
            args.manifest, args.models, args.min_free_ram_mb
        )
    if not out_payload:
        ap.error("Provide --seed and/or --manifest.")

    rendered = json.dumps(out_payload, ensure_ascii=False, indent=2)
    if args.out is not None:
        args.out.write_text(rendered, encoding="utf-8")
        print(f"WROTE {args.out}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
