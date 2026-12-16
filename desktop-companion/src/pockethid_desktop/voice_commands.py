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
    ) -> None:
        """Initialize the voice command parser.

        Args:
            enable_commands: When True, recognized command phrases return ``CommandAction``.
            append_trailing_space: When True, append a trailing space to ``DictationText``.
        """
        self.enable_commands = enable_commands
        self.append_trailing_space = append_trailing_space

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

        if self.enable_commands:
            normalized = normalize_for_command(raw_text)
            matched_cmd = COMMAND_PHRASES.get(normalized)
            if matched_cmd is not None:
                return CommandAction(command=matched_cmd, raw_text=raw_text)

        cleaned = clean_dictation_text(
            raw_text, append_trailing_space=self.append_trailing_space
        )
        if not cleaned:
            return None
        return DictationText(text=cleaned, raw_text=raw_text)
