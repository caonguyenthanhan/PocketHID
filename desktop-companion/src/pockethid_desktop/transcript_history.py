"""100% local Anti-Loss Transcript History buffer for PocketHID Desktop (v2.4.0).

Protects long dictated passages (especially lock-screen recordings) from ever
being lost when the user forgets to focus a text cursor or switches windows.
Stored strictly locally under ``~/.pockethid/recent_transcripts.json`` with a
bounded ring buffer (default 30 entries) and atomic writes.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path
import secrets
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MAX_HISTORY_ENTRIES: int = 30
MAX_ENTRY_CHARS: int = 4000


def default_history_path() -> Path:
    """Return the default local anti-loss transcript history file path."""
    return Path.home() / ".pockethid" / "recent_transcripts.json"


@dataclass(frozen=True)
class TranscriptEntry:
    """Single locally saved dictation record."""

    timestamp: int
    source: str
    text: str
    window_title: str = ""
    char_count: int = 0
    unfocused_fallback: bool = False


class TranscriptHistory:
    """Thread-safe bounded ring buffer persisting recent dictations locally."""

    def __init__(
        self,
        *,
        history_path: Path | None = None,
        max_entries: int = DEFAULT_MAX_HISTORY_ENTRIES,
    ) -> None:
        self._path = history_path
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._entries: deque[TranscriptEntry] = deque(maxlen=self._max_entries)
        if self._path is not None:
            self._load_locked()

    def _load_locked(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, list):
                return
            for item in raw[-self._max_entries :]:
                if not isinstance(item, dict):
                    continue
                text = str(item.get("text") or "")
                if not text:
                    continue
                self._entries.append(
                    TranscriptEntry(
                        timestamp=max(0, int(item.get("timestamp") or 0)),
                        source=str(item.get("source") or "phone"),
                        text=text[:MAX_ENTRY_CHARS],
                        window_title=str(item.get("window_title") or "")[:64],
                        char_count=len(text[:MAX_ENTRY_CHARS]),
                        unfocused_fallback=bool(item.get("unfocused_fallback", False)),
                    )
                )
        except Exception:
            logger.debug("Ignoring unreadable transcript history file", exc_info=True)

    def _save_locked(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(
                [asdict(e) for e in self._entries],
                ensure_ascii=False,
                indent=2,
            ) + "\n"
            tmp = self._path.with_name(f"{self._path.name}.{secrets.token_hex(4)}.tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            logger.debug("Failed to persist transcript history", exc_info=True)

    def record(
        self,
        text: str,
        *,
        source: str = "phone",
        window_title: str = "",
        unfocused_fallback: bool = False,
        timestamp: int | None = None,
    ) -> TranscriptEntry | None:
        """Save a committed dictation utterance locally (newest stored at tail)."""
        if not isinstance(text, str) or not text.strip():
            return None
        clean_text = text[:MAX_ENTRY_CHARS]
        entry = TranscriptEntry(
            timestamp=int(time.time()) if timestamp is None else max(0, int(timestamp)),
            source=str(source or "phone")[:16],
            text=clean_text,
            window_title=str(window_title or "")[:64],
            char_count=len(clean_text),
            unfocused_fallback=bool(unfocused_fallback),
        )
        with self._lock:
            self._entries.append(entry)
            self._save_locked()
        return entry

    def latest(self) -> TranscriptEntry | None:
        """Return the most recently saved transcript entry, or ``None``."""
        with self._lock:
            return self._entries[-1] if self._entries else None

    def list_items(self) -> list[dict[str, Any]]:
        """Return entries newest-first as plain dicts for UI display."""
        with self._lock:
            return [asdict(e) for e in reversed(self._entries)]

    def clear(self) -> None:
        """Erase all saved local transcript entries and remove persisted data."""
        with self._lock:
            self._entries.clear()
            if self._path is not None:
                try:
                    if self._path.exists():
                        self._path.unlink()
                except OSError:
                    self._save_locked()
