"""2-Tier Hybrid AI Control & Desktop Agent Engine for PocketHID v2.1.0.

Turns spoken Vietnamese/English desktop control instructions into validated,
safe Windows keyboard chord plans:

- **Tier 1A (User Macros, 0 ms, 0 MB RAM):** Matches custom user-defined spoken
  phrases from ``desktop_config.json`` (``agent_macros``).
- **Tier 1B (Instant Hotkey, Phonetic & Intent Engine, < 5 ms, 0 MB RAM):**
  Handles ~90% of daily one-hand desktop actions directly:
  - Spoken chords with Vietnamese/English STT homophone correction
    (``"mở windows v"``, ``"windows về"``, ``"uyn vê"`` -> ``Win+V``;
    ``"control c"``, ``"căn trôn xê"`` -> ``Ctrl+C``; ``"control v"`` -> ``Ctrl+V``).
  - 45+ natural Vietnamese/English intents (Clipboard, Tabs, Window Switch,
    Screenshot, Desktop, Zoom, Volume/Media, Editing).
  - Multi-step chains separated by ``"rồi"`` / ``"sau đó"`` / ``"then"``
    (e.g. ``"chọn tất cả rồi sao chép rồi chuyển cửa sổ rồi dán"``).
- **Tier 2 (Local Tiny AI Agent Fallback):** Uses the already-bundled offline
  ``TinyAiEditor`` (``Qwen2.5-0.5B/1.5B-Instruct-ct2-int8``) when enabled and
  locally cached, strictly validating every AI-generated key against the Win32
  VK allowlist and 3-tier safety classifier.
- **3-Tier Safety Guardrails:**
  - ``green``: Executes immediately (``Win+V``, ``Ctrl+C/V/X/Z/A/S/W/T``, ``Alt+Tab``...).
  - ``yellow``: Requires explicit 1-click user confirmation on the pill before firing
    (``Alt+F4``, ``Shift+Delete``, ``Win+L``, ``Win+R``, ``Win+X``).
  - ``red``: Hard-blocked (``shutdown``, ``restart``, ``format``, ``powershell``, ``cmd``...).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Mapping, Sequence
import unicodedata

from pockethid_desktop.win32_injector import (
    MODIFIER_KEYS,
    SUPPORTED_HOTKEY_VK,
    format_hotkey_label,
    normalize_key_name,
)

MAX_CHAIN_STEPS: int = 5
MAX_REPEAT_COUNT: int = 10
DEFAULT_CHAIN_SLEEP_MS: int = 90
WINDOW_SWITCH_SLEEP_MS: int = 240


class AgentSafetyLevel(str, Enum):
    """Three-tier safety classification for Agent desktop actions."""

    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


@dataclass(frozen=True)
class AgentStep:
    """Single atomic executable step in an Agent plan.

    Either ``keys`` (a Win32 hotkey chord such as ``("shift", "enter")``) or
    ``text`` (a short special symbol such as ``"@"`` or ``"#"``) is populated,
    with optional ``repeat`` count (``1..10``).
    """

    keys: tuple[str, ...]
    label: str
    sleep_after_ms: int = 0
    text: str = ""
    repeat: int = 1


@dataclass(frozen=True)
class AgentPlan:
    """Validated execution plan produced by ``AgentCommandEngine.plan()``."""

    raw_text: str
    steps: tuple[AgentStep, ...]
    safety: AgentSafetyLevel
    tier: str  # "tier1_macro" | "tier1_instant" | "tier2_tiny_ai" | "blocked" | "unmatched"
    summary: str
    blocked_reason: str = ""

    @property
    def is_executable(self) -> bool:
        return bool(self.steps) and self.safety != AgentSafetyLevel.RED


_EDGE_PUNCT_RE = re.compile(
    r"^[\s.,!?;:…\"'“”‘’()\[\]{}\-–—]+|[\s.,!?;:…\"'“”‘’()\[\]{}\-–—]+$"
)
_MULTI_SPACE_RE = re.compile(r"\s+")

# Multi-step Vietnamese & English chain separators
_CHAIN_SPLIT_RE = re.compile(
    r"\s+(?:xong\s+rồi|sau\s+đó|tiếp\s+theo|rồi\s+sau\s+đó|rồi|and\s+then|then)\s+",
    re.IGNORECASE | re.UNICODE,
)

# Leading polite/action filler words stripped before shortcut/intent matching
_LEADING_FILLERS_RE = re.compile(
    r"^(?:hãy|làm\s+ơn|giúp\s+tôi|giúp\s+mình|vui\s+lòng|tôi\s+muốn|mình\s+muốn|"
    r"cho\s+tôi|cho\s+mình|bấm\s+tổ\s+hợp\s+phím|nhấn\s+tổ\s+hợp\s+phím|"
    r"bấm\s+phím|nhấn\s+phím|gõ\s+phím|bấm|nhấn|mở\s+phím|mở|please|press|hit|run|open)\s+",
    re.IGNORECASE | re.UNICODE,
)

_TONELESS_LEADING_FILLERS_RE = re.compile(
    r"^(?:hay|lam\s+on|giup\s+toi|giup\s+minh|vui\s+long|toi\s+muon|minh\s+muon|"
    r"cho\s+toi|cho\s+minh|bam\s+to\s+hop\s+phim|nhan\s+to\s+hop\s+phim|"
    r"bam\s+phim|nhan\s+phim|go\s+phim|bam|nhan|mo\s+phim|mo|please|press|hit|run|open)\s+",
    re.IGNORECASE,
)

# Tier-Red hard-blocked destructive/system keywords
_RED_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?<!\w)(?:tắt\s+máy|tắt\s+nguồn|shutdown|power\s*off)(?!\w)", re.IGNORECASE),
        "Chặn thao tác tắt máy để bảo vệ dữ liệu.",
    ),
    (
        re.compile(r"(?<!\w)(?:khởi\s+động\s+lại|restart|reboot)(?!\w)", re.IGNORECASE),
        "Chặn thao tác khởi động lại máy tính.",
    ),
    (
        re.compile(r"(?<!\w)(?:format\s+ổ|định\s+dạng\s+ổ|xóa\s+ổ\s+đĩa|rm\s+-rf|del\s+/s|rd\s+/s)(?!\w)", re.IGNORECASE),
        "Chặn lệnh xóa/định dạng hệ thống nguy hiểm.",
    ),
    (
        re.compile(r"(?<!\w)(?:regedit|registry\s+editor|chạy\s+powershell|mở\s+powershell|mở\s+cmd|powershell|cmd\.exe|wt\.exe|taskkill|winget)(?!\w)", re.IGNORECASE),
        "Chặn tự mở/chạy công cụ quản trị hoặc shell hệ thống.",
    ),
    (
        re.compile(r"(?<!\w)(?:ngủ\s+máy|đăng\s+xuất|log\s*off|sign\s*out|empty\s+recycle\s+bin)(?!\w)", re.IGNORECASE),
        "Chặn thao tác đăng xuất/ngủ máy/dọn thùng rác tự động.",
    ),
)

_TONELESS_RED_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?<!\w)(?:tat\s+may|tat\s+nguon|shutdown|power\s*off)(?!\w)"),
        "Chặn thao tác tắt máy để bảo vệ dữ liệu.",
    ),
    (
        re.compile(r"(?<!\w)(?:khoi\s+dong\s+lai|restart|reboot)(?!\w)"),
        "Chặn thao tác khởi động lại máy tính.",
    ),
    (
        re.compile(r"(?<!\w)(?:format\s+o|dinh\s+dang\s+o|xoa\s+o\s+dia|rm\s+-rf|del\s+/s|rd\s+/s)(?!\w)"),
        "Chặn lệnh xóa/định dạng hệ thống nguy hiểm.",
    ),
    (
        re.compile(r"(?<!\w)(?:regedit|registry\s+editor|chay\s+powershell|mo\s+powershell|mo\s+cmd|powershell|cmd\.exe|wt\.exe|taskkill|winget)(?!\w)"),
        "Chặn tự mở/chạy công cụ quản trị hoặc shell hệ thống.",
    ),
    (
        re.compile(r"(?<!\w)(?:ngu\s+may|dang\s+xuat|log\s*off|sign\s*out|empty\s+recycle\s+bin)(?!\w)"),
        "Chặn thao tác đăng xuất/ngủ máy/dọn thùng rác tự động.",
    ),
)

_NEGATION_PREFIX_RE = re.compile(
    r"^\s*(?:đừng|không|chớ|đừng\s+có|không\s+được|bỏ\s+qua|don['’]?t|do\s+not|never)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

# Exact normalized modifier chord sets requiring Yellow confirmation
_YELLOW_CHORDS: frozenset[frozenset[str]] = frozenset(
    {
        frozenset({"alt", "f4"}),
        frozenset({"shift", "delete"}),
        frozenset({"win", "l"}),
        frozenset({"win", "r"}),
        frozenset({"win", "x"}),
        frozenset({"ctrl", "alt", "delete"}),
    }
)

# Multi-word phonetic normalizations applied before tokenizing spoken hotkeys
_PHONETIC_PHRASE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<!\w)(?:phím\s+)?(?:cửa\s+sổ\s+)?(?:windows|window|win\s+đô|uyn\s+đô|uyn|win)(?!\w)", re.IGNORECASE), " win "),
    (re.compile(r"(?<!\w)(?:phím\s+)?(?:control|côn\s+trôn|căn\s+trôn|cần\s+trôn|con\s+trol|kân\s+trôn|ctrl)(?!\w)", re.IGNORECASE), " ctrl "),
    (re.compile(r"(?<!\w)(?:phím\s+)?(?:shift|ship|síp|xíp|sip|xip|sếp)(?!\w)", re.IGNORECASE), " shift "),
    (re.compile(r"(?<!\w)(?:phím\s+)?(?:alt|ôn)(?!\w)", re.IGNORECASE), " alt "),
    (re.compile(r"(?<!\w)(?:vê\s+kép|vê\s+đúp|đúp\s+bờ\s+liu)(?!\w)", re.IGNORECASE), " w "),
    (re.compile(r"(?<!\w)(?:e\s+rờ|a\s+rờ)(?!\w)", re.IGNORECASE), " r "),
    (re.compile(r"(?<!\w)(?:en\s+lờ)(?!\w)", re.IGNORECASE), " l "),
    (re.compile(r"(?<!\w)(?:i\s+dài)(?!\w)", re.IGNORECASE), " y "),
    (re.compile(r"(?<!\w)(?:en\s+tơ)(?!\w)", re.IGNORECASE), " enter "),
    (re.compile(r"(?<!\w)(?:page\s+up|lên\s+trang)(?!\w)", re.IGNORECASE), " pageup "),
    (re.compile(r"(?<!\w)(?:page\s+down|xuống\s+trang)(?!\w)", re.IGNORECASE), " pagedown "),
    (re.compile(r"(?<!\w)(?:print\s+screen|chụp\s+màn)(?!\w)", re.IGNORECASE), " printscreen "),
    (re.compile(r"(?<!\w)(?:dấu\s+cộng|cộng)(?!\w)", re.IGNORECASE), " plus "),
    (re.compile(r"(?<!\w)(?:dấu\s+trừ|trừ)(?!\w)", re.IGNORECASE), " minus "),
    (re.compile(r"(?<!\w)(?:dấu\s+chấm|chấm)(?!\w)", re.IGNORECASE), " period "),
    (re.compile(r"(?<!\w)(?:ép|f)\s*(1[0-2]|[1-9])(?!\w)", re.IGNORECASE), r" f\1 "),
)

# Single-token Vietnamese STT phonetic aliases ONLY used when parsing an explicit hotkey chord
_PHONETIC_KEY_TOKENS: dict[str, str] = {
    "ctrl": "ctrl",
    "win": "win",
    "alt": "alt",
    "an": "alt",
    "shift": "shift",
    # Letters & Vietnamese STT homophones
    "a": "a", "ây": "a", "à": "a", "á": "a",
    "b": "b", "bê": "b", "bi": "b",
    "c": "c", "xê": "c", "xi": "c", "xe": "c", "sê": "c", "xờ": "c",
    "d": "d", "đê": "d", "đi": "d", "dờ": "d", "đờ": "d",
    "e": "e",
    "f": "f", "ép": "f", "fờ": "f",
    "g": "g", "giê": "g", "gờ": "g",
    "h": "h", "hát": "h", "hờ": "h",
    "i": "i",
    "j": "j", "di": "j",
    "k": "k", "ca": "k", "kây": "k",
    "l": "l", "eo": "l", "lờ": "l",
    "m": "m", "em": "m", "mờ": "m",
    "n": "n", "en": "n", "nờ": "n",
    "o": "o", "ô": "o",
    "p": "p", "pê": "p", "pi": "p", "pờ": "p",
    "q": "q", "quy": "q", "kiu": "q",
    "r": "r", "rờ": "r",
    "s": "s", "ét": "s", "es": "s", "sờ": "s",
    "t": "t", "tê": "t", "ti": "t", "tờ": "t",
    "u": "u",
    "v": "v", "vê": "v", "về": "v", "vi": "v", "vờ": "v",
    "w": "w", "đúp": "w",
    "x": "x", "ích": "x", "ít": "x", "ếch": "x",
    "y": "y", "oai": "y",
    "z": "z", "dét": "z", "giét": "z", "zét": "z", "giết": "z",
    # Digits
    "0": "0", "không": "0",
    "1": "1", "một": "1",
    "2": "2", "hai": "2",
    "3": "3", "ba": "3",
    "4": "4", "bốn": "4",
    "5": "5", "năm": "5",
    "6": "6", "sáu": "6",
    "7": "7", "bảy": "7",
    "8": "8", "tám": "8",
    "9": "9", "chín": "9",
    # Special keys
    "tab": "tab", "táp": "tab", "tạp": "tab",
    "enter": "enter",
    "esc": "escape", "escape": "escape",
    "space": "space", "cách": "space",
    "backspace": "backspace",
    "delete": "delete", "del": "delete", "đeo": "delete",
    "home": "home",
    "end": "end",
    "insert": "insert",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "left": "left", "trái": "left",
    "right": "right", "phải": "right",
    "up": "up", "lên": "up",
    "down": "down", "xuống": "down",
    "printscreen": "printscreen",
    "plus": "plus", "+": "plus",
    "minus": "minus", "-": "minus",
    "period": "period", ".": "period",
    "comma": "comma", ",": "comma",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
}

# Natural Vietnamese & English intent table -> list of (keys, label)
_INTENT_TABLE: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {
    # Clipboard & Editing
    "lịch sử clipboard": ((("win", "v"), "Lịch sử Clipboard"),),
    "clipboard": ((("win", "v"), "Lịch sử Clipboard"),),
    "bộ nhớ tạm": ((("win", "v"), "Lịch sử Clipboard"),),
    "lịch sử sao chép": ((("win", "v"), "Lịch sử Clipboard"),),
    "sao chép": ((("ctrl", "c"), "Sao chép"),),
    "chép": ((("ctrl", "c"), "Sao chép"),),
    "copy": ((("ctrl", "c"), "Sao chép"),),
    "cóp pi": ((("ctrl", "c"), "Sao chép"),),
    "cóp y": ((("ctrl", "c"), "Sao chép"),),
    "cóp": ((("ctrl", "c"), "Sao chép"),),
    "dán": ((("ctrl", "v"), "Dán"),),
    "dán ra": ((("ctrl", "v"), "Dán"),),
    "dán vào": ((("ctrl", "v"), "Dán"),),
    "paste": ((("ctrl", "v"), "Dán"),),
    "pết": ((("ctrl", "v"), "Dán"),),
    "dán không định dạng": ((("ctrl", "shift", "v"), "Dán văn bản thuần"),),
    "cắt": ((("ctrl", "x"), "Cắt"),),
    "cắt bỏ": ((("ctrl", "x"), "Cắt"),),
    "cut": ((("ctrl", "x"), "Cắt"),),
    "hoàn tác": ((("ctrl", "z"), "Hoàn tác"),),
    "thu hồi": ((("ctrl", "z"), "Hoàn tác"),),
    "quay lại": ((("ctrl", "z"), "Hoàn tác"),),
    "quay lại thao tác": ((("ctrl", "z"), "Hoàn tác"),),
    "lùi lại": ((("ctrl", "z"), "Hoàn tác"),),
    "bỏ bước vừa rồi": ((("ctrl", "z"), "Hoàn tác"),),
    "undo": ((("ctrl", "z"), "Hoàn tác"),),
    "hân đu": ((("ctrl", "z"), "Hoàn tác"),),
    "ân đu": ((("ctrl", "z"), "Hoàn tác"),),
    "ăn đu": ((("ctrl", "z"), "Hoàn tác"),),
    "un đu": ((("ctrl", "z"), "Hoàn tác"),),
    "làm lại": ((("ctrl", "y"), "Làm lại"),),
    "tiến tới": ((("ctrl", "y"), "Làm lại"),),
    "khôi phục thao tác": ((("ctrl", "y"), "Làm lại"),),
    "redo": ((("ctrl", "y"), "Làm lại"),),
    "rì đu": ((("ctrl", "y"), "Làm lại"),),
    "chọn tất cả": ((("ctrl", "a"), "Chọn tất cả"),),
    "chọn hết": ((("ctrl", "a"), "Chọn tất cả"),),
    "chọn hát": ((("ctrl", "a"), "Chọn tất cả"),),
    "bôi đen tất cả": ((("ctrl", "a"), "Chọn tất cả"),),
    "bôi đen hết": ((("ctrl", "a"), "Chọn tất cả"),),
    "tô đen hết": ((("ctrl", "a"), "Chọn tất cả"),),
    "tô đen tất cả": ((("ctrl", "a"), "Chọn tất cả"),),
    "select all": ((("ctrl", "a"), "Chọn tất cả"),),
    "lưu": ((("ctrl", "s"), "Lưu"),),
    "lưu lại": ((("ctrl", "s"), "Lưu"),),
    "lưu file": ((("ctrl", "s"), "Lưu"),),
    "lưu tệp": ((("ctrl", "s"), "Lưu"),),
    "save": ((("ctrl", "s"), "Lưu"),),
    "tìm kiếm": ((("ctrl", "f"), "Tìm kiếm"),),
    "tìm trong trang": ((("ctrl", "f"), "Tìm kiếm"),),
    "find": ((("ctrl", "f"), "Tìm kiếm"),),
    "tìm và thay thế": ((("ctrl", "h"), "Tìm & Thay thế"),),
    "thay thế": ((("ctrl", "h"), "Tìm & Thay thế"),),
    "replace": ((("ctrl", "h"), "Tìm & Thay thế"),),
    "in đậm": ((("ctrl", "b"), "In đậm"),),
    "chữ đậm": ((("ctrl", "b"), "In đậm"),),
    "đậm": ((("ctrl", "b"), "In đậm"),),
    "bold": ((("ctrl", "b"), "In đậm"),),
    "in nghiêng": ((("ctrl", "i"), "In nghiêng"),),
    "chữ nghiêng": ((("ctrl", "i"), "In nghiêng"),),
    "nghiêng": ((("ctrl", "i"), "In nghiêng"),),
    "italic": ((("ctrl", "i"), "In nghiêng"),),
    "gạch chân": ((("ctrl", "u"), "Gạch chân"),),
    "gạch dưới chữ": ((("ctrl", "u"), "Gạch chân"),),
    "underline": ((("ctrl", "u"), "Gạch chân"),),
    "xóa từ": ((("ctrl", "backspace"), "Xóa từ"),),
    "xoá từ": ((("ctrl", "backspace"), "Xóa từ"),),
    "delete word": ((("ctrl", "backspace"), "Xóa từ"),),
    "xóa từ phải": ((("ctrl", "delete"), "Xóa từ phải"),),
    "xoá từ phải": ((("ctrl", "delete"), "Xóa từ phải"),),
    "xóa từ sau": ((("ctrl", "delete"), "Xóa từ phải"),),
    "xoá từ sau": ((("ctrl", "delete"), "Xóa từ phải"),),
    "delete word forward": ((("ctrl", "delete"), "Xóa từ phải"),),
    "xóa": ((("backspace",), "Xóa lùi"),),
    "xoá": ((("backspace",), "Xóa lùi"),),
    "xóa lùi": ((("backspace",), "Xóa lùi"),),
    "xoá lùi": ((("backspace",), "Xóa lùi"),),
    "xóa ký tự": ((("backspace",), "Xóa ký tự"),),
    "xoá ký tự": ((("backspace",), "Xóa ký tự"),),
    "backspace": ((("backspace",), "Backspace"),),
    "xóa phải": ((("delete",), "Delete"),),
    "xoá phải": ((("delete",), "Delete"),),
    "xóa ký tự sau": ((("delete",), "Delete"),),
    "xoá ký tự sau": ((("delete",), "Delete"),),
    "delete": ((("delete",), "Delete"),),
    "xóa tới đầu dòng": (
        (("shift", "home"), "Chọn tới đầu dòng"),
        (("backspace",), "Xóa"),
    ),
    "xoá tới đầu dòng": (
        (("shift", "home"), "Chọn tới đầu dòng"),
        (("backspace",), "Xóa"),
    ),
    "xóa đến đầu dòng": (
        (("shift", "home"), "Chọn tới đầu dòng"),
        (("backspace",), "Xóa"),
    ),
    "xoá đến đầu dòng": (
        (("shift", "home"), "Chọn tới đầu dòng"),
        (("backspace",), "Xóa"),
    ),
    "xóa tới cuối dòng": (
        (("shift", "end"), "Chọn tới cuối dòng"),
        (("backspace",), "Xóa"),
    ),
    "xoá tới cuối dòng": (
        (("shift", "end"), "Chọn tới cuối dòng"),
        (("backspace",), "Xóa"),
    ),
    "xóa đến cuối dòng": (
        (("shift", "end"), "Chọn tới cuối dòng"),
        (("backspace",), "Xóa"),
    ),
    "xoá đến cuối dòng": (
        (("shift", "end"), "Chọn tới cuối dòng"),
        (("backspace",), "Xóa"),
    ),
    "xóa dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn dòng"),
        (("backspace",), "Xóa dòng"),
    ),
    "xoá dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn dòng"),
        (("backspace",), "Xóa dòng"),
    ),
    "xóa nguyên dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn dòng"),
        (("backspace",), "Xóa dòng"),
    ),
    "xoá nguyên dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn dòng"),
        (("backspace",), "Xóa dòng"),
    ),
    "xóa cả dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn dòng"),
        (("backspace",), "Xóa dòng"),
    ),
    "xuống hàng": ((("enter",), "Enter"),),
    "xuống dòng": ((("enter",), "Enter"),),
    "xuống hàng không gửi": ((("shift", "enter"), "Shift+Enter"),),
    "xuống dòng không gửi": ((("shift", "enter"), "Shift+Enter"),),
    "xuống hàng mềm": ((("shift", "enter"), "Shift+Enter"),),
    "shift enter": ((("shift", "enter"), "Shift+Enter"),),
    "gửi đi": ((("enter",), "Enter"),),
    "enter": ((("enter",), "Enter"),),
    "khoảng cách": ((("space",), "Space"),),
    "dấu cách": ((("space",), "Space"),),
    "cách ra": ((("space",), "Space"),),
    "cách": ((("space",), "Space"),),
    "space": ((("space",), "Space"),),
    "tab": ((("tab",), "Tab"),),
    "thụt lề": ((("tab",), "Tab"),),
    "lùi lề": ((("shift", "tab"), "Shift+Tab"),),
    "bỏ thụt lề": ((("shift", "tab"), "Shift+Tab"),),
    "shift tab": ((("shift", "tab"), "Shift+Tab"),),
    "đầu dòng": ((("home",), "Đầu dòng"),),
    "về đầu dòng": ((("home",), "Đầu dòng"),),
    "home": ((("home",), "Home"),),
    "cuối dòng": ((("end",), "Cuối dòng"),),
    "ra cuối dòng": ((("end",), "Cuối dòng"),),
    "end": ((("end",), "End"),),
    "lên trang": ((("pageup",), "Lên trang"),),
    "page up": ((("pageup",), "Page Up"),),
    "pageup": ((("pageup",), "Page Up"),),
    "xuống trang": ((("pagedown",), "Xuống trang"),),
    "page down": ((("pagedown",), "Page Down"),),
    "pagedown": ((("pagedown",), "Page Down"),),
    "trái": ((("left",), "Trái"),),
    "sang trái": ((("left",), "Trái"),),
    "qua trái": ((("left",), "Trái"),),
    "mũi tên trái": ((("left",), "Trái"),),
    "left": ((("left",), "Left"),),
    "phải": ((("right",), "Phải"),),
    "sang phải": ((("right",), "Phải"),),
    "qua phải": ((("right",), "Phải"),),
    "mũi tên phải": ((("right",), "Phải"),),
    "right": ((("right",), "Right"),),
    "lên": ((("up",), "Lên"),),
    "đi lên": ((("up",), "Lên"),),
    "mũi tên lên": ((("up",), "Lên"),),
    "up": ((("up",), "Up"),),
    "xuống": ((("down",), "Xuống"),),
    "đi xuống": ((("down",), "Xuống"),),
    "mũi tên xuống": ((("down",), "Xuống"),),
    "down": ((("down",), "Down"),),
    "chọn từ trái": ((("ctrl", "shift", "left"), "Chọn từ trái"),),
    "bôi đen từ trái": ((("ctrl", "shift", "left"), "Chọn từ trái"),),
    "chọn từ phải": ((("ctrl", "shift", "right"), "Chọn từ phải"),),
    "bôi đen từ phải": ((("ctrl", "shift", "right"), "Chọn từ phải"),),
    "chọn tới đầu dòng": ((("shift", "home"), "Chọn tới đầu dòng"),),
    "chọn đến đầu dòng": ((("shift", "home"), "Chọn tới đầu dòng"),),
    "bôi đen tới đầu dòng": ((("shift", "home"), "Chọn tới đầu dòng"),),
    "chọn tới cuối dòng": ((("shift", "end"), "Chọn tới cuối dòng"),),
    "chọn đến cuối dòng": ((("shift", "end"), "Chọn tới cuối dòng"),),
    "bôi đen tới cuối dòng": ((("shift", "end"), "Chọn tới cuối dòng"),),
    "chọn nguyên dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn nguyên dòng"),
    ),
    "chọn cả dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn nguyên dòng"),
    ),
    "bôi đen nguyên dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn nguyên dòng"),
    ),
    "bôi đen cả dòng": (
        (("home",), "Đầu dòng"),
        (("shift", "end"), "Chọn nguyên dòng"),
    ),
    "select line": (
        (("home",), "Home"),
        (("shift", "end"), "Select line"),
    ),
    "đổi bộ gõ": ((("ctrl", "shift"), "Đổi bộ gõ"),),
    "đổi tiếng việt": ((("ctrl", "shift"), "Đổi bộ gõ"),),
    "chuyển bộ gõ": ((("ctrl", "shift"), "Đổi bộ gõ"),),
    "switch keyboard": ((("ctrl", "shift"), "Đổi bộ gõ"),),
    "thoát": ((("escape",), "Esc"),),
    "escape": ((("escape",), "Esc"),),
    # Browser & Window Navigation
    "tab mới": ((("ctrl", "t"), "Mở tab mới"),),
    "new tab": ((("ctrl", "t"), "Mở tab mới"),),
    "đóng tab": ((("ctrl", "w"), "Đóng tab"),),
    "đóng tab này": ((("ctrl", "w"), "Đóng tab"),),
    "tắt tab": ((("ctrl", "w"), "Đóng tab"),),
    "close tab": ((("ctrl", "w"), "Đóng tab"),),
    "mở lại tab vừa đóng": ((("ctrl", "shift", "t"), "Khôi phục tab"),),
    "khôi phục tab": ((("ctrl", "shift", "t"), "Khôi phục tab"),),
    "lấy lại tab vừa tắt": ((("ctrl", "shift", "t"), "Khôi phục tab"),),
    "reopen tab": ((("ctrl", "shift", "t"), "Khôi phục tab"),),
    "tab tiếp theo": ((("ctrl", "tab"), "Tab tiếp theo"),),
    "chuyển tab phải": ((("ctrl", "tab"), "Tab tiếp theo"),),
    "chuyển tab": ((("ctrl", "tab"), "Tab tiếp theo"),),
    "next tab": ((("ctrl", "tab"), "Tab tiếp theo"),),
    "tab trước": ((("ctrl", "shift", "tab"), "Tab trước"),),
    "chuyển tab trái": ((("ctrl", "shift", "tab"), "Tab trước"),),
    "previous tab": ((("ctrl", "shift", "tab"), "Tab trước"),),
    "tải lại trang": ((("f5",), "Tải lại trang"),),
    "tải lại": ((("f5",), "Tải lại trang"),),
    "làm mới trang": ((("f5",), "Tải lại trang"),),
    "refresh": ((("f5",), "Tải lại trang"),),
    "reload": ((("f5",), "Tải lại trang"),),
    "thanh địa chỉ": ((("ctrl", "l"), "Thanh địa chỉ"),),
    "address bar": ((("ctrl", "l"), "Thanh địa chỉ"),),
    "chuyển cửa sổ": ((("alt", "tab"), "Chuyển cửa sổ"),),
    "đổi cửa sổ": ((("alt", "tab"), "Chuyển cửa sổ"),),
    "sang cửa sổ khác": ((("alt", "tab"), "Chuyển cửa sổ"),),
    "switch window": ((("alt", "tab"), "Chuyển cửa sổ"),),
    "xem tất cả cửa sổ": ((("win", "tab"), "Task View"),),
    "task view": ((("win", "tab"), "Task View"),),
    "về màn hình chính": ((("win", "d"), "Hiện Desktop"),),
    "ra desktop": ((("win", "d"), "Hiện Desktop"),),
    "màn hình chính": ((("win", "d"), "Hiện Desktop"),),
    "thu nhỏ tất cả": ((("win", "d"), "Hiện Desktop"),),
    "show desktop": ((("win", "d"), "Hiện Desktop"),),
    "file explorer": ((("win", "e"), "File Explorer"),),
    "thư mục": ((("win", "e"), "File Explorer"),),
    "explorer": ((("win", "e"), "File Explorer"),),
    "chụp màn hình": ((("win", "shift", "s"), "Chụp màn hình"),),
    "cắt màn hình": ((("win", "shift", "s"), "Chụp màn hình"),),
    "screenshot": ((("win", "shift", "s"), "Chụp màn hình"),),
    "snip": ((("win", "shift", "s"), "Chụp màn hình"),),
    "emoji": ((("win", "period"), "Bảng Emoji"),),
    "biểu tượng cảm xúc": ((("win", "period"), "Bảng Emoji"),),
    "phóng to": ((("ctrl", "plus"), "Phóng to"),),
    "zoom in": ((("ctrl", "plus"), "Phóng to"),),
    "thu nhỏ": ((("ctrl", "minus"), "Thu nhỏ"),),
    "zoom out": ((("ctrl", "minus"), "Thu nhỏ"),),
    "kích thước mặc định": ((("ctrl", "0"), "Zoom 100%"),),
    "reset zoom": ((("ctrl", "0"), "Zoom 100%"),),
    "toàn màn hình": ((("f11",), "Toàn màn hình"),),
    "full screen": ((("f11",), "Toàn màn hình"),),
    "lên đầu trang": ((("ctrl", "home"), "Lên đầu trang"),),
    "xuống cuối trang": ((("ctrl", "end"), "Xuống cuối trang"),),
    "quay lại trang trước": ((("alt", "left"), "Trang trước"),),
    "go back": ((("alt", "left"), "Trang trước"),),
    "đi tiếp": ((("alt", "right"), "Trang sau"),),
    "go forward": ((("alt", "right"), "Trang sau"),),
    "task manager": ((("ctrl", "shift", "escape"), "Task Manager"),),
    "quản lý tác vụ": ((("ctrl", "shift", "escape"), "Task Manager"),),
    # Media & Volume
    "tăng âm lượng": ((("volume_up",), "Tăng âm lượng"), (("volume_up",), "Tăng âm lượng")),
    "to lên": ((("volume_up",), "Tăng âm lượng"), (("volume_up",), "Tăng âm lượng")),
    "volume up": ((("volume_up",), "Tăng âm lượng"), (("volume_up",), "Tăng âm lượng")),
    "giảm âm lượng": ((("volume_down",), "Giảm âm lượng"), (("volume_down",), "Giảm âm lượng")),
    "nhỏ xuống": ((("volume_down",), "Giảm âm lượng"), (("volume_down",), "Giảm âm lượng")),
    "volume down": ((("volume_down",), "Giảm âm lượng"), (("volume_down",), "Giảm âm lượng")),
    "tắt tiếng": ((("volume_mute",), "Tắt/Bật tiếng"),),
    "im lặng": ((("volume_mute",), "Tắt/Bật tiếng"),),
    "mute": ((("volume_mute",), "Tắt/Bật tiếng"),),
    "phát nhạc": ((("media_play_pause",), "Phát / Tạm dừng"),),
    "tạm dừng": ((("media_play_pause",), "Phát / Tạm dừng"),),
    "play pause": ((("media_play_pause",), "Phát / Tạm dừng"),),
    "bài tiếp theo": ((("media_next",), "Bài tiếp theo"),),
    "next track": ((("media_next",), "Bài tiếp theo"),),
    "bài trước": ((("media_prev",), "Bài trước"),),
    "previous track": ((("media_prev",), "Bài trước"),),
    # Yellow-tier intents (classified as YELLOW automatically by classify_hotkey_safety!)
    "đóng ứng dụng": ((("alt", "f4"), "Đóng ứng dụng"),),
    "đóng cửa sổ": ((("alt", "f4"), "Đóng cửa sổ"),),
    "tắt ứng dụng": ((("alt", "f4"), "Đóng ứng dụng"),),
    "close window": ((("alt", "f4"), "Đóng cửa sổ"),),
    "khóa máy": ((("win", "l"), "Khóa máy tính"),),
    "khoá máy": ((("win", "l"), "Khóa máy tính"),),
    "khóa màn hình máy tính": ((("win", "l"), "Khóa máy tính"),),
    "lock pc": ((("win", "l"), "Khóa máy tính"),),
    "xóa vĩnh viễn": ((("shift", "delete"), "Xóa vĩnh viễn"),),
    "xoá vĩnh viễn": ((("shift", "delete"), "Xóa vĩnh viễn"),),
}


# Special single-character symbol intents useful without a physical keyboard
_TEXT_INTENT_TABLE: dict[str, tuple[str, str]] = {
    "a còng": ("@", "Ký tự @"),
    "dấu a còng": ("@", "Ký tự @"),
    "at sign": ("@", "Ký tự @"),
    "dấu thăng": ("#", "Ký tự #"),
    "thăng": ("#", "Ký tự #"),
    "hashtag": ("#", "Ký tự #"),
    "hash": ("#", "Ký tự #"),
    "gạch chéo": ("/", "Ký tự /"),
    "dấu gạch chéo": ("/", "Ký tự /"),
    "slash": ("/", "Ký tự /"),
    "gạch ngược": ("\\", "Ký tự \\"),
    "gạch chéo ngược": ("\\", "Ký tự \\"),
    "backslash": ("\\", "Ký tự \\"),
    "gạch dưới": ("_", "Ký tự _"),
    "dấu gạch dưới": ("_", "Ký tự _"),
    "underscore": ("_", "Ký tự _"),
    "dấu sao": ("*", "Ký tự *"),
    "hoa thị": ("*", "Ký tự *"),
    "asterisk": ("*", "Ký tự *"),
    "dấu bằng": ("=", "Ký tự ="),
    "equals": ("=", "Ký tự ="),
}

_NUMBER_WORDS: dict[str, int] = {
    "1": 1, "một": 1, "one": 1,
    "2": 2, "hai": 2, "two": 2,
    "3": 3, "ba": 3, "three": 3,
    "4": 4, "bốn": 4, "tư": 4, "four": 4,
    "5": 5, "năm": 5, "five": 5,
    "6": 6, "sáu": 6, "six": 6,
    "7": 7, "bảy": 7, "bẩy": 7, "seven": 7,
    "8": 8, "tám": 8, "eight": 8,
    "9": 9, "chín": 9, "nine": 9,
    "10": 10, "mười": 10, "ten": 10,
}
_NUM_ALT = "|".join(sorted(_NUMBER_WORDS.keys(), key=len, reverse=True))

_INFIX_REPEAT_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...], str], ...] = (
    (
        re.compile(rf"^xuống\s+(?P<n>{_NUM_ALT})\s+hàng$", re.IGNORECASE | re.UNICODE),
        ("enter",),
        "Enter",
    ),
    (
        re.compile(
            rf"^(?:xuống|đi\s+xuống|mũi\s+tên\s+xuống|down)\s+(?P<n>{_NUM_ALT})(?:\s+(?:dòng|lần|bước|lines?|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("down",),
        "Xuống",
    ),
    (
        re.compile(
            rf"^(?:lên|đi\s+lên|mũi\s+tên\s+lên|up)\s+(?P<n>{_NUM_ALT})(?:\s+(?:dòng|hàng|lần|bước|lines?|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("up",),
        "Lên",
    ),
    (
        re.compile(
            rf"^(?:trái|sang\s+trái|qua\s+trái|mũi\s+tên\s+trái|left)\s+(?P<n>{_NUM_ALT})(?:\s+(?:lần|bước|ký\s+tự|chữ|ô|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("left",),
        "Trái",
    ),
    (
        re.compile(
            rf"^(?:phải|sang\s+phải|qua\s+phải|mũi\s+tên\s+phải|right)\s+(?P<n>{_NUM_ALT})(?:\s+(?:lần|bước|ký\s+tự|chữ|ô|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("right",),
        "Phải",
    ),
    (
        re.compile(
            rf"^(?:cách|cách\s+ra|khoảng\s+cách|dấu\s+cách|space)\s+(?P<n>{_NUM_ALT})(?:\s+(?:cái|lần|ô|khoảng|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("space",),
        "Space",
    ),
    (
        re.compile(
            rf"^(?:xóa|xoá|xóa\s+lùi|xoá\s+lùi)\s+(?P<n>{_NUM_ALT})\s+(?:ký\s+tự|chữ\s+cái|chữ|cái|lần|chars?|times?)$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("backspace",),
        "Backspace",
    ),
    (
        re.compile(
            rf"^(?:xóa|xoá)\s+(?P<n>{_NUM_ALT})\s+(?:từ|words?)$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("ctrl", "backspace"),
        "Xóa từ",
    ),
    (
        re.compile(
            rf"^(?:xóa|xoá)\s+(?P<n>{_NUM_ALT})\s+(?:từ\s+phải|từ\s+sau)$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("ctrl", "delete"),
        "Xóa từ phải",
    ),
    (
        re.compile(
            rf"^(?:xóa\s+phải|xoá\s+phải|xóa\s+ký\s+tự\s+sau|delete)\s+(?P<n>{_NUM_ALT})(?:\s+(?:ký\s+tự|chữ|cái|lần|times?))?$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("delete",),
        "Delete",
    ),
    (
        re.compile(
            rf"^(?:chọn|bôi\s+đen)\s+(?P<n>{_NUM_ALT})\s+từ\s+trái$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("ctrl", "shift", "left"),
        "Chọn từ trái",
    ),
    (
        re.compile(
            rf"^(?:chọn|bôi\s+đen)\s+(?P<n>{_NUM_ALT})\s+từ\s+phải$",
            re.IGNORECASE | re.UNICODE,
        ),
        ("ctrl", "shift", "right"),
        "Chọn từ phải",
    ),
)

_SUFFIX_REPEAT_RE = re.compile(
    rf"^(?P<base>.+?)\s+(?P<n>{_NUM_ALT})\s+(?:lần|cái|bước|times?)$",
    re.IGNORECASE | re.UNICODE,
)

_REPEATABLE_INTENT_KEYS: frozenset[str] = frozenset(
    {
        "enter", "xuống hàng", "xuống dòng", "xuống hàng không gửi",
        "xuống dòng không gửi", "shift enter", "khoảng cách", "dấu cách",
        "cách", "cách ra", "space", "tab", "thụt lề", "lùi lề", "bỏ thụt lề",
        "shift tab", "xóa", "xoá", "xóa lùi", "xoá lùi", "xóa ký tự",
        "xoá ký tự", "backspace", "xóa phải", "xoá phải", "delete",
        "xóa từ", "xoá từ", "xóa từ phải", "xoá từ phải",
        "lên trang", "xuống trang", "page up", "page down", "pageup", "pagedown",
        "trái", "phải", "lên", "xuống", "sang trái", "sang phải", "đi lên", "đi xuống",
        "chọn từ trái", "chọn từ phải",
        "hoàn tác", "thu hồi", "quay lại", "lùi lại", "bỏ bước vừa rồi",
        "undo", "hân đu", "ân đu", "ăn đu", "un đu",
        "làm lại", "tiến tới", "khôi phục thao tác", "redo", "rì đu",
        "phóng to", "zoom in", "thu nhỏ", "zoom out",
    }
)


def strip_vietnamese_tones(text: str) -> str:
    """Strip Vietnamese diacritics and map ``đ/Đ -> d`` for phonetic matching.

    Runs in < 1 ms with 0 MB extra RAM and is ONLY used for Agent command
    matching (never modifies dictation text).
    """
    if not isinstance(text, str):
        return ""
    nfc = unicodedata.normalize("NFC", text)
    nfd = unicodedata.normalize("NFD", nfc)
    without_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    normalized_d = without_marks.replace("đ", "d").replace("Đ", "d")
    stripped = _EDGE_PUNCT_RE.sub("", normalized_d.strip().lower())
    return _MULTI_SPACE_RE.sub(" ", stripped)


# Precomputed tone-insensitive tables (built directly from NFC tables to avoid drift)
_TONELESS_INTENT_TABLE: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {}
for _intent_key, _intent_val in _INTENT_TABLE.items():
    _TONELESS_INTENT_TABLE.setdefault(strip_vietnamese_tones(_intent_key), _intent_val)

_TONELESS_TEXT_INTENT_TABLE: dict[str, tuple[str, str]] = {}
for _sym_key, _sym_val in _TEXT_INTENT_TABLE.items():
    _TONELESS_TEXT_INTENT_TABLE.setdefault(strip_vietnamese_tones(_sym_key), _sym_val)

_TONELESS_NUMBER_WORDS: dict[str, int] = {}
for _num_key, _num_val in _NUMBER_WORDS.items():
    _TONELESS_NUMBER_WORDS.setdefault(strip_vietnamese_tones(_num_key), _num_val)
_TONELESS_NUM_ALT = "|".join(sorted(_TONELESS_NUMBER_WORDS.keys(), key=len, reverse=True))

_TONELESS_REPEATABLE_INTENT_KEYS: frozenset[str] = frozenset(
    strip_vietnamese_tones(k) for k in _REPEATABLE_INTENT_KEYS
)

_TONELESS_REPEATABLE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...], str], ...] = (
    (
        re.compile(rf"^xuong\s+(?P<n>{_TONELESS_NUM_ALT})\s+hang$"),
        ("enter",),
        "Enter",
    ),
    (
        re.compile(
            rf"^(?:xuong|di\s+xuong|mui\s+ten\s+xuong|down)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:dong|lan|buoc|lines?|times?))?$"
        ),
        ("down",),
        "Xuống",
    ),
    (
        re.compile(
            rf"^(?:len|di\s+len|mui\s+ten\s+len|up)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:dong|hang|lan|buoc|lines?|times?))?$"
        ),
        ("up",),
        "Lên",
    ),
    (
        re.compile(
            rf"^(?:trai|sang\s+trai|qua\s+trai|mui\s+ten\s+trai|left)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:lan|buoc|ky\s+tu|chu|o|times?))?$"
        ),
        ("left",),
        "Trái",
    ),
    (
        re.compile(
            rf"^(?:phai|sang\s+phai|qua\s+phai|mui\s+ten\s+phai|right)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:lan|buoc|ky\s+tu|chu|o|times?))?$"
        ),
        ("right",),
        "Phải",
    ),
    (
        re.compile(
            rf"^(?:cach|cach\s+ra|khoang\s+cach|dau\s+cach|space)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:cai|lan|o|khoang|times?))?$"
        ),
        ("space",),
        "Space",
    ),
    (
        re.compile(
            rf"^(?:xoa|xoa\s+lui)\s+(?P<n>{_TONELESS_NUM_ALT})\s+(?:ky\s+tu|chu\s+cai|chu|cai|lan|chars?|times?)$"
        ),
        ("backspace",),
        "Backspace",
    ),
    (
        re.compile(rf"^xoa\s+(?P<n>{_TONELESS_NUM_ALT})\s+(?:tu|words?)$"),
        ("ctrl", "backspace"),
        "Xóa từ",
    ),
    (
        re.compile(rf"^xoa\s+(?P<n>{_TONELESS_NUM_ALT})\s+(?:tu\s+phai|tu\s+sau)$"),
        ("ctrl", "delete"),
        "Xóa từ phải",
    ),
    (
        re.compile(
            rf"^(?:xoa\s+phai|xoa\s+ky\s+tu\s+sau|delete)\s+(?P<n>{_TONELESS_NUM_ALT})(?:\s+(?:ky\s+tu|chu|cai|lan|times?))?$"
        ),
        ("delete",),
        "Delete",
    ),
    (
        re.compile(rf"^(?:chon|boi\s+den)\s+(?P<n>{_TONELESS_NUM_ALT})\s+tu\s+trai$"),
        ("ctrl", "shift", "left"),
        "Chọn từ trái",
    ),
    (
        re.compile(rf"^(?:chon|boi\s+den)\s+(?P<n>{_TONELESS_NUM_ALT})\s+tu\s+phai$"),
        ("ctrl", "shift", "right"),
        "Chọn từ phải",
    ),
)

_TONELESS_SUFFIX_REPEAT_RE = re.compile(
    rf"^(?P<base>.+?)\s+(?P<n>{_TONELESS_NUM_ALT})\s+(?:lan|cai|buoc|times?)$"
)

# Multi-word tone-insensitive phonetic normalizations (ONLY used when >=1 modifier present)
_TONELESS_PHONETIC_PHRASE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?<!\w)(?:phim\s+)?(?:(?:cua\s+so\s+)?(?:windows|window|win\s+do|uyn\s+do|uyn|win)|cua\s+so)(?!\w)"
        ),
        " win ",
    ),
    (
        re.compile(
            r"(?<!\w)(?:phim\s+)?(?:control|ctrl|can\s+trol|con\s+trol|can\s+tron|con\s+tron|con\s+tro|khon\s+tro|can\s+tren|can\s+toi|can\s+tinh|can\s+cho|con\s+cho)(?!\w)"
        ),
        " ctrl ",
    ),
    (re.compile(r"(?<!\w)(?:phim\s+)?(?:shift|ship|sip|xip|sep)(?!\w)"), " shift "),
    (re.compile(r"(?<!\w)(?:phim\s+)?(?:alt|an|on)(?!\w)"), " alt "),
    (re.compile(r"(?<!\w)(?:ve\s+kep|ve\s+dup|dup\s+bo\s+liu|dap\s+liu)(?!\w)"), " w "),
    (re.compile(r"(?<!\w)(?:e\s+ro|a\s+ro)(?!\w)"), " r "),
    (re.compile(r"(?<!\w)(?:en\s+lo)(?!\w)"), " l "),
    (re.compile(r"(?<!\w)(?:i\s+dai)(?!\w)"), " y "),
    (re.compile(r"(?<!\w)(?:en\s+to)(?!\w)"), " enter "),
    (re.compile(r"(?<!\w)(?:page\s+up|len\s+trang)(?!\w)"), " pageup "),
    (re.compile(r"(?<!\w)(?:page\s+down|xuong\s+trang)(?!\w)"), " pagedown "),
    (re.compile(r"(?<!\w)(?:print\s+screen|chup\s+man)(?!\w)"), " printscreen "),
    (re.compile(r"(?<!\w)(?:dau\s+cong|cong)(?!\w)"), " plus "),
    (re.compile(r"(?<!\w)(?:dau\s+tru|tru)(?!\w)"), " minus "),
    (re.compile(r"(?<!\w)(?:dau\s+cham|cham)(?!\w)"), " period "),
    (re.compile(r"(?<!\w)to\s+hop(?!\w)"), " "),
    (re.compile(r"(?<!\w)(?:ep|f)\s*(1[0-2]|[1-9])(?!\w)"), r" f\1 "),
)

# Tone-insensitive single-token phonetic aliases for explicit hotkey chords
_TONELESS_KEY_TOKENS: dict[str, str] = {
    "ctrl": "ctrl",
    "win": "win",
    "alt": "alt",
    "shift": "shift",
    # Letters & Vietnamese STT homophones (toneless)
    "a": "a", "ay": "a", "ai": "a",
    "b": "b", "be": "b", "bi": "b",
    "c": "c", "co": "c", "xe": "c", "xi": "c", "se": "c", "xo": "c", "xay": "c", "xai": "c",
    "d": "d", "de": "d", "di": "d", "do": "d",
    "e": "e",
    "f": "f", "ep": "f", "fo": "f",
    "g": "g", "gie": "g", "go": "g",
    "h": "h", "hat": "h", "ho": "h",
    "i": "i",
    "j": "j",
    "k": "k", "ca": "k", "kay": "k",
    "l": "l", "eo": "l", "lo": "l",
    "m": "m", "em": "m", "mo": "m",
    "n": "n", "en": "n", "no": "n",
    "o": "o",
    "p": "p", "pe": "p", "pi": "p", "po": "p",
    "q": "q", "quy": "q", "kiu": "q",
    "r": "r", "ro": "r",
    "s": "s", "et": "s", "es": "s", "xet": "s", "so": "s",
    "t": "t", "te": "t", "ti": "t", "to": "t",
    "u": "u",
    "v": "v", "ve": "v", "vi": "v", "vo": "v", "vay": "v",
    "w": "w", "dup": "w",
    "x": "x", "ich": "x", "it": "x", "ech": "x",
    "y": "y", "oai": "y",
    "z": "z", "dat": "z", "giat": "z", "det": "z", "giet": "z", "zet": "z", "dep": "z", "ret": "z",
    # Digits
    "0": "0", "khong": "0",
    "1": "1", "mot": "1",
    "2": "2", "hai": "2",
    "3": "3", "ba": "3",
    "4": "4", "bon": "4",
    "5": "5", "nam": "5",
    "6": "6", "sau": "6",
    "7": "7", "bay": "7",
    "8": "8", "tam": "8",
    "9": "9", "chin": "9",
    # Special keys
    "tab": "tab", "tap": "tab",
    "enter": "enter",
    "esc": "escape", "escape": "escape",
    "space": "space", "cach": "space",
    "backspace": "backspace",
    "delete": "delete", "del": "delete", "deo": "delete",
    "home": "home",
    "end": "end",
    "insert": "insert",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "left": "left", "trai": "left",
    "right": "right", "phai": "right",
    "up": "up", "len": "up",
    "down": "down", "xuong": "down",
    "printscreen": "printscreen",
    "plus": "plus", "+": "plus",
    "minus": "minus", "-": "minus",
    "period": "period", ".": "period",
    "comma": "comma", ",": "comma",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
}


def _try_parse_repeatable_intent(phrase: str) -> list[AgentStep] | None:
    """Parse repeatable Keyboard-Only Gap commands (1..10 repeats)."""
    for pattern, keys, label in _INFIX_REPEAT_PATTERNS:
        m = pattern.match(phrase)
        if m is not None:
            count = _NUMBER_WORDS.get(m.group("n").lower(), 1)
            count = max(1, min(MAX_REPEAT_COUNT, count))
            return [AgentStep(keys=keys, label=label, repeat=count)]

    m_suf = _SUFFIX_REPEAT_RE.match(phrase)
    if m_suf is not None:
        base = m_suf.group("base").strip()
        count = _NUMBER_WORDS.get(m_suf.group("n").lower(), 1)
        count = max(1, min(MAX_REPEAT_COUNT, count))
        if base in _REPEATABLE_INTENT_KEYS:
            intent_def = _INTENT_TABLE.get(base)
            if intent_def is not None and len(intent_def) == 1:
                keys, label = intent_def[0]
                return [AgentStep(keys=keys, label=label, repeat=count)]
    return None


def normalize_agent_phrase(text: str) -> str:
    """Normalize an agent utterance to lowercase NFC without edge punctuation."""
    nfc = unicodedata.normalize("NFC", text)
    stripped = _EDGE_PUNCT_RE.sub("", nfc.strip().lower())
    return _MULTI_SPACE_RE.sub(" ", stripped)


def _strip_fillers(phrase: str) -> str:
    cur = phrase.strip()
    for _ in range(3):
        updated = _LEADING_FILLERS_RE.sub("", cur).strip()
        if updated == cur:
            break
        cur = updated
    return cur


def _try_parse_toneless_repeatable_intent(phrase: str) -> list[AgentStep] | None:
    """Tone-insensitive fallback parser for repeatable Agent commands (1..10 repeats)."""
    for pattern, keys, label in _TONELESS_REPEATABLE_PATTERNS:
        m = pattern.match(phrase)
        if m is not None:
            count = _TONELESS_NUMBER_WORDS.get(m.group("n"), 1)
            count = max(1, min(MAX_REPEAT_COUNT, count))
            return [AgentStep(keys=keys, label=label, repeat=count)]

    m_suf = _TONELESS_SUFFIX_REPEAT_RE.match(phrase)
    if m_suf is not None:
        base = m_suf.group("base").strip()
        count = _TONELESS_NUMBER_WORDS.get(m_suf.group("n"), 1)
        count = max(1, min(MAX_REPEAT_COUNT, count))
        if base in _TONELESS_REPEATABLE_INTENT_KEYS:
            intent_def = _TONELESS_INTENT_TABLE.get(base)
            if intent_def is not None and len(intent_def) == 1:
                keys, label = intent_def[0]
                return [AgentStep(keys=keys, label=label, repeat=count)]
    return None


def _strip_toneless_fillers(phrase: str) -> str:
    cur = phrase.strip()
    for _ in range(3):
        updated = _TONELESS_LEADING_FILLERS_RE.sub("", cur).strip()
        if updated == cur:
            break
        cur = updated
    return cur


def classify_text_safety(raw_text: str) -> tuple[AgentSafetyLevel, str]:
    """Check whether the raw spoken command hits any Tier-Red blocked rule."""
    normalized = normalize_agent_phrase(raw_text)
    for pattern, reason in _RED_PATTERNS:
        if pattern.search(normalized):
            return AgentSafetyLevel.RED, reason
    toneless = strip_vietnamese_tones(normalized)
    for pattern, reason in _TONELESS_RED_PATTERNS:
        if pattern.search(toneless):
            return AgentSafetyLevel.RED, reason
    return AgentSafetyLevel.GREEN, ""


def classify_hotkey_safety(keys: Sequence[str]) -> AgentSafetyLevel:
    """Classify a single normalized key chord as GREEN or YELLOW."""
    if not keys:
        return AgentSafetyLevel.GREEN
    key_set = frozenset(normalize_key_name(k) for k in keys)
    if key_set in _YELLOW_CHORDS:
        return AgentSafetyLevel.YELLOW
    return AgentSafetyLevel.GREEN


def parse_hotkey_string(hotkey_expr: str) -> tuple[str, ...]:
    """Parse a canonical hotkey string like ``'win+v'`` or ``'ctrl+shift+t'``."""
    if not isinstance(hotkey_expr, str) or not hotkey_expr.strip():
        raise ValueError("hotkey_expr must be a non-empty string.")
    parts = [p.strip() for p in re.split(r"[+\s]+", hotkey_expr.strip()) if p.strip()]
    if not parts or len(parts) > 4:
        raise ValueError(f"Invalid hotkey expression: {hotkey_expr!r}")
    return tuple(normalize_key_name(p) for p in parts)


# Contextual Enter STT mishearings ONLY valid when paired with a modifier (e.g. "shift inter")
_CONTEXTUAL_ENTER_RE = re.compile(
    r"(?<!\w)(shift|ctrl|alt|win)\s+(?:in\s+tơ|inter|in\s+têr|in\s+tờ)(?!\w)",
    re.IGNORECASE,
)
_TONELESS_CONTEXTUAL_ENTER_RE = re.compile(
    r"(?<!\w)(shift|ctrl|alt|win)\s+(?:in\s+to|inter|in\s+ter|an\s+to)(?!\w)"
)


def _try_parse_spoken_hotkey(clause: str) -> tuple[str, ...] | None:
    """Parse a spoken VI/EN hotkey phrase like ``'windows về'`` or ``'căn trôn xê'``."""
    work = f" {clause} "
    for pattern, replacement in _PHONETIC_PHRASE_REPLACEMENTS:
        work = pattern.sub(replacement, work)
    work = work.replace("+", " ")
    raw_tokens = [t for t in _MULTI_SPACE_RE.split(work.strip()) if t]
    if not raw_tokens:
        return None

    # Drop filler words inside spoken chord like "và" / "với" / "phím" / "nút"
    filtered = [t for t in raw_tokens if t not in {"và", "với", "phím", "nút", "tổ", "hợp", "bấm", "nhấn", "mở"}]
    if not filtered or len(filtered) > 4:
        return None

    # Normalize noisy Enter mishearings ONLY when preceded by an explicit modifier key
    filtered_str = _CONTEXTUAL_ENTER_RE.sub(r"\1 enter", " ".join(filtered))
    filtered = [t for t in filtered_str.split() if t]

    mapped: list[str] = []
    for tok in filtered:
        key = _PHONETIC_KEY_TOKENS.get(tok)
        if key is None:
            return None
        mapped.append(key)

    has_modifier = any(k in MODIFIER_KEYS for k in mapped)
    # Require either >=1 modifier (e.g. Win+V, Ctrl+C, Alt+Tab) or a single unambiguous
    # function/navigation key (e.g. F5, F11, Esc, Enter, Tab, PrintScreen)
    if has_modifier:
        # Deduplicate modifiers while preserving order
        deduped: list[str] = []
        for k in mapped:
            if k in MODIFIER_KEYS and k in deduped:
                continue
            deduped.append(k)
        # Reject modifier-only except single "win"
        non_mods = [k for k in deduped if k not in MODIFIER_KEYS]
        if not non_mods and deduped != ["win"]:
            return None
        if len(non_mods) > 1:
            return None
        return tuple(deduped)

    if len(mapped) == 1 and mapped[0] in {
        "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
        "escape", "enter", "tab", "backspace", "delete", "home", "end",
        "pageup", "pagedown", "printscreen",
    }:
        return (mapped[0],)

    return None


def _try_parse_toneless_hotkey(toneless_clause: str) -> tuple[str, ...] | None:
    """Parse a tone-stripped spoken VI/EN hotkey phrase like ``'can cho dat'``."""
    work = f" {toneless_clause} "
    for pattern, replacement in _TONELESS_PHONETIC_PHRASE_REPLACEMENTS:
        work = pattern.sub(replacement, work)
    work = work.replace("+", " ")
    raw_tokens = [t for t in _MULTI_SPACE_RE.split(work.strip()) if t]
    if not raw_tokens:
        return None

    # Drop toneless filler tokens inside chords (note: 'to hop' is already removed above)
    filtered = [t for t in raw_tokens if t not in {"va", "voi", "phim", "nut", "hop", "bam", "nhan", "mo"}]
    if not filtered or len(filtered) > 4:
        return None

    # Normalize noisy Enter mishearings ONLY when preceded by an explicit modifier key
    filtered_str = _TONELESS_CONTEXTUAL_ENTER_RE.sub(r"\1 enter", " ".join(filtered))
    filtered = [t for t in filtered_str.split() if t]

    mapped: list[str] = []
    for tok in filtered:
        key = _TONELESS_KEY_TOKENS.get(tok)
        if key is None:
            return None
        mapped.append(key)

    has_modifier = any(k in MODIFIER_KEYS for k in mapped)
    if has_modifier:
        deduped: list[str] = []
        for k in mapped:
            if k in MODIFIER_KEYS and k in deduped:
                continue
            deduped.append(k)
        non_mods = [k for k in deduped if k not in MODIFIER_KEYS]
        if not non_mods and deduped != ["win"]:
            return None
        if len(non_mods) > 1:
            return None
        return tuple(deduped)

    if len(mapped) == 1 and mapped[0] in {
        "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
        "escape", "enter", "tab", "backspace", "delete", "home", "end",
        "pageup", "pagedown", "printscreen",
    }:
        return (mapped[0],)

    return None


def _summarize_steps(steps: Sequence[AgentStep]) -> str:
    if not steps:
        return ""
    parts: list[str] = []
    for s in steps:
        if s.text:
            base = s.label or s.text
        else:
            base = format_hotkey_label(s.keys)
        parts.append(f"{base} ×{s.repeat}" if s.repeat > 1 else base)
    # Deduplicate consecutive identical volume taps in display summary
    compact: list[str] = []
    for p in parts:
        if not compact or compact[-1] != p:
            compact.append(p)
    return " → ".join(compact)


class AgentCommandEngine:
    """2-Tier Hybrid AI Control & Desktop Agent planner."""

    def __init__(
        self,
        *,
        tiny_ai_editor: Any | None = None,
        ai_fallback_enabled: bool = True,
        macros: Mapping[str, str] | None = None,
    ) -> None:
        self._tiny_ai_editor = tiny_ai_editor
        self.ai_fallback_enabled = bool(ai_fallback_enabled)
        self._macros: dict[str, str] = {}
        if macros:
            self.set_macros(macros)

    def set_macros(self, macros: Mapping[str, str]) -> None:
        """Replace user custom spoken macros (``phrase -> 'win+v'``)."""
        self._macros = {
            normalize_agent_phrase(k): str(v).strip().lower()
            for k, v in macros.items()
            if normalize_agent_phrase(k) and str(v).strip()
        }

    def _match_single_clause(self, clause: str) -> tuple[list[AgentStep], str] | None:
        norm = normalize_agent_phrase(clause)
        if not norm:
            return None

        # Candidate forms: raw normalized + filler-stripped
        stripped = _strip_fillers(norm)
        candidates = [norm] if stripped == norm else [norm, stripped]

        # 1A. User custom macros first
        for cand in candidates:
            macro_expr = self._macros.get(cand)
            if macro_expr:
                try:
                    # Allow multi-step macros separated by ';'
                    macro_steps: list[AgentStep] = []
                    for part in [p.strip() for p in macro_expr.split(";") if p.strip()][:MAX_CHAIN_STEPS]:
                        keys = parse_hotkey_string(part)
                        macro_steps.append(AgentStep(keys=keys, label=format_hotkey_label(keys)))
                    if macro_steps:
                        return macro_steps, "tier1_macro"
                except ValueError:
                    pass

        # 1B. Natural VI/EN intent table (exact before repeatable & symbol lookup)
        for cand in candidates:
            intent_def = _INTENT_TABLE.get(cand)
            if intent_def is not None:
                steps = [AgentStep(keys=keys, label=label) for keys, label in intent_def]
                return steps, "tier1_instant"

        # 1B-2. Special character symbol intents (e.g. "a còng" -> "@")
        for cand in candidates:
            sym_def = _TEXT_INTENT_TABLE.get(cand)
            if sym_def is not None:
                sym_text, sym_label = sym_def
                return [AgentStep(keys=(), label=sym_label, text=sym_text)], "tier1_instant"

        # 1B-3. Repeatable Keyboard-Only Gap intents (e.g. "cách 3 cái", "xóa 2 từ", "trái 4 lần")
        for cand in candidates:
            rep_steps = _try_parse_repeatable_intent(cand)
            if rep_steps is not None:
                return rep_steps, "tier1_instant"

        # 1C. Spoken hotkey chord parser with exact VI/EN phonetic alias repair
        for cand in candidates:
            chord = _try_parse_spoken_hotkey(cand)
            if chord is not None:
                return [AgentStep(keys=chord, label=format_hotkey_label(chord))], "tier1_instant"

        # 1D. Tone-insensitive fallback (ONLY for Agent command matching)
        toneless_candidates: list[str] = []
        for cand in candidates:
            tl = strip_vietnamese_tones(cand)
            if tl and tl not in toneless_candidates:
                toneless_candidates.append(tl)
            tl_stripped = _strip_toneless_fillers(tl)
            if tl_stripped and tl_stripped not in toneless_candidates:
                toneless_candidates.append(tl_stripped)

        for tl_cand in toneless_candidates:
            intent_def = _TONELESS_INTENT_TABLE.get(tl_cand)
            if intent_def is not None:
                steps = [AgentStep(keys=keys, label=label) for keys, label in intent_def]
                return steps, "tier1_instant"

        for tl_cand in toneless_candidates:
            sym_def = _TONELESS_TEXT_INTENT_TABLE.get(tl_cand)
            if sym_def is not None:
                sym_text, sym_label = sym_def
                return [AgentStep(keys=(), label=sym_label, text=sym_text)], "tier1_instant"

        for tl_cand in toneless_candidates:
            rep_steps = _try_parse_toneless_repeatable_intent(tl_cand)
            if rep_steps is not None:
                return rep_steps, "tier1_instant"

        for tl_cand in toneless_candidates:
            chord = _try_parse_toneless_hotkey(tl_cand)
            if chord is not None:
                return [AgentStep(keys=chord, label=format_hotkey_label(chord))], "tier1_instant"

        return None

    def plan(self, raw_text: str, *, allow_ai_fallback: bool | None = None) -> AgentPlan:
        """Plan a safe, validated execution sequence for a spoken Agent command."""
        if not isinstance(raw_text, str) or not raw_text.strip():
            return AgentPlan(
                raw_text=raw_text if isinstance(raw_text, str) else "",
                steps=(),
                safety=AgentSafetyLevel.GREEN,
                tier="unmatched",
                summary="",
            )

        # Strip Whisper trailing ellipsis hallucination tail (e.g. "sip inter. of.........")
        cleaned_raw = re.sub(
            r"\.+\s*(?:[a-zA-Z]{1,3}\s*)?\.{2,}\s*$",
            ".",
            raw_text.strip(),
        )

        # 0. Tier-Red safety guard on raw utterance ALWAYS runs first
        text_safety, blocked_reason = classify_text_safety(cleaned_raw)
        if text_safety == AgentSafetyLevel.RED:
            return AgentPlan(
                raw_text=raw_text,
                steps=(),
                safety=AgentSafetyLevel.RED,
                tier="blocked",
                summary="Đã chặn lệnh nguy hiểm",
                blocked_reason=blocked_reason,
            )

        # 1. Try full utterance first (in case a macro or intent contains 'rồi'),
        #    then split chained clauses ("chọn hết rồi sao chép rồi chuyển cửa sổ rồi dán")
        full_match = self._match_single_clause(cleaned_raw)
        planned_steps: list[AgentStep] = []
        used_tier = "tier1_instant"
        negated_utterance = bool(_NEGATION_PREFIX_RE.match(cleaned_raw))

        if full_match is not None:
            planned_steps, used_tier = full_match
        elif not negated_utterance:
            clauses = [c.strip() for c in _CHAIN_SPLIT_RE.split(cleaned_raw) if c.strip()]
            if len(clauses) > 1:
                if len(clauses) > MAX_CHAIN_STEPS:
                    return AgentPlan(
                        raw_text=raw_text,
                        steps=(),
                        safety=AgentSafetyLevel.RED,
                        tier="blocked",
                        summary=f"Chuỗi quá {MAX_CHAIN_STEPS} bước",
                        blocked_reason=(
                            f"Chuỗi lệnh có {len(clauses)} bước (tối đa {MAX_CHAIN_STEPS}). "
                            "Đã từ chối toàn bộ để tránh thực thi thiếu bước."
                        ),
                    )
                chain_ok = True
                for clause in clauses:
                    # Reject entire chain if any clause is negated (e.g. "chọn tất cả rồi đừng xóa")
                    if _NEGATION_PREFIX_RE.match(clause):
                        chain_ok = False
                        break
                    m = self._match_single_clause(clause)
                    if m is None:
                        chain_ok = False
                        break
                    c_steps, c_tier = m
                    if c_tier == "tier1_macro":
                        used_tier = "tier1_macro"
                    planned_steps.extend(c_steps)
                if not chain_ok:
                    planned_steps.clear()

        # 2. Tier-2 Local Tiny AI Agent Fallback (NEVER runs on negated utterances,
        #    always requires YELLOW confirmation — LLM never auto-executes actions).
        use_ai = self.ai_fallback_enabled if allow_ai_fallback is None else bool(allow_ai_fallback)
        if not planned_steps and not negated_utterance and use_ai and self._tiny_ai_editor is not None:
            plan_fn = getattr(self._tiny_ai_editor, "plan_agent_steps", None)
            if callable(plan_fn):
                ai_raw_steps = plan_fn(cleaned_raw, local_only=True)
                if ai_raw_steps and len(ai_raw_steps) > MAX_CHAIN_STEPS:
                    return AgentPlan(
                        raw_text=raw_text,
                        steps=(),
                        safety=AgentSafetyLevel.RED,
                        tier="blocked",
                        summary=f"Chuỗi quá {MAX_CHAIN_STEPS} bước",
                        blocked_reason=(
                            f"Kế hoạch AI có {len(ai_raw_steps)} bước (tối đa {MAX_CHAIN_STEPS}). "
                            "Đã từ chối toàn bộ để tránh thực thi thiếu bước."
                        ),
                    )
                if ai_raw_steps:
                    validated_ai: list[AgentStep] = []
                    for item in ai_raw_steps:
                        raw_keys = item.get("keys") if isinstance(item, dict) else None
                        if not isinstance(raw_keys, list) or not raw_keys:
                            continue
                        try:
                            norm_keys = tuple(normalize_key_name(str(k)) for k in raw_keys)
                        except ValueError:
                            validated_ai.clear()
                            break
                        if not all(k in SUPPORTED_HOTKEY_VK for k in norm_keys):
                            validated_ai.clear()
                            break
                        label = str(item.get("label") or "").strip() or format_hotkey_label(norm_keys)
                        ai_label_safety, ai_label_reason = classify_text_safety(label)
                        if ai_label_safety == AgentSafetyLevel.RED:
                            return AgentPlan(
                                raw_text=raw_text,
                                steps=(),
                                safety=AgentSafetyLevel.RED,
                                tier="blocked",
                                summary="Đã chặn lệnh nguy hiểm",
                                blocked_reason=ai_label_reason,
                            )
                        validated_ai.append(AgentStep(keys=norm_keys, label=label))
                    if validated_ai:
                        planned_steps = validated_ai
                        used_tier = "tier2_tiny_ai"

        if not planned_steps:
            return AgentPlan(
                raw_text=raw_text,
                steps=(),
                safety=AgentSafetyLevel.GREEN,
                tier="unmatched",
                summary="",
            )

        # Refuse over-long plans instead of silently dropping trailing steps!
        if len(planned_steps) > MAX_CHAIN_STEPS:
            return AgentPlan(
                raw_text=raw_text,
                steps=(),
                safety=AgentSafetyLevel.RED,
                tier="blocked",
                summary=f"Chuỗi quá {MAX_CHAIN_STEPS} bước",
                blocked_reason=(
                    f"Chuỗi lệnh mở rộng thành {len(planned_steps)} bước (tối đa {MAX_CHAIN_STEPS}). "
                    "Đã từ chối toàn bộ để tránh thực thi thiếu bước."
                ),
            )

        # Insert natural inter-step pauses for chained actions.
        # Manager Policy: LLM-proposed plans (tier2_tiny_ai) ALWAYS require YELLOW confirmation.
        final_steps: list[AgentStep] = []
        overall_safety = (
            AgentSafetyLevel.YELLOW
            if used_tier == "tier2_tiny_ai"
            else AgentSafetyLevel.GREEN
        )
        for idx, step in enumerate(planned_steps):
            step_safety = classify_hotkey_safety(step.keys)
            if step_safety == AgentSafetyLevel.YELLOW:
                overall_safety = AgentSafetyLevel.YELLOW
            sleep_ms = 0
            if idx < len(planned_steps) - 1:
                key_set = frozenset(step.keys)
                if key_set in (frozenset({"alt", "tab"}), frozenset({"win", "tab"}), frozenset({"win", "d"})):
                    sleep_ms = WINDOW_SWITCH_SLEEP_MS
                else:
                    sleep_ms = DEFAULT_CHAIN_SLEEP_MS
            final_steps.append(
                AgentStep(
                    keys=step.keys,
                    label=step.label,
                    sleep_after_ms=sleep_ms,
                    text=step.text,
                    repeat=max(1, min(MAX_REPEAT_COUNT, int(step.repeat))),
                )
            )

        return AgentPlan(
            raw_text=raw_text,
            steps=tuple(final_steps),
            safety=overall_safety,
            tier=used_tier,
            summary=_summarize_steps(final_steps),
        )
