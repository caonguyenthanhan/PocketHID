"""Vietnamese and English voice command parser for one-hand dictation.

Classifies recognized utterances into either a discrete keyboard action
(``CommandAction``) or cleaned Unicode text for direct typing (``DictationText``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Union
import unicodedata


class VoiceCommand(str, Enum):
    """Supported one-hand productivity voice commands."""

    ENTER = "enter"
    BACKSPACE = "backspace"
    DELETE_WORD = "delete_word"
    SELECT_ALL = "select_all"
    COPY = "copy"
    PASTE = "paste"
    UNDO = "undo"
    TAB = "tab"
    ESCAPE = "escape"


@dataclass(frozen=True)
class CommandAction:
    """Parsed utterance representing an executable keyboard command."""

    command: VoiceCommand
    raw_text: str = ""


@dataclass(frozen=True)
class DictationText:
    """Parsed utterance representing Unicode text to inject into the active window."""

    text: str
    raw_text: str = ""


ParsedUtterance = Union[CommandAction, DictationText]

# Normalized command phrases (NFC, lowercase, stripped of trailing punctuation).
# Exact full-utterance match prevents false triggers inside normal Vietnamese sentences.
COMMAND_PHRASES: dict[str, VoiceCommand] = {
    # ENTER
    "xuống dòng": VoiceCommand.ENTER,
    "xuống hàng": VoiceCommand.ENTER,
    "xuống dòng mới": VoiceCommand.ENTER,
    "đoạn mới": VoiceCommand.ENTER,
    "gửi đi": VoiceCommand.ENTER,
    "nhấn enter": VoiceCommand.ENTER,
    "enter": VoiceCommand.ENTER,
    "new line": VoiceCommand.ENTER,
    "newline": VoiceCommand.ENTER,
    "send": VoiceCommand.ENTER,
    # BACKSPACE (includes both standard "xóa" and alternate tone mark "xoá")
    "xóa ký tự": VoiceCommand.BACKSPACE,
    "xoá ký tự": VoiceCommand.BACKSPACE,
    "xóa chữ": VoiceCommand.BACKSPACE,
    "xoá chữ": VoiceCommand.BACKSPACE,
    "backspace": VoiceCommand.BACKSPACE,
    # DELETE_WORD (Ctrl+Backspace)
    "xóa từ": VoiceCommand.DELETE_WORD,
    "xoá từ": VoiceCommand.DELETE_WORD,
    "delete word": VoiceCommand.DELETE_WORD,
    # SELECT_ALL (Ctrl+A)
    "chọn tất cả": VoiceCommand.SELECT_ALL,
    "select all": VoiceCommand.SELECT_ALL,
    # COPY (Ctrl+C)
    "sao chép": VoiceCommand.COPY,
    "copy": VoiceCommand.COPY,
    # PASTE (Ctrl+V)
    "dán": VoiceCommand.PASTE,
    "dán ra": VoiceCommand.PASTE,
    "paste": VoiceCommand.PASTE,
    # UNDO (Ctrl+Z)
    "hoàn tác": VoiceCommand.UNDO,
    "quay lại thao tác": VoiceCommand.UNDO,
    "undo": VoiceCommand.UNDO,
    # TAB
    "tab": VoiceCommand.TAB,
    "thụt lề": VoiceCommand.TAB,
    # ESCAPE (includes both "hủy" and "huỷ")
    "thoát": VoiceCommand.ESCAPE,
    "hủy": VoiceCommand.ESCAPE,
    "huỷ": VoiceCommand.ESCAPE,
    "escape": VoiceCommand.ESCAPE,
}

_EDGE_PUNCT_RE = re.compile(r"^[\s.,!?;:…\"'“”‘’()\[\]{}\-–—]+|[\s.,!?;:…\"'“”‘’()\[\]{}\-–—]+$")
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?])")
_SPACE_AFTER_OPEN_RE = re.compile(r"([(\[{])\s+")
_SPACE_BEFORE_CLOSE_RE = re.compile(r"\s+([)\]}])")

# Private-use sentinels for unambiguous spacing cleanup inside apply_inline_punctuation
_SENTINEL_OPEN_DQUOTE = "\uE001"
_SENTINEL_CLOSE_DQUOTE = "\uE002"
_SENTINEL_ELLIPSIS = "\uE003"
_SENTINEL_BULLET = "\uE004"

# Tier 1: Multi-word unambiguous inline punctuation & formatting phrases
_INLINE_NEW_PARAGRAPH_RE = re.compile(
    r"(?<!\w)(?:xuống\s+hai\s+dòng|đoạn\s+mới|new\s+paragraph)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
# Note: "xuống hàng" is intentionally excluded from inline punctuation because
# it collides with normal Vietnamese prose (e.g. "xuống hàng ở cửa số ba").
# It remains active as a standalone command in COMMAND_PHRASES and Agent mode.
_INLINE_NEW_LINE_RE = re.compile(
    r"(?<!\w)(?:xuống\s+dòng\s+mới|xuống\s+dòng|new\s+line)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_BULLET_RE = re.compile(
    r"(?<!\w)gạch\s+đầu\s+dòng(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_QUESTION_RE = re.compile(
    r"(?<!\w)(?:dấu\s+chấm\s+hỏi|chấm\s+hỏi|hỏi\s+chấm)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_EXCLAMATION_RE = re.compile(
    r"(?<!\w)(?:dấu\s+chấm\s+than|chấm\s+than)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_SEMICOLON_RE = re.compile(
    r"(?<!\w)(?:dấu\s+chấm\s+phẩy|chấm\s+phẩy)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_ELLIPSIS_RE = re.compile(
    r"(?<!\w)(?:dấu\s+ba\s+chấm|ba\s+chấm)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_TIME_COLON_RE = re.compile(
    r"(\d+)[ \t]+(?:dấu\s+)?hai\s+chấm[ \t]+(\d+)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_COLON_RE = re.compile(
    r"(?<!\w)(?:dấu\s+hai\s+chấm|hai\s+chấm)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_EXPLICIT_COMMA_RE = re.compile(
    r"(?<!\w)dấu\s+phẩy(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_EXPLICIT_PERIOD_RE = re.compile(
    r"(?<!\w)dấu\s+chấm(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_OPEN_DQUOTE_RE = re.compile(
    r"(?<!\w)mở\s+ngoặc\s+kép(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_CLOSE_DQUOTE_RE = re.compile(
    r"(?<!\w)đóng\s+ngoặc\s+kép(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_OPEN_PAREN_RE = re.compile(
    r"(?<!\w)mở\s+ngoặc(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_CLOSE_PAREN_RE = re.compile(
    r"(?<!\w)đóng\s+ngoặc(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

# Tier 2: Short spoken punctuation with Vietnamese Compound-Word Guards
_INLINE_SHORT_COMMA_RE = re.compile(
    r"(?<!\w)phẩy(?!\w)",
    re.IGNORECASE | re.UNICODE,
)
_INLINE_SHORT_PERIOD_RE = re.compile(
    r"(?<!\w)chấm(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

_PHAY_PREV_BLOCKLIST: frozenset[str] = frozenset({"nhấp", "phất", "dấu"})
_PHAY_NEXT_BLOCKLIST: frozenset[str] = frozenset(
    {"tay", "nhẹ", "bụi", "bút", "qua", "mạnh"}
)
_CHAM_PREV_BLOCKLIST: frozenset[str] = frozenset(
    {"nước", "mắm", "muối", "tương", "ba", "hai", "dấu", "hỏi"}
)
_CHAM_NEXT_BLOCKLIST: frozenset[str] = frozenset(
    {
        "công",
        "điểm",
        "bài",
        "dứt",
        "hết",
        "mút",
        "bi",
        "phá",
        "tròn",
        "nhỏ",
        "nhạt",
        "hỏi",
        "than",
        "phẩy",
        "bỏ",
        "tắt",
        "chọn",
    }
)

_PREV_WORD_RE = re.compile(r"(\w+)[ \t]+$", re.UNICODE)
_NEXT_WORD_RE = re.compile(r"^[ \t]+(\w+)", re.UNICODE)
_AUTOCAP_RE = re.compile(
    r"((?:(?<!\.\.)[.!?][ \t]+|\n(?:- )?))([^\W\d_])",
    re.UNICODE,
)


_NEGATION_BEFORE_INLINE_RE = re.compile(
    r"(?<!\w)(?:đừng|không|chớ|tránh|đừng\s+có|đừng\s+bấm|không\s+được|không\s+nói|không\s+phải|don['’]?t|do\s+not|never)[ \t]+$",
    re.IGNORECASE | re.UNICODE,
)
_QUOTED_UTTERANCE_RE = re.compile(
    r"^\s*(?:[\"“'])(.+)(?:[\"”'])\s*[.!?…]*\s*$",
    re.DOTALL,
)


def _prev_word_lower(text: str, pos: int) -> str:
    match = _PREV_WORD_RE.search(text[:pos])
    return match.group(1).lower() if match else ""


def _next_word_lower(text: str, pos: int) -> str:
    match = _NEXT_WORD_RE.match(text[pos:])
    return match.group(1).lower() if match else ""


def _is_inside_quotes(text: str, pos: int) -> bool:
    """Return True if ``pos`` sits inside an unclosed pair of straight/curly quotes."""
    before = text[:pos]
    if before.count('"') % 2 == 1:
        return True
    if before.count("“") > before.count("”"):
        return True
    return False


def _sub_inline_guarded(
    pattern: re.Pattern[str], replacement: str, text: str
) -> str:
    """Replace inline command phrases unless preceded by negation or inside quotes."""

    def _repl(match: re.Match[str]) -> str:
        start = match.start()
        if _is_inside_quotes(text, start):
            return match.group(0)
        prefix_window = text[max(0, start - 32) : start]
        if _NEGATION_BEFORE_INLINE_RE.search(prefix_window):
            return match.group(0)
        return replacement

    return pattern.sub(_repl, text)


def apply_inline_punctuation(text: str) -> str:
    """Convert spoken Vietnamese/English punctuation & line-break phrases inline.

    Applies unambiguous multi-word phrases first, then guards short spoken tokens
    (``"phẩy"``, ``"chấm"``) against Vietnamese compound words (e.g. ``chấm công``,
    ``chấm điểm``, ``nước chấm``, ``phẩy tay``, ``xuống hàng hóa``) so normal
    sentences are never corrupted. Auto-capitalizes the first letter after
    ``. ``, ``! ``, ``? ``, ``\\n``, and ``\\n- ``.

    Args:
        text: Raw recognized utterance text.

    Returns:
        Formatted NFC-normalized string with inline punctuation applied.
    """
    if not isinstance(text, str):
        raise TypeError(f"text must be str, got {type(text).__name__}.")
    nfc = unicodedata.normalize("NFC", text)
    if not nfc.strip():
        return ""

    s = nfc.replace("\r\n", "\n").replace("\r", "\n")

    # Tier 1: Unambiguous multi-word phrases (longest/most specific first),
    # guarded against negation ("đừng xuống hàng") and quoted text.
    s = _sub_inline_guarded(_INLINE_NEW_PARAGRAPH_RE, "\n\n", s)
    s = _sub_inline_guarded(_INLINE_NEW_LINE_RE, "\n", s)
    s = _sub_inline_guarded(_INLINE_BULLET_RE, _SENTINEL_BULLET, s)
    s = _sub_inline_guarded(_INLINE_QUESTION_RE, "?", s)
    s = _sub_inline_guarded(_INLINE_EXCLAMATION_RE, "!", s)
    s = _sub_inline_guarded(_INLINE_SEMICOLON_RE, ";", s)
    s = _sub_inline_guarded(_INLINE_ELLIPSIS_RE, _SENTINEL_ELLIPSIS, s)
    s = _INLINE_TIME_COLON_RE.sub(r"\1:\2", s)
    s = _sub_inline_guarded(_INLINE_COLON_RE, ":", s)
    s = _sub_inline_guarded(_INLINE_EXPLICIT_COMMA_RE, ",", s)
    s = _sub_inline_guarded(_INLINE_EXPLICIT_PERIOD_RE, ".", s)
    s = _sub_inline_guarded(_INLINE_OPEN_DQUOTE_RE, _SENTINEL_OPEN_DQUOTE, s)
    s = _sub_inline_guarded(_INLINE_CLOSE_DQUOTE_RE, _SENTINEL_CLOSE_DQUOTE, s)
    s = _sub_inline_guarded(_INLINE_OPEN_PAREN_RE, "(", s)
    s = _sub_inline_guarded(_INLINE_CLOSE_PAREN_RE, ")", s)

    # Tier 2: Short spoken punctuation with Vietnamese compound-word guards
    def _replace_short_comma(match: re.Match[str]) -> str:
        prev_w = _prev_word_lower(s, match.start())
        next_w = _next_word_lower(s, match.end())
        if prev_w in _PHAY_PREV_BLOCKLIST or next_w in _PHAY_NEXT_BLOCKLIST:
            return match.group(0)
        return ","

    s = _INLINE_SHORT_COMMA_RE.sub(_replace_short_comma, s)

    def _replace_short_period(match: re.Match[str]) -> str:
        prev_w = _prev_word_lower(s, match.start())
        next_w = _next_word_lower(s, match.end())
        if prev_w in _CHAM_PREV_BLOCKLIST or next_w in _CHAM_NEXT_BLOCKLIST:
            return match.group(0)
        return "."

    s = _INLINE_SHORT_PERIOD_RE.sub(_replace_short_period, s)

    # Tier 3: Clean horizontal whitespace around newlines, bullets, quotes & punctuation
    s = re.sub(r"[ \t]*" + _SENTINEL_BULLET + r"[ \t]*", "\n- ", s)
    s = re.sub(r"[ \t]*\n[ \t]*", "\n", s)
    # Restore bullet line space if bullet was followed by text on same line
    s = re.sub(r"\n-[ \t]+", "\n- ", s)
    s = re.sub(r"[ \t]+([,.;:!?\)\]\}" + _SENTINEL_CLOSE_DQUOTE + _SENTINEL_ELLIPSIS + r"])", r"\1", s)
    s = re.sub(r"([\(\[\{" + _SENTINEL_OPEN_DQUOTE + r"])[ \t]+", r"\1", s)
    s = _MULTI_SPACE_RE.sub(" ", s)

    # Restore sentinels to final Unicode punctuation
    s = s.replace(_SENTINEL_OPEN_DQUOTE, '"')
    s = s.replace(_SENTINEL_CLOSE_DQUOTE, '"')
    s = s.replace(_SENTINEL_ELLIPSIS, "...")

    # Auto-capitalize first letter after '. ', '! ', '? ', '\n', '\n- '
    s = _AUTOCAP_RE.sub(lambda m: m.group(1) + m.group(2).upper(), s)

    return s.strip(" \t")


def normalize_for_command(text: str) -> str:
    """Normalize a transcript for case- and punctuation-insensitive command matching.

    Args:
        text: Raw recognized utterance.

    Returns:
        Lowercase NFC-normalized text with edge punctuation stripped and whitespace collapsed.
    """
    nfc = unicodedata.normalize("NFC", text)
    stripped = _EDGE_PUNCT_RE.sub("", nfc.strip().lower())
    return _MULTI_SPACE_RE.sub(" ", stripped)


def clean_dictation_text(text: str, append_trailing_space: bool = False) -> str:
    """Clean whitespace and punctuation spacing in dictated Unicode text.

    Args:
        text: Raw transcript string.
        append_trailing_space: If True, append a single space for continuous dictation.

    Returns:
        Cleaned NFC-normalized string (empty string if input was blank).
    """
    nfc = unicodedata.normalize("NFC", text)
    # Preserve explicit newlines while collapsing horizontal whitespace on each line
    normalized_newlines = nfc.replace("\r\n", "\n").replace("\r", "\n")
    had_trailing_newline = normalized_newlines.endswith("\n") and bool(
        normalized_newlines.strip()
    )
    lines = normalized_newlines.split("\n")
    cleaned_lines: list[str] = []
    for line in lines:
        collapsed = _MULTI_SPACE_RE.sub(" ", line).strip()
        collapsed = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", collapsed)
        collapsed = _SPACE_AFTER_OPEN_RE.sub(r"\1", collapsed)
        collapsed = _SPACE_BEFORE_CLOSE_RE.sub(r"\1", collapsed)
        cleaned_lines.append(collapsed)

    result = "\n".join(cleaned_lines).strip()
    if not result:
        return ""
    if had_trailing_newline:
        result += "\n"
    elif append_trailing_space and not result.endswith((" ", "\n", "\t")):
        result += " "
    return result


def parse_command_name(name: str) -> VoiceCommand:
    """Parse a canonical command identifier (e.g. ``"enter"``, ``"delete_word"``).

    Args:
        name: Command identifier string.

    Returns:
        Corresponding ``VoiceCommand`` enum member.

    Raises:
        ValueError: If ``name`` does not match any supported ``VoiceCommand``.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Command name must be a non-empty string.")
    normalized = name.strip().lower().replace("-", "_").replace(" ", "_")
    try:
        return VoiceCommand(normalized)
    except ValueError as exc:
        valid = ", ".join(cmd.value for cmd in VoiceCommand)
        raise ValueError(
            f"Unknown voice command {name!r}. Valid commands: {valid}."
        ) from exc


class VoiceCommandParser:
    """Parser converting speech transcripts into keyboard commands or dictation text."""

    def __init__(
        self,
        *,
        enable_commands: bool = True,
        append_trailing_space: bool = False,
        enable_inline_punctuation: bool = True,
    ) -> None:
        """Initialize the voice command parser.

        Args:
            enable_commands: When True, recognized command phrases return ``CommandAction``.
            append_trailing_space: When True, append a trailing space to ``DictationText``.
            enable_inline_punctuation: When True (and ``enable_commands`` is True),
                convert spoken inline punctuation & line-break phrases cleanly.
        """
        self.enable_commands = enable_commands
        self.append_trailing_space = append_trailing_space
        self.enable_inline_punctuation = enable_inline_punctuation

    def parse(self, raw_text: str) -> ParsedUtterance | None:
        """Parse an utterance into a ``CommandAction``, ``DictationText``, or ``None``.

        Args:
            raw_text: Raw transcript text from STT or remote Android client.

        Returns:
            ``CommandAction`` when matched as a command, ``DictationText`` for regular
            speech, or ``None`` if the input contains no actionable text.
        """
        if not isinstance(raw_text, str):
            raise TypeError(f"raw_text must be str, got {type(raw_text).__name__}.")
        if not raw_text.strip():
            return None

        if self.enable_commands and not _QUOTED_UTTERANCE_RE.match(raw_text):
            normalized = normalize_for_command(raw_text)
            matched_cmd = COMMAND_PHRASES.get(normalized)
            if matched_cmd is not None:
                return CommandAction(command=matched_cmd, raw_text=raw_text)

        processed_text = raw_text
        if self.enable_commands and self.enable_inline_punctuation:
            processed_text = apply_inline_punctuation(processed_text)

        cleaned = clean_dictation_text(
            processed_text, append_trailing_space=self.append_trailing_space
        )
        if not cleaned:
            return None
        return DictationText(text=cleaned, raw_text=raw_text)
