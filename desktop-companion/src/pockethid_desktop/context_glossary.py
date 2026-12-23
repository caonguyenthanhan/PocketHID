"""0 ms Personal Vocabulary Auto-Correct & Compact Domain Context Window (v2.2.0).

Addresses real-world Vietnamese + English code-switching STT errors without
requiring heavy long-context LLM prompts:

1. ``PersonalGlossary`` (0 ms, 0 MB RAM): applies user-customizable + built-in
   tech alias replacements with Unicode word-boundary protection and Vietnamese
   compound-word negative guards (e.g. ``"áp" -> "app"`` NEVER corrupts
   ``"áp lực"``, ``"huyết áp"``, ``"áp dụng"``, ``"điện áp"``).
2. ``DomainContextWindow`` (~250-400 tokens total): tracks the active foreground
   window title (local-only, zero screenshots), the user's top domain keywords,
   and a 3-sentence rolling tail (auto-expiring after 3 minutes or app switch)
   to keep CPU Tiny LLM edits fast (< 1-2s) and domain-accurate.
"""

from __future__ import annotations

from collections import deque
import re
import threading
import time
from typing import Callable, Mapping, Sequence
import unicodedata

DEFAULT_USER_KEYWORDS: tuple[str, ...] = (
    "Tiny LLM",
    "Context Window",
    "Live Caption",
    "Google Speech-to-Text",
    "Agent",
    "README",
    "repo",
    "PocketHID",
    "Bluetooth",
    "Wi-Fi",
    "GitHub",
    "API",
    "Python",
    "Kotlin",
    "Windows",
    "Android",
    "RAM",
    "CPU",
    "GPU",
    "model",
    "prompt",
    "PWA",
    "Safari",
    "iPhone",
)

# High-confidence built-in STT homophone fixes observed in real VI+EN dictation
DEFAULT_USER_ALIASES: dict[str, str] = {
    "tia libya": "Tiny LLM",
    "timmy yêu em": "Tiny LLM",
    "tiny yêu em": "Tiny LLM",
    "concert windows": "Context Window",
    "con tếch win đô": "Context Window",
    "like cắp sừng": "Live Caption",
    "lai cáp sần": "Live Caption",
    "lai cop sen": "Live Caption",
    "like copsen": "Live Caption",
    "like caption": "Live Caption",
    "lai tai": "Live-Type",
    "lai tuai": "Live-Type",
    "mờ lai": "Live-Type",
    "google earth to test": "Google Speech-to-Text",
    "google speak to text": "Google Speech-to-Text",
    "rét mây": "README",
    "rít mi": "README",
    "ri bô": "repo",
    "rì pô": "repo",
    "azern": "Agent",
    "ây dần": "Agent",
    "bị up a": "PWA",
    "pê đúp a": "PWA",
    "pô két": "PocketHID",
    "pô két ai đi": "PocketHID",
    "tini ai": "Tiny AI",
    "thanh tát ba": "thanh taskbar",
    "quý ghệ": "widget",
    "nút lu": "nút Lưu",
    "độ chính xét": "độ chính xác",
}

DEFAULT_ENABLED_GLOSSARY_PACKS: tuple[str, ...] = ("programming_ai",)

BUILTIN_GLOSSARY_PACKS: dict[str, dict[str, object]] = {
    "programming_ai": {
        "id": "programming_ai",
        "name": "Lập trình & AI",
        "description": "Thuật ngữ dev, GitHub, API, Live Caption, Live-Type, Tiny AI.",
        "keywords": [
            "Live Caption",
            "Live-Type",
            "Tiny AI",
            "Tiny LLM",
            "Context Window",
            "Google Speech-to-Text",
            "PocketHID",
            "API",
            "repo",
            "GitHub",
            "commit",
            "branch",
            "build",
            "PR",
            "merge",
            "bug",
            "log",
            "UI/UX",
            "prompt",
            "model",
            "README",
            "PWA",
            "Safari",
            "iPhone",
            "Python",
            "Kotlin",
            "Windows",
            "Android",
            "Bluetooth",
            "Wi-Fi",
            "RAM",
            "CPU",
            "GPU",
        ],
        "aliases": {
            "lai cop sen": "Live Caption",
            "like copsen": "Live Caption",
            "lai cáp sần": "Live Caption",
            "like cắp sừng": "Live Caption",
            "like caption": "Live Caption",
            "lai tai": "Live-Type",
            "lai tuai": "Live-Type",
            "mờ lai": "Live-Type",
            "concert windows": "Context Window",
            "con tếch win đô": "Context Window",
            "tia libya": "Tiny LLM",
            "timmy yêu em": "Tiny LLM",
            "tiny yêu em": "Tiny LLM",
            "tini ai": "Tiny AI",
            "google earth to test": "Google Speech-to-Text",
            "google speak to text": "Google Speech-to-Text",
            "rét mây": "README",
            "rít mi": "README",
            "ri bô": "repo",
            "rì pô": "repo",
            "bị up a": "PWA",
            "pê đúp a": "PWA",
            "pô két": "PocketHID",
            "pô két ai đi": "PocketHID",
            "gít hấp": "GitHub",
            "côm mít": "commit",
            "mợt code": "merge code",
            "bờ ranh": "branch",
            "độ chính xét": "độ chính xác",
        },
    },
    "electrical_eng": {
        "id": "electrical_eng",
        "name": "Kỹ thuật điện",
        "description": "ETAP, PSCAD, TRV, MBA, rơ le, IEC 60909 (giữ nguyên điện áp/sụt áp).",
        "keywords": [
            "ETAP",
            "PSCAD",
            "TRV",
            "MBA",
            "rơ le",
            "sụt áp",
            "mất áp",
            "quá áp",
            "110 kV",
            "220 kV",
            "50 Hz",
            "87T",
            "IEC 60909",
        ],
        "aliases": {
            "ét táp": "ETAP",
            "e táp": "ETAP",
            "pi ét cát": "PSCAD",
            "bê ét cát": "PSCAD",
            "tê rờ vê": "TRV",
            "ai e xê 60909": "IEC 60909",
        },
    },
    "project_mgmt": {
        "id": "project_mgmt",
        "name": "Quản lý dự án & UI",
        "description": "Checklist, Manager, Agent, Release, Hotfix, Taskbar, Widget.",
        "keywords": [
            "Checklist",
            "Manager",
            "Agent",
            "Release",
            "Hotfix",
            "Taskbar",
            "Widget",
            "Review",
            "RC",
            "Stable",
        ],
        "aliases": {
            "chắc list": "Checklist",
            "chét lít": "Checklist",
            "mang đi chờ": "Manager",
            "azern": "Agent",
            "ây dần": "Agent",
            "thanh tát ba": "thanh taskbar",
            "quý ghệ": "widget",
            "nút lu": "nút Lưu",
        },
    },
}


def get_builtin_glossary_packs_meta() -> list[dict[str, object]]:
    """Return UI-friendly metadata for all built-in domain glossary packs."""
    return [
        {
            "id": str(pack["id"]),
            "name": str(pack["name"]),
            "description": str(pack["description"]),
            "keywords": list(pack["keywords"]),  # type: ignore[arg-type]
            "aliases": dict(pack["aliases"]),  # type: ignore[arg-type]
        }
        for pack in BUILTIN_GLOSSARY_PACKS.values()
    ]


def build_effective_glossary(
    *,
    enabled_packs: Sequence[str] = DEFAULT_ENABLED_GLOSSARY_PACKS,
    custom_packs: Sequence[Mapping[str, object]] = (),
    user_keywords: Sequence[str] = (),
    user_aliases: Mapping[str, str] = (),
) -> tuple[list[str], dict[str, str]]:
    """Merge built-in packs, custom packs, and user overrides.

    Precedence (lowest -> highest): built-in packs < custom packs < user overrides.
    """
    seen_kw: set[str] = set()
    keywords: list[str] = []

    def _add_kw(raw: object) -> None:
        item = " ".join(str(raw or "").strip().split())
        if item and item.lower() not in seen_kw:
            seen_kw.add(item.lower())
            keywords.append(item)

    aliases: dict[str, str] = {}

    def _add_aliases(mapping: Mapping[object, object]) -> None:
        for raw_k, raw_v in mapping.items():
            k = unicodedata.normalize("NFC", str(raw_k or "").strip().lower())
            v = unicodedata.normalize("NFC", str(raw_v or "").strip())
            if k and v:
                aliases[k] = v

    for pack_id in enabled_packs:
        pack = BUILTIN_GLOSSARY_PACKS.get(str(pack_id).strip().lower())
        if not pack:
            continue
        for kw in pack.get("keywords", ()):  # type: ignore[union-attr]
            _add_kw(kw)
        pack_aliases = pack.get("aliases")
        if isinstance(pack_aliases, Mapping):
            _add_aliases(pack_aliases)

    for cpack in custom_packs:
        if not isinstance(cpack, Mapping) or not cpack.get("enabled", True):
            continue
        raw_kws = cpack.get("keywords")
        if isinstance(raw_kws, (list, tuple)):
            for kw in raw_kws:
                _add_kw(kw)
        raw_aliases = cpack.get("aliases")
        if isinstance(raw_aliases, Mapping):
            _add_aliases(raw_aliases)

    for kw in user_keywords:
        _add_kw(kw)
    if isinstance(user_aliases, Mapping):
        _add_aliases(user_aliases)

    return keywords[:120], dict(list(aliases.items())[:250])

# Exact deprecated built-in alias pairs removed during config migration.
# Only matches when BOTH key and value equal the old default so user-customized
# entries (e.g. "áp": "áp suất") are always preserved.
DEPRECATED_DEFAULT_ALIASES: dict[str, str] = {
    "áp": "app",
    "asen": "Agent",
    "asian": "Agent",
    "cái lốc": "cái log",
    "like option": "Live Caption",
}


def strip_deprecated_default_aliases(
    aliases: Mapping[str, str],
) -> tuple[dict[str, str], list[str]]:
    """Remove exact deprecated built-in alias pairs while keeping custom values."""
    cleaned: dict[str, str] = {}
    removed: list[str] = []
    for raw_k, raw_v in aliases.items():
        if not isinstance(raw_k, str) or not isinstance(raw_v, str):
            continue
        k = unicodedata.normalize("NFC", raw_k.strip()).lower()
        v = unicodedata.normalize("NFC", raw_v.strip())
        if k in DEPRECATED_DEFAULT_ALIASES and v == DEPRECATED_DEFAULT_ALIASES[k]:
            removed.append(k)
            continue
        cleaned[raw_k] = raw_v
    return cleaned, removed

# Negative Vietnamese compound-word guards so short aliases never corrupt normal prose
_ALIAS_PREV_GUARDS: dict[str, frozenset[str]] = {
    "áp": frozenset(
        {
            "huyết",
            "điện",
            "khí",
            "cao",
            "thấp",
            "tăng",
            "giảm",
            "ổn",
            "quá",
            "chèn",
            "đàn",
            "trấn",
            "gây",
            "chịu",
            "sức",
            "cấp",
            "đồng",
            "bình",
            "hạ",
            "siêu",
            "trung",
            "đo",
            "bơm",
            "nén",
            "biến",
        }
    ),
}

_ALIAS_NEXT_GUARDS: dict[str, frozenset[str]] = {
    "áp": frozenset(
        {
            "lực",
            "dụng",
            "suất",
            "tải",
            "chế",
            "đặt",
            "đảo",
            "giải",
            "sát",
            "giá",
            "thuế",
            "mức",
            "mái",
            "trứng",
            "bức",
            "thầu",
            "phê",
            "kế",
            "điệu",
            "đốc",
        }
    ),
}

_PREV_WORD_RE = re.compile(r"(\w+)[ \t]+$", re.UNICODE)
_NEXT_WORD_RE = re.compile(r"^[ \t]+(\w+)", re.UNICODE)


def _prev_word_lower(text: str, pos: int) -> str:
    m = _PREV_WORD_RE.search(text[:pos])
    return m.group(1).lower() if m else ""


def _next_word_lower(text: str, pos: int) -> str:
    m = _NEXT_WORD_RE.match(text[pos:])
    return m.group(1).lower() if m else ""


class PersonalGlossary:
    """0 ms deterministic Unicode word-boundary auto-correct dictionary."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        aliases: Mapping[str, str] | None = None,
        user_aliases: Mapping[str, str] | None = None,
        include_defaults: bool | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._enabled: bool = bool(enabled)
        if aliases is not None:
            effective_aliases: Mapping[str, str] | None = aliases
            effective_defaults = False if include_defaults is None else bool(include_defaults)
        else:
            effective_aliases = user_aliases
            effective_defaults = True if include_defaults is None else bool(include_defaults)
        self._include_defaults: bool = effective_defaults
        self._user_aliases: dict[str, str] = {}
        self._compiled: list[tuple[str, re.Pattern[str], str]] = []
        self.update(
            enabled=enabled,
            user_aliases=effective_aliases,
            include_defaults=effective_defaults,
        )

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        with self._lock:
            self._enabled = bool(value)

    def set_aliases(self, aliases: Mapping[str, str], *, include_defaults: bool = False) -> None:
        """Replace active alias dictionary and recompile matchers."""
        self.update(user_aliases=aliases, include_defaults=include_defaults)

    def update(
        self,
        *,
        enabled: bool | None = None,
        user_aliases: Mapping[str, str] | None = None,
        include_defaults: bool | None = None,
    ) -> None:
        """Update enabled state or custom user alias map and recompile regexes."""
        with self._lock:
            if enabled is not None:
                self._enabled = bool(enabled)
            if include_defaults is not None:
                self._include_defaults = bool(include_defaults)
            if user_aliases is not None:
                self._user_aliases = {
                    unicodedata.normalize("NFC", str(k).strip().lower()): unicodedata.normalize(
                        "NFC", str(v).strip()
                    )
                    for k, v in user_aliases.items()
                    if str(k).strip() and str(v).strip()
                }

            merged: dict[str, str] = {}
            if self._include_defaults:
                merged.update(DEFAULT_USER_ALIASES)
            merged.update(self._user_aliases)

            # Single-pass longest-first alternation prevents an earlier rule's
            # replacement output from being re-matched by a later shorter rule.
            ordered = sorted(merged.items(), key=lambda kv: (-len(kv[0]), kv[0]))
            compiled: list[tuple[str, re.Pattern[str], str]] = []
            for src, dst in ordered:
                parts = [re.escape(tok) for tok in src.split()]
                if not parts:
                    continue
                body = r"\s+".join(parts)
                pattern = re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE | re.UNICODE)
                compiled.append((src, pattern, dst))
            self._compiled = compiled

    def apply(self, text: str) -> str:
        """Apply glossary replacements safely in a single non-re-entrant pass."""
        if not isinstance(text, str) or not text.strip():
            return text
        with self._lock:
            if not self._enabled or not self._compiled:
                return text
            rules = list(self._compiled)

        nfc = unicodedata.normalize("NFC", text)
        # Collect non-overlapping matches longest-first, leaving already-matched
        # spans untouched so replacements never cascade into each other.
        occupied: list[tuple[int, int]] = []
        edits: list[tuple[int, int, str]] = []

        def _overlaps(start: int, end: int) -> bool:
            for s, e in occupied:
                if start < e and end > s:
                    return True
            return False

        for key, pattern, replacement in rules:
            prev_guard = _ALIAS_PREV_GUARDS.get(key)
            next_guard = _ALIAS_NEXT_GUARDS.get(key)
            for match in pattern.finditer(nfc):
                start, end = match.span()
                if _overlaps(start, end):
                    continue
                if prev_guard and _prev_word_lower(nfc, start) in prev_guard:
                    continue
                if next_guard and _next_word_lower(nfc, end) in next_guard:
                    continue
                occupied.append((start, end))
                edits.append((start, end, replacement))

        if not edits:
            return nfc
        edits.sort(key=lambda item: item[0])
        out_parts: list[str] = []
        cursor = 0
        for start, end, replacement in edits:
            out_parts.append(nfc[cursor:start])
            out_parts.append(replacement)
            cursor = end
        out_parts.append(nfc[cursor:])
        return "".join(out_parts)


MAX_WINDOW_TITLE_CHARS: int = 64


class DomainContextWindow:
    """Compact rolling context window (~250-400 tokens) for STT & Tiny LLM."""

    def __init__(
        self,
        *,
        max_sentences: int = 3,
        max_tail_chars: int = 240,
        ttl_seconds: float = 180.0,
        enabled: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self._max_sentences = max(1, int(max_sentences))
        self._max_tail_chars = max(60, int(max_tail_chars))
        self._ttl_seconds = max(10.0, float(ttl_seconds))
        self.enabled: bool = bool(enabled)
        self._clock = clock
        self._recent: deque[str] = deque(maxlen=self._max_sentences)
        self._last_app_title: str = ""
        self._last_updated: float = 0.0

    def record(self, text: str, *, window_title: str = "") -> None:
        """Alias for ``record_utterance(text, active_window=window_title)``."""
        self.record_utterance(text, active_window=window_title)

    def snapshot(self) -> dict[str, object]:
        """Return a thread-safe UI snapshot of current window title & recent tail."""
        with self._lock:
            return {
                "window_title": self._last_app_title,
                "recent_sentences": list(self._recent),
            }

    def record_utterance(self, text: str, *, active_window: str = "") -> None:
        """Record a committed dictation utterance into the rolling tail."""
        clean = " ".join(str(text).strip().split())
        if not clean:
            return
        app_norm = " ".join(str(active_window or "").strip().split())[:MAX_WINDOW_TITLE_CHARS]
        now = self._clock()
        with self._lock:
            if app_norm and self._last_app_title and app_norm != self._last_app_title:
                self._recent.clear()
            if self._last_updated > 0.0 and (now - self._last_updated) > self._ttl_seconds:
                self._recent.clear()
            if app_norm:
                self._last_app_title = app_norm
            self._recent.append(clean[:140])
            self._last_updated = now

    def get_recent_tail(self, *, active_window: str = "") -> str:
        """Return recent 1..3 utterances joined cleanly, or empty if expired/switched."""
        app_norm = " ".join(str(active_window or "").strip().split())[:MAX_WINDOW_TITLE_CHARS]
        now = self._clock()
        with self._lock:
            if self._last_updated <= 0.0 or (now - self._last_updated) > self._ttl_seconds:
                self._recent.clear()
                return ""
            if app_norm and self._last_app_title and app_norm != self._last_app_title:
                self._recent.clear()
                self._last_app_title = app_norm
                return ""
            joined = " ".join(self._recent)
            if len(joined) > self._max_tail_chars:
                joined = joined[-self._max_tail_chars :].lstrip()
            return joined

    def build_prompt_hint(
        self,
        *,
        keywords: Sequence[str] = (),
        active_window: str = "",
        window_title: str = "",
        enabled: bool | None = None,
    ) -> str:
        """Build a compact 1-line domain context string for Tiny LLM system prompt."""
        is_enabled = self.enabled if enabled is None else bool(enabled)
        if not is_enabled:
            return ""
        resolved_win = window_title or active_window
        parts: list[str] = []
        clean_win = " ".join(str(resolved_win or "").strip().split())[:MAX_WINDOW_TITLE_CHARS]
        if clean_win:
            parts.append(f"Ứng dụng: {clean_win}")

        clean_kw = [
            " ".join(str(k).strip().split())
            for k in keywords
            if str(k).strip()
        ][:30]
        if clean_kw:
            parts.append("Từ khóa chuyên ngành: " + ", ".join(clean_kw))

        tail = self.get_recent_tail(active_window=clean_win)
        if tail:
            parts.append(f"Mạch câu trước: {tail}")

        return " | ".join(parts)

    def clear(self) -> None:
        with self._lock:
            self._recent.clear()
            self._last_app_title = ""
            self._last_updated = 0.0
