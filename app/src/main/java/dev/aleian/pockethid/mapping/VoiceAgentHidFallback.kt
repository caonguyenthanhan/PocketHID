package dev.aleian.pockethid.mapping

import dev.aleian.pockethid.action.ActionDispatcher
import dev.aleian.pockethid.action.ActionExecutionPlan
import dev.aleian.pockethid.model.HidConstants
import dev.aleian.pockethid.transport.InputTransport
import kotlinx.coroutines.delay
import java.text.Normalizer
import java.util.Locale

data class HidAgentChord(
    val keyCode: Byte,
    val modifiers: Byte,
    val label: String
)

/**
 * Pure JVM local Bluetooth HID fallback for Agent voice commands when connected
 * directly to a PC over standard BT HID without PocketHID Desktop Companion running.
 *
 * Only executes GREEN-tier safe shortcuts (never destructive/Red or Yellow chords).
 */
object VoiceAgentHidFallback {

    private val VI_LOCALE = Locale("vi", "VN")
    private val COMBINING_MARKS_RE = Regex("\\p{InCombiningDiacriticalMarks}+")
    private val EDGE_PUNCT = Regex("^[\\s.,!?;:…\"'()\\[\\]{}\\-–—]+|[\\s.,!?;:…\"'()\\[\\]{}\\-–—]+$")
    private val MULTI_SPACE = Regex("\\s+")
    private val FILLERS = Regex(
        "^(?:hãy|làm\\s+ơn|giúp\\s+tôi|giúp\\s+mình|vui\\s+lòng|bấm\\s+tổ\\s+hợp\\s+phím|" +
            "bấm\\s+phím|nhấn\\s+phím|bấm|nhấn|mở\\s+phím|mở|please|press|hit|open)\\s+",
        RegexOption.IGNORE_CASE
    )
    private val FILLERS_TONE_STRIPPED = Regex(
        "^(?:hay|lam\\s+on|giup\\s+toi|giup\\s+minh|vui\\s+long|bam\\s+to\\s+hop\\s+phim|" +
            "bam\\s+phim|nhan\\s+phim|bam|nhan|mo\\s+phim|mo|please|press|hit|open)\\s+",
        RegexOption.IGNORE_CASE
    )
    private val CHAIN_SPLIT = Regex(
        "\\s+(?:xong\\s+rồi|sau\\s+đó|tiếp\\s+theo|rồi|xong\\s+roi|sau\\s+do|tiep\\s+theo|roi|and\\s+then|then)\\s+",
        RegexOption.IGNORE_CASE
    )
    private val RED_BLOCK_RE = Regex(
        "(?<![\\p{L}\\p{N}_])(?:tắt\\s+máy|shutdown|khởi\\s+động\\s+lại|restart|reboot|format|powershell|regedit|alt\\s*f4|đóng\\s+ứng\\s+dụng|khóa\\s+máy|xóa\\s+vĩnh\\s+viễn|xoá\\s+vĩnh\\s+viễn)(?![\\p{L}\\p{N}_])",
        RegexOption.IGNORE_CASE
    )
    private val RED_BLOCK_TONE_STRIPPED_RE = Regex(
        "(?<![a-z0-9_])(?:tat\\s+may|shutdown|khoi\\s+dong\\s+lai|restart|reboot|format|powershell|regedit|alt\\s*f4|dong\\s+ung\\s+dung|khoa\\s+may|xoa\\s+vinh\\s+vien)(?![a-z0-9_])",
        RegexOption.IGNORE_CASE
    )

    /**
     * Strips Vietnamese diacritics (NFD combining marks) and maps `đ/Đ -> d` for
     * tone-insensitive shortcut/intent matching ONLY. NEVER use on dictation text!
     */
    fun stripVietnameseTones(text: String): String {
        if (text.isEmpty()) return ""
        val nfd = Normalizer.normalize(text, Normalizer.Form.NFD)
        val noMarks = COMBINING_MARKS_RE.replace(nfd, "")
        val folded = noMarks
            .replace('đ', 'd')
            .replace('Đ', 'd')
            .lowercase(Locale.ROOT)
        return MULTI_SPACE.replace(folded, " ").trim()
    }

    private const val MAX_REPEAT = 10

    private val COUNT_WORDS: Map<String, Int> = mapOf(
        "một" to 1,
        "mốt" to 1,
        "one" to 1,
        "once" to 1,
        "hai" to 2,
        "two" to 2,
        "twice" to 2,
        "ba" to 3,
        "three" to 3,
        "bốn" to 4,
        "tư" to 4,
        "four" to 4,
        "năm" to 5,
        "lăm" to 5,
        "five" to 5,
        "sáu" to 6,
        "six" to 6,
        "bảy" to 7,
        "bẩy" to 7,
        "seven" to 7,
        "tám" to 8,
        "eight" to 8,
        "chín" to 9,
        "nine" to 9,
        "mười" to 10,
        "ten" to 10
    )

    private val REPEAT_UNITS: Set<String> = setOf(
        "lần",
        "cái",
        "nhịp",
        "bước",
        "phím",
        "ô",
        "khoảng",
        "time",
        "times",
        "step",
        "steps",
        "x"
    )

    private val PLURAL_TO_SINGULAR: Map<String, String> = mapOf(
        "spaces" to "space",
        "tabs" to "tab",
        "enters" to "enter",
        "newlines" to "newline",
        "new lines" to "new line",
        "backspaces" to "backspace",
        "deletes" to "delete",
        "lefts" to "left",
        "rights" to "right",
        "ups" to "up",
        "downs" to "down"
    )

    private val REPEATABLE_LABELS: Set<String> = setOf(
        "Enter",
        "Shift + Enter",
        "Space",
        "Tab",
        "Shift + Tab",
        "Backspace",
        "Delete",
        "Ctrl + Backspace",
        "Ctrl + Delete",
        "Left",
        "Right",
        "Up",
        "Down",
        "PageUp",
        "PageDown",
        "Ctrl + Z",
        "Ctrl + Y",
        "Esc"
    )

    private val MOD_CTRL = HidConstants.MOD_LEFT_CTRL
    private val MOD_SHIFT = HidConstants.MOD_LEFT_SHIFT
    private val MOD_ALT = HidConstants.MOD_LEFT_ALT
    private val MOD_WIN = HidConstants.MOD_LEFT_GUI
    private val MOD_CTRL_SHIFT: Byte = (MOD_CTRL.toInt() or MOD_SHIFT.toInt()).toByte()
    private val MOD_WIN_SHIFT: Byte = (MOD_WIN.toInt() or MOD_SHIFT.toInt()).toByte()

    private val SAFE_PHRASES: Map<String, HidAgentChord> = mapOf(
        // Win + V (Clipboard history)
        "windows v" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "window v" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "win v" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "windows về" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "uyn vê" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "lịch sử clipboard" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        "clipboard" to HidAgentChord(HidConstants.KEY_V, MOD_WIN, "Win + V"),
        // Ctrl + C / V / X / Z / Y / A / S / F / W / T
        "control c" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "ctrl c" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "căn trôn xê" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "côn trôn xê" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "sao chép" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "copy" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "control v" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "ctrl v" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "căn trôn về" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "côn trôn về" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "dán" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "dán vào" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "paste" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "control x" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "ctrl x" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "cắt" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "cut" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "control z" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "ctrl z" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "hoàn tác" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "undo" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "control y" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "ctrl y" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "làm lại" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "redo" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "control a" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "ctrl a" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "chọn tất cả" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "chọn hết" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "select all" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "control s" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "ctrl s" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "lưu" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "lưu lại" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "save" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "control f" to HidAgentChord(HidConstants.KEY_F, MOD_CTRL, "Ctrl + F"),
        "ctrl f" to HidAgentChord(HidConstants.KEY_F, MOD_CTRL, "Ctrl + F"),
        "tìm kiếm" to HidAgentChord(HidConstants.KEY_F, MOD_CTRL, "Ctrl + F"),
        "control w" to HidAgentChord(HidConstants.KEY_W, MOD_CTRL, "Ctrl + W"),
        "ctrl w" to HidAgentChord(HidConstants.KEY_W, MOD_CTRL, "Ctrl + W"),
        "đóng tab" to HidAgentChord(HidConstants.KEY_W, MOD_CTRL, "Ctrl + W"),
        "đóng tab này" to HidAgentChord(HidConstants.KEY_W, MOD_CTRL, "Ctrl + W"),
        "control t" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL, "Ctrl + T"),
        "ctrl t" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL, "Ctrl + T"),
        "tab mới" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL, "Ctrl + T"),
        "control shift t" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL_SHIFT, "Ctrl + Shift + T"),
        "ctrl shift t" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL_SHIFT, "Ctrl + Shift + T"),
        "mở lại tab vừa đóng" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL_SHIFT, "Ctrl + Shift + T"),
        "khôi phục tab" to HidAgentChord(HidConstants.KEY_T, MOD_CTRL_SHIFT, "Ctrl + Shift + T"),
        // Window & System
        "alt tab" to HidAgentChord(HidConstants.KEY_TAB, MOD_ALT, "Alt + Tab"),
        "an táp" to HidAgentChord(HidConstants.KEY_TAB, MOD_ALT, "Alt + Tab"),
        "chuyển cửa sổ" to HidAgentChord(HidConstants.KEY_TAB, MOD_ALT, "Alt + Tab"),
        "đổi cửa sổ" to HidAgentChord(HidConstants.KEY_TAB, MOD_ALT, "Alt + Tab"),
        "win d" to HidAgentChord(HidConstants.KEY_D, MOD_WIN, "Win + D"),
        "windows d" to HidAgentChord(HidConstants.KEY_D, MOD_WIN, "Win + D"),
        "về màn hình chính" to HidAgentChord(HidConstants.KEY_D, MOD_WIN, "Win + D"),
        "ra desktop" to HidAgentChord(HidConstants.KEY_D, MOD_WIN, "Win + D"),
        "win e" to HidAgentChord(HidConstants.KEY_E, MOD_WIN, "Win + E"),
        "file explorer" to HidAgentChord(HidConstants.KEY_E, MOD_WIN, "Win + E"),
        "win shift s" to HidAgentChord(HidConstants.KEY_S, MOD_WIN_SHIFT, "Win + Shift + S"),
        "chụp màn hình" to HidAgentChord(HidConstants.KEY_S, MOD_WIN_SHIFT, "Win + Shift + S"),
        "tải lại trang" to HidAgentChord(HidConstants.KEY_F5, 0, "F5"),
        "f5" to HidAgentChord(HidConstants.KEY_F5, 0, "F5"),
        "enter" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        "xuống hàng" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        "xuống dòng" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        "xuống dòng mới" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        "new line" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        "newline" to HidAgentChord(HidConstants.KEY_ENTER, 0, "Enter"),
        // Shift + Enter (soft line break without sending)
        "xuống hàng không gửi" to HidAgentChord(HidConstants.KEY_ENTER, MOD_SHIFT, "Shift + Enter"),
        "xuống dòng không gửi" to HidAgentChord(HidConstants.KEY_ENTER, MOD_SHIFT, "Shift + Enter"),
        "xuống dòng mềm" to HidAgentChord(HidConstants.KEY_ENTER, MOD_SHIFT, "Shift + Enter"),
        "shift enter" to HidAgentChord(HidConstants.KEY_ENTER, MOD_SHIFT, "Shift + Enter"),
        "síp enter" to HidAgentChord(HidConstants.KEY_ENTER, MOD_SHIFT, "Shift + Enter"),
        // Space
        "khoảng cách" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "dấu cách" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "cách ra" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "cách" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "phím cách" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "space" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        "spacebar" to HidAgentChord(HidConstants.KEY_SPACE, 0, "Space"),
        // Tab / Shift + Tab
        "thụt lề" to HidAgentChord(HidConstants.KEY_TAB, 0, "Tab"),
        "tab" to HidAgentChord(HidConstants.KEY_TAB, 0, "Tab"),
        "táp" to HidAgentChord(HidConstants.KEY_TAB, 0, "Tab"),
        "phím tab" to HidAgentChord(HidConstants.KEY_TAB, 0, "Tab"),
        "lùi lề" to HidAgentChord(HidConstants.KEY_TAB, MOD_SHIFT, "Shift + Tab"),
        "bỏ thụt lề" to HidAgentChord(HidConstants.KEY_TAB, MOD_SHIFT, "Shift + Tab"),
        "giảm thụt lề" to HidAgentChord(HidConstants.KEY_TAB, MOD_SHIFT, "Shift + Tab"),
        "shift tab" to HidAgentChord(HidConstants.KEY_TAB, MOD_SHIFT, "Shift + Tab"),
        "síp táp" to HidAgentChord(HidConstants.KEY_TAB, MOD_SHIFT, "Shift + Tab"),
        // Backspace / Delete / Word Delete
        "xóa" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xoá" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xóa lùi" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xoá lùi" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xóa ký tự" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xoá ký tự" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "backspace" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "backspace char" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "backspace chars" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "backspace character" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "backspace characters" to HidAgentChord(HidConstants.KEY_BACKSPACE, 0, "Backspace"),
        "xóa phải" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xoá phải" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xóa phải ký tự" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xoá phải ký tự" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xóa ký tự phải" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xoá ký tự phải" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xóa tới" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "delete" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "del" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "delete char" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "delete chars" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "delete character" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "delete characters" to HidAgentChord(HidConstants.KEY_DELETE, 0, "Delete"),
        "xóa từ" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "xoá từ" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "xóa một từ" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "xoá một từ" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "ctrl backspace" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "control backspace" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "delete word" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "delete words" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "backspace word" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "backspace words" to HidAgentChord(HidConstants.KEY_BACKSPACE, MOD_CTRL, "Ctrl + Backspace"),
        "xóa từ phải" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        "xoá từ phải" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        "xóa phải từ" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        "xoá phải từ" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        "ctrl delete" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        "control delete" to HidAgentChord(HidConstants.KEY_DELETE, MOD_CTRL, "Ctrl + Delete"),
        // Navigation (Home / End / PageUp / PageDown / Arrows)
        "đầu dòng" to HidAgentChord(HidConstants.KEY_HOME, 0, "Home"),
        "về đầu dòng" to HidAgentChord(HidConstants.KEY_HOME, 0, "Home"),
        "home" to HidAgentChord(HidConstants.KEY_HOME, 0, "Home"),
        "cuối dòng" to HidAgentChord(HidConstants.KEY_END, 0, "End"),
        "về cuối dòng" to HidAgentChord(HidConstants.KEY_END, 0, "End"),
        "end" to HidAgentChord(HidConstants.KEY_END, 0, "End"),
        "lên trang" to HidAgentChord(HidConstants.KEY_PAGEUP, 0, "PageUp"),
        "trang trước" to HidAgentChord(HidConstants.KEY_PAGEUP, 0, "PageUp"),
        "pageup" to HidAgentChord(HidConstants.KEY_PAGEUP, 0, "PageUp"),
        "page up" to HidAgentChord(HidConstants.KEY_PAGEUP, 0, "PageUp"),
        "xuống trang" to HidAgentChord(HidConstants.KEY_PAGEDOWN, 0, "PageDown"),
        "trang sau" to HidAgentChord(HidConstants.KEY_PAGEDOWN, 0, "PageDown"),
        "pagedown" to HidAgentChord(HidConstants.KEY_PAGEDOWN, 0, "PageDown"),
        "page down" to HidAgentChord(HidConstants.KEY_PAGEDOWN, 0, "PageDown"),
        "trái" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "sang trái" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "qua trái" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "mũi tên trái" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "left" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "left arrow" to HidAgentChord(HidConstants.KEY_LEFT, 0, "Left"),
        "phải" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "sang phải" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "qua phải" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "mũi tên phải" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "right" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "right arrow" to HidAgentChord(HidConstants.KEY_RIGHT, 0, "Right"),
        "lên" to HidAgentChord(HidConstants.KEY_UP, 0, "Up"),
        "đi lên" to HidAgentChord(HidConstants.KEY_UP, 0, "Up"),
        "mũi tên lên" to HidAgentChord(HidConstants.KEY_UP, 0, "Up"),
        "up" to HidAgentChord(HidConstants.KEY_UP, 0, "Up"),
        "up arrow" to HidAgentChord(HidConstants.KEY_UP, 0, "Up"),
        "xuống" to HidAgentChord(HidConstants.KEY_DOWN, 0, "Down"),
        "đi xuống" to HidAgentChord(HidConstants.KEY_DOWN, 0, "Down"),
        "mũi tên xuống" to HidAgentChord(HidConstants.KEY_DOWN, 0, "Down"),
        "down" to HidAgentChord(HidConstants.KEY_DOWN, 0, "Down"),
        "down arrow" to HidAgentChord(HidConstants.KEY_DOWN, 0, "Down"),
        // Input method toggle (Ctrl + Shift)
        "đổi bộ gõ" to HidAgentChord(HidConstants.KEY_NONE, MOD_CTRL_SHIFT, "Ctrl + Shift"),
        "chuyển bộ gõ" to HidAgentChord(HidConstants.KEY_NONE, MOD_CTRL_SHIFT, "Ctrl + Shift"),
        "đổi ngôn ngữ gõ" to HidAgentChord(HidConstants.KEY_NONE, MOD_CTRL_SHIFT, "Ctrl + Shift"),
        "ctrl shift" to HidAgentChord(HidConstants.KEY_NONE, MOD_CTRL_SHIFT, "Ctrl + Shift"),
        "control shift" to HidAgentChord(HidConstants.KEY_NONE, MOD_CTRL_SHIFT, "Ctrl + Shift"),
        "in nghiêng" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "italic" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "ctrl i" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "control i" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "escape" to HidAgentChord(HidConstants.KEY_ESC, 0, "Esc"),
        "thoát" to HidAgentChord(HidConstants.KEY_ESC, 0, "Esc")
    )

    private val TONE_STRIPPED_SYNONYMS: Map<String, HidAgentChord> = mapOf(
        // Undo (Ctrl + Z)
        "hoan tac" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "thu hoi" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "quay lai" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "lui lai" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "bo buoc vua roi" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "undo" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "han du" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "an du" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "un du" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "can cho dat" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "can tron dat" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "can tron det" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "can tron giat" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "can tron z" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "con tron z" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        "ctrl z" to HidAgentChord(HidConstants.KEY_Z, MOD_CTRL, "Ctrl + Z"),
        // Redo (Ctrl + Y)
        "lam lai" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "tien toi" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "khoi phuc thao tac" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "redo" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "ri du" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "can tron i dai" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "can tron oai" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        "ctrl y" to HidAgentChord(HidConstants.KEY_Y, MOD_CTRL, "Ctrl + Y"),
        // Select All (Ctrl + A)
        "chon tat ca" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "chon het" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "chon hat" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "boi den het" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "boi den tat ca" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "to den het" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "can cho a" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "can tron a" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        "ctrl a" to HidAgentChord(HidConstants.KEY_A, MOD_CTRL, "Ctrl + A"),
        // Copy (Ctrl + C)
        "sao chep" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "copy" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "cop" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "cop pi" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "can cho co" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "can tron co" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "can cho xe" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "can tron xe" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        "ctrl c" to HidAgentChord(HidConstants.KEY_C, MOD_CTRL, "Ctrl + C"),
        // Paste (Ctrl + V)
        "dan" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "dan vao" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "dan ra" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "paste" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "can cho ve" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "can tron ve" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "can cho vi" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "can tron vi" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        "ctrl v" to HidAgentChord(HidConstants.KEY_V, MOD_CTRL, "Ctrl + V"),
        // Cut (Ctrl + X)
        "cat" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "cut" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "can cho ich" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "can tron ich" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "can cho it" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        "ctrl x" to HidAgentChord(HidConstants.KEY_X, MOD_CTRL, "Ctrl + X"),
        // Italic (Ctrl + I)
        "in nghieng" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "italic" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "can tron i" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "can cho i" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        "ctrl i" to HidAgentChord(HidConstants.KEY_I, MOD_CTRL, "Ctrl + I"),
        // Save (Ctrl + S)
        "luu" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "luu lai" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "save" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "can tron s" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "can cho et" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S"),
        "ctrl s" to HidAgentChord(HidConstants.KEY_S, MOD_CTRL, "Ctrl + S")
    )

    private val SAFE_PHRASES_TONE_STRIPPED: Map<String, HidAgentChord> by lazy {
        val map = LinkedHashMap<String, HidAgentChord>()
        for ((key, chord) in SAFE_PHRASES) {
            map.putIfAbsent(stripVietnameseTones(key), chord)
        }
        for ((key, chord) in TONE_STRIPPED_SYNONYMS) {
            map[key] = chord
        }
        map
    }

    private val SPOKEN_MODIFIER_RULES: List<Pair<Regex, String>> = listOf(
        // Multi-word modifiers first (longest match priority)
        Regex("(?<![a-z0-9])(?:can\\s+cho|can\\s+tron|can\\s+tren|can\\s+toi|con\\s+tron|con\\s+tro|khon\\s+tro)(?![a-z0-9])") to "ctrl",
        Regex("(?<![a-z0-9])(?:uyn\\s+do|win\\s+do|cua\\s+so|windows|window)(?![a-z0-9])") to "win",
        Regex("(?<![a-z0-9])(?:uyn)(?![a-z0-9])") to "win",
        Regex("(?<![a-z0-9])(?:shift|sip|xip|sep)(?![a-z0-9])") to "shift",
        Regex("(?<![a-z0-9])(?:alt|an|on)(?![a-z0-9])") to "alt"
    )

    private val COUNT_WORDS_TONE_STRIPPED: Map<String, Int> by lazy {
        COUNT_WORDS.entries.associate { (k, v) -> stripVietnameseTones(k) to v }
    }

    private val REPEAT_UNITS_TONE_STRIPPED: Set<String> by lazy {
        REPEAT_UNITS.map { stripVietnameseTones(it) }.toSet()
    }

    private fun normalizeRaw(raw: String): String {
        val nfc = Normalizer.normalize(raw, Normalizer.Form.NFC)
        val stripped = EDGE_PUNCT.replace(nfc.trim().lowercase(VI_LOCALE), "")
        return MULTI_SPACE.replace(stripped, " ").trim()
    }

    private fun stripFillers(norm: String): String {
        var cleaned = norm
        repeat(2) {
            val next = FILLERS.replaceFirst(cleaned, "").trim()
            if (next == cleaned) return@repeat
            cleaned = next
        }
        return cleaned
    }

    private fun stripFillersToneStripped(norm: String): String {
        var cleaned = norm
        repeat(2) {
            val next = FILLERS_TONE_STRIPPED.replaceFirst(cleaned, "").trim()
            if (next == cleaned) return@repeat
            cleaned = next
        }
        return cleaned
    }

    private fun normalizeToneStrippedModifiers(toneStripped: String): String {
        var out = toneStripped
        for ((regex, replacement) in SPOKEN_MODIFIER_RULES) {
            out = regex.replace(out, replacement)
        }
        return MULTI_SPACE.replace(out, " ").trim()
    }

    private fun lookupToneStrippedPhrase(rawNorm: String): HidAgentChord? {
        val toneStripped = stripVietnameseTones(rawNorm)
        if (toneStripped.isEmpty()) return null
        SAFE_PHRASES_TONE_STRIPPED[toneStripped]?.let { return it }

        val fillerStripped = stripFillersToneStripped(toneStripped)
        if (fillerStripped != toneStripped) {
            SAFE_PHRASES_TONE_STRIPPED[fillerStripped]?.let { return it }
        }

        val modNormalized = normalizeToneStrippedModifiers(fillerStripped)
        if (modNormalized != fillerStripped) {
            SAFE_PHRASES_TONE_STRIPPED[modNormalized]?.let { return it }
        }
        return null
    }

    private fun parseCountToken(token: String): Int? {
        COUNT_WORDS[token]?.let { return it }
        COUNT_WORDS_TONE_STRIPPED[stripVietnameseTones(token)]?.let { return it }
        if (token.isNotEmpty() && token.all { it in '0'..'9' }) {
            val parsed = token.toIntOrNull() ?: return null
            if (parsed <= 0) return null
            return parsed.coerceAtMost(MAX_REPEAT)
        }
        return null
    }

    private fun isRepeatUnit(token: String): Boolean {
        return token in REPEAT_UNITS || stripVietnameseTones(token) in REPEAT_UNITS_TONE_STRIPPED
    }

    private fun lookupSinglePhrase(rawNorm: String): HidAgentChord? {
        if (rawNorm.isEmpty()) return null
        SAFE_PHRASES[rawNorm]?.let { return it }
        val stripped = stripFillers(rawNorm)
        SAFE_PHRASES[stripped]?.let { return it }
        return lookupToneStrippedPhrase(rawNorm)
    }

    private fun parseRepeatedCandidate(text: String): List<HidAgentChord>? {
        val tokens = text.split(' ').filter { it.isNotEmpty() }
        if (tokens.size < 2) return null

        // Pattern 1a: "<base> <count> <unit>" (e.g. "cách 3 cái", "trái 4 lần", "thu hồi 2 lần", "tab 2 lần")
        if (tokens.size >= 3 && isRepeatUnit(tokens.last())) {
            val count = parseCountToken(tokens[tokens.lastIndex - 1])
            if (count != null) {
                val base = tokens.subList(0, tokens.lastIndex - 1).joinToString(" ")
                val chord = lookupSinglePhrase(base)
                if (chord != null && chord.label in REPEATABLE_LABELS) {
                    return List(count) { chord }
                }
            }
        }

        // Pattern 1b: "<base> <count>" (e.g. "trái 4", "tab 2", "space 3", "undo twice")
        val trailingCount = parseCountToken(tokens.last())
        if (trailingCount != null) {
            val base = tokens.subList(0, tokens.lastIndex).joinToString(" ")
            val chord = lookupSinglePhrase(base)
            if (chord != null && chord.label in REPEATABLE_LABELS) {
                return List(trailingCount) { chord }
            }
        }

        // Pattern 2: "<prefix> <count> <suffix>" (e.g. "xóa 2 từ", "xóa 3 ký tự", "xuống 2 hàng", "xóa ba ký tự")
        if (tokens.size >= 3) {
            for (idx in 1 until tokens.lastIndex) {
                val count = parseCountToken(tokens[idx]) ?: continue
                val rejoined = buildString {
                    for (j in tokens.indices) {
                        if (j == idx) continue
                        if (isNotEmpty()) append(' ')
                        append(tokens[j])
                    }
                }
                val chord = lookupSinglePhrase(rejoined)
                if (chord != null && chord.label in REPEATABLE_LABELS) {
                    return List(count) { chord }
                }
            }
        }

        // Pattern 3: "<count> <phrase>" (e.g. "2 spaces", "3 tabs", "hai dấu cách")
        val leadingCount = parseCountToken(tokens.first())
        if (leadingCount != null) {
            val restRaw = tokens.subList(1, tokens.size).joinToString(" ")
            val restNorm = PLURAL_TO_SINGULAR[restRaw] ?: restRaw
            val chord = lookupSinglePhrase(restNorm)
            if (chord != null && chord.label in REPEATABLE_LABELS) {
                return List(leadingCount) { chord }
            }
        }

        return null
    }

    private fun lookupClauseChords(raw: String): List<HidAgentChord> {
        val rawNorm = normalizeRaw(raw)
        if (rawNorm.isEmpty()) return emptyList()

        // Preserve exact lookup order: raw exact -> filler-stripped -> tone-stripped
        SAFE_PHRASES[rawNorm]?.let { return listOf(it) }
        val stripped = stripFillers(rawNorm)
        SAFE_PHRASES[stripped]?.let { return listOf(it) }
        lookupToneStrippedPhrase(rawNorm)?.let { return listOf(it) }

        parseRepeatedCandidate(rawNorm)?.let { return it }
        if (stripped != rawNorm) {
            parseRepeatedCandidate(stripped)?.let { return it }
        }
        return emptyList()
    }

    /**
     * Resolves a spoken Agent phrase (or chained clauses) into safe GREEN-tier HID chords.
     * Returns empty list for blocked or unknown phrases.
     */
    fun resolve(rawText: String): List<HidAgentChord> {
        if (rawText.isBlank()) return emptyList()
        if (RED_BLOCK_RE.containsMatchIn(rawText)) return emptyList()
        if (RED_BLOCK_TONE_STRIPPED_RE.containsMatchIn(stripVietnameseTones(rawText))) return emptyList()

        val singleClause = lookupClauseChords(rawText)
        if (singleClause.isNotEmpty()) return singleClause

        val parts = CHAIN_SPLIT.split(rawText.trim()).map { it.trim() }.filter { it.isNotEmpty() }
        if (parts.size <= 1) return emptyList()

        val out = mutableListOf<HidAgentChord>()
        for (part in parts.take(5)) {
            val chords = lookupClauseChords(part)
            if (chords.isEmpty()) return emptyList()
            out.addAll(chords)
        }
        return out
    }

    private fun formatSummary(chords: List<HidAgentChord>): String {
        if (chords.isEmpty()) return ""
        val grouped = mutableListOf<String>()
        var idx = 0
        while (idx < chords.size) {
            val label = chords[idx].label
            var run = 1
            while (idx + run < chords.size && chords[idx + run].label == label) {
                run++
            }
            grouped.add(if (run > 1) "$label ×$run" else label)
            idx += run
        }
        return grouped.joinToString(" → ")
    }

    /**
     * Executes resolved safe HID chords directly on [transport].
     * Returns display summary (e.g. `"Win + V"` or `"Left ×4"`) or `null` if unmatched/blocked.
     */
    suspend fun execute(rawText: String, transport: InputTransport?): String? {
        if (transport == null) return null
        val chords = resolve(rawText)
        if (chords.isEmpty()) return null
        chords.forEachIndexed { idx, chord ->
            ActionDispatcher.execute(
                ActionExecutionPlan.KeyStroke(chord.keyCode, chord.modifiers),
                transport
            )
            if (idx < chords.lastIndex) {
                val next = chords[idx + 1]
                val stepDelayMs = when {
                    chord.modifiers == MOD_ALT && chord.keyCode == HidConstants.KEY_TAB -> 220L
                    chord == next -> 45L
                    else -> 90L
                }
                delay(stepDelayMs)
            }
        }
        return formatSummary(chords)
    }
}
