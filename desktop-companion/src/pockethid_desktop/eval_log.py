"""Privacy-safe, opt-in 4-stage evaluation trace logger for PocketHID.

Disabled by default (``enabled=False``). When explicitly enabled by the user
to collect local evaluation data (``raw -> glossary -> tiny_ai -> final ->
user_status/user_edited``), writes bounded JSONL traces locally under
``~/.pockethid/eval_traces.jsonl`` with TTL pruning, coarse 6-domain
classification (``electrical | dev | qa | video | work_chat | general``),
optional Shadow Mode proposals (never mutating user text), and one-call
``clear()``.

Never transmits data over the network.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any
import uuid

logger = logging.getLogger(__name__)

DEFAULT_MAX_EVAL_ENTRIES: int = 500
DEFAULT_EVAL_TTL_DAYS: int = 14
MAX_TRACE_TEXT_CHARS: int = 1000

VALID_APP_CLASSES: tuple[str, ...] = (
    "electrical",
    "dev",
    "qa",
    "video",
    "work_chat",
    "general",
)

VALID_USER_STATUSES: frozenset[str] = frozenset(
    {"pending", "accepted", "edited", "rejected_undo"}
)


def classify_app_class(window_title: str) -> str:
    """Map a foreground window title to one of 6 coarse domain hints.

    Window titles are a **weak secondary signal** — apps like browsers or AI
    chats span multiple topics, so ambiguous titles fall back to ``"general"``.
    """
    t = (window_title or "").strip().lower()
    if not t:
        return "general"
    if any(
        k in t
        for k in (
            "pscad",
            "etap",
            "digsilent",
            "powerfactory",
            "matlab",
            "simulink",
            "autocad electrical",
            "trv",
        )
    ):
        return "electrical"
    if any(
        k in t
        for k in (
            "capcut",
            "premiere",
            "davinci",
            "resolve",
            "obs studio",
            "vegas",
            "filmora",
            "camtasia",
        )
    ):
        return "video"
    if any(
        k in t
        for k in ("jira", "testrail", "qase", "postman", "cypress", "playwright", "qa testing")
    ):
        return "qa"
    if any(
        k in t
        for k in (
            "visual studio",
            "vs code",
            "vscode",
            "android studio",
            "pycharm",
            "intellij",
            "antigravity",
            "cursor",
            "terminal",
            "powershell",
            "github",
            "git bash",
        )
    ):
        return "dev"
    if any(
        k in t
        for k in ("zalo", "slack", "microsoft teams", "outlook", "gmail", "telegram", "discord")
    ):
        return "work_chat"
    return "general"


def default_eval_log_path() -> Path:
    """Return the default local opt-in evaluation JSONL path."""
    env_override = os.environ.get("POCKETHID_EVAL_LOG_PATH", "").strip()
    if env_override:
        return Path(env_override)
    return Path.home() / ".pockethid" / "eval_traces.jsonl"


@dataclass(frozen=True)
class EvalTraceEntry:
    """Single privacy-bounded pipeline trace distinguishing AI output vs user outcome."""

    trace_id: str
    timestamp: int
    source: str
    capture_mode: str
    app_class: str
    decision: str
    stt_model: str = ""
    stt_elapsed_ms: float = 0.0
    stt_avg_logprob: float | None = None
    stt_hypotheses: list[str] = field(default_factory=list)
    raw_text: str = ""
    after_glossary: str = ""
    after_punctuation: str = ""
    after_tiny_ai: str = ""
    tiny_ai_mode: str = "off"
    tiny_ai_model: str = ""
    tiny_ai_elapsed_ms: float = 0.0
    tiny_ai_reject_reason: str = ""
    final_text: str = ""
    shadow_proposal: dict[str, Any] | None = None
    user_status: str = "pending"
    user_edited: str = ""
    feedback_reason: str = ""
    user_feedback_ts: int = 0
    ttcr_ms: float = 0.0
    total_ms: float = 0.0


def _clamp_text(value: str) -> str:
    s = str(value or "")
    if len(s) > MAX_TRACE_TEXT_CHARS:
        return s[:MAX_TRACE_TEXT_CHARS]
    return s


class EvalTraceLogger:
    """Opt-in, TTL-pruned, bounded JSONL logger for 4-stage + feedback evaluation."""

    def __init__(
        self,
        log_path: Path | None = None,
        *,
        enabled: bool = False,
        max_entries: int = DEFAULT_MAX_EVAL_ENTRIES,
        ttl_days: int = DEFAULT_EVAL_TTL_DAYS,
    ) -> None:
        self._lock = threading.Lock()
        self.log_path = log_path
        self.enabled = bool(enabled)
        self.max_entries = max(1, int(max_entries))
        self.ttl_seconds = max(1, int(ttl_days)) * 86400

    def _resolved_path(self) -> Path | None:
        return self.log_path if self.log_path is not None else default_eval_log_path()

    def record(
        self,
        *,
        source: str,
        capture_mode: str,
        window_title: str,
        decision: str,
        raw_text: str,
        after_glossary: str = "",
        after_punctuation: str = "",
        after_tiny_ai: str = "",
        final_text: str = "",
        stt_model: str = "",
        stt_elapsed_ms: float = 0.0,
        stt_avg_logprob: float | None = None,
        stt_hypotheses: list[str] | None = None,
        tiny_ai_mode: str = "off",
        tiny_ai_model: str = "",
        tiny_ai_elapsed_ms: float = 0.0,
        tiny_ai_reject_reason: str = "",
        shadow_proposal: dict[str, Any] | None = None,
        total_ms: float = 0.0,
        timestamp: int | None = None,
        trace_id: str | None = None,
    ) -> EvalTraceEntry | None:
        """Persist one trace iff ``self.enabled`` is True."""
        with self._lock:
            if not self.enabled:
                return None
            target = self._resolved_path()
            if target is None:
                return None
            ts = int(time.time()) if timestamp is None else int(timestamp)
            clean_hyps = [
                _clamp_text(h) for h in (stt_hypotheses or [])[:3] if str(h or "").strip()
            ]
            entry = EvalTraceEntry(
                trace_id=trace_id or uuid.uuid4().hex[:12],
                timestamp=ts,
                source=str(source or ""),
                capture_mode=str(capture_mode or "dictation"),
                app_class=classify_app_class(window_title),
                decision=str(decision or ""),
                stt_model=str(stt_model or ""),
                stt_elapsed_ms=round(max(0.0, float(stt_elapsed_ms)), 2),
                stt_avg_logprob=(
                    round(float(stt_avg_logprob), 4)
                    if stt_avg_logprob is not None
                    else None
                ),
                stt_hypotheses=clean_hyps,
                raw_text=_clamp_text(raw_text),
                after_glossary=_clamp_text(after_glossary),
                after_punctuation=_clamp_text(after_punctuation),
                after_tiny_ai=_clamp_text(after_tiny_ai),
                tiny_ai_mode=str(tiny_ai_mode or "off"),
                tiny_ai_model=str(tiny_ai_model or ""),
                tiny_ai_elapsed_ms=round(max(0.0, float(tiny_ai_elapsed_ms)), 2),
                tiny_ai_reject_reason=str(tiny_ai_reject_reason or ""),
                final_text=_clamp_text(final_text),
                shadow_proposal=dict(shadow_proposal) if isinstance(shadow_proposal, dict) else None,
                user_status="pending",
                total_ms=round(max(0.0, float(total_ms)), 2),
            )
            items = self._read_entries_locked(target, now_ts=ts)
            items.append(asdict(entry))
            self._write_entries_locked(target, items)
            return entry

    def record_feedback(
        self,
        trace_id: str,
        *,
        user_status: str,
        user_edited: str = "",
        feedback_reason: str = "",
        feedback_ts: int | None = None,
        ttcr_ms: float | None = None,
    ) -> bool:
        """Attach user acceptance/edit/undo outcome to an existing trace.

        Strictly distinguishes **what the AI emitted** (``final_text``) from
        **what the user actually accepted or corrected** (``user_status`` &
        ``user_edited``), enabling honest False-Correction Rate and
        Time-to-Correct-Result measurement without global keylogging.
        """
        status = str(user_status or "").strip().lower()
        if status not in VALID_USER_STATUSES:
            raise ValueError(
                f"user_status must be one of {sorted(VALID_USER_STATUSES)}, got {user_status!r}."
            )
        clean_id = str(trace_id or "").strip()
        if not clean_id:
            return False

        with self._lock:
            if not self.enabled:
                return False
            target = self._resolved_path()
            if target is None:
                return False
            now_ts = int(time.time()) if feedback_ts is None else int(feedback_ts)
            items = self._read_entries_locked(target, now_ts=now_ts)
            matched = False
            for item in reversed(items):
                if item.get("trace_id") == clean_id:
                    item["user_status"] = status
                    item["user_edited"] = _clamp_text(user_edited) if status == "edited" else ""
                    item["feedback_reason"] = (
                        _clamp_text(feedback_reason)[:64]
                        if status == "rejected_undo"
                        else ""
                    )
                    item["user_feedback_ts"] = now_ts
                    if ttcr_ms is not None:
                        item["ttcr_ms"] = round(max(0.0, float(ttcr_ms)), 2)
                    else:
                        base_ts = int(item.get("timestamp", now_ts))
                        base_ms = float(item.get("total_ms", 0.0) or 0.0)
                        item["ttcr_ms"] = round(
                            base_ms + max(0, now_ts - base_ts) * 1000.0, 2
                        )
                    matched = True
                    break
            if matched:
                self._write_entries_locked(target, items)
            return matched

    def _read_entries_locked(self, target: Path, *, now_ts: int) -> list[dict[str, Any]]:
        if not target.exists():
            return []
        cutoff = now_ts - self.ttl_seconds
        kept: list[dict[str, Any]] = []
        try:
            for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if isinstance(obj, dict) and int(obj.get("timestamp", 0)) >= cutoff:
                    kept.append(obj)
        except OSError:
            logger.debug("Failed reading eval trace log", exc_info=True)
            return []
        except Exception:
            logger.debug("Skipping corrupted eval trace log", exc_info=True)
            return []
        return kept

    def _write_entries_locked(self, target: Path, items: list[dict[str, Any]]) -> None:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if len(items) > self.max_entries:
                items = items[-self.max_entries :]
            tmp = target.with_suffix(target.suffix + ".tmp")
            payload = "\n".join(json.dumps(it, ensure_ascii=False) for it in items) + "\n"
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(target)
        except OSError:
            logger.debug("Failed writing eval trace log", exc_info=True)

    def list_entries(self, *, now_ts: int | None = None) -> list[dict[str, Any]]:
        """Return non-expired traces in chronological order."""
        ts = int(time.time()) if now_ts is None else int(now_ts)
        with self._lock:
            target = self._resolved_path()
            if target is None:
                return []
            return self._read_entries_locked(target, now_ts=ts)

    def clear(self) -> None:
        """Delete all stored evaluation traces immediately."""
        with self._lock:
            target = self._resolved_path()
            if target is None:
                return
            try:
                if target.exists():
                    target.unlink()
            except OSError:
                try:
                    target.write_text("", encoding="utf-8")
                except OSError:
                    logger.debug("Failed clearing eval trace log", exc_info=True)
