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
    private val EDGE_PUNCT = Regex("^[\\s.,!?;:…\"'()\\[\\]{}\\-–—]+|[\\s.,!?;:…\"'()\\[\\]{}\\-–—]+$")
    private val MULTI_SPACE = Regex("\\s+")
    private val FILLERS = Regex(
        "^(?:hãy|làm\\s+ơn|giúp\\s+tôi|giúp\\s+mình|vui\\s+lòng|bấm\\s+tổ\\s+hợp\\s+phím|" +
            "bấm\\s+phím|nhấn\\s+phím|bấm|nhấn|mở\\s+phím|mở|please|press|hit|open)\\s+",
        RegexOption.IGNORE_CASE
    )
    private val CHAIN_SPLIT = Regex(
        "\\s+(?:xong\\s+rồi|sau\\s+đó|tiếp\\s+theo|rồi|and\\s+then|then)\\s+",
        RegexOption.IGNORE_CASE
    )
    private val RED_BLOCK_RE = Regex(
        "(?<![\\p{L}\\p{N}_])(?:tắt\\s+máy|shutdown|khởi\\s+động\\s+lại|restart|reboot|format|powershell|regedit|alt\\s*f4|đóng\\s+ứng\\s+dụng|khóa\\s+máy|xóa\\s+vĩnh\\s+viễn)(?![\\p{L}\\p{N}_])",
        RegexOption.IGNORE_CASE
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
        "escape" to HidAgentChord(HidConstants.KEY_ESC, 0, "Esc"),
        "thoát" to HidAgentChord(HidConstants.KEY_ESC, 0, "Esc")
    )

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

    private fun lookupClause(raw: String): HidAgentChord? {
        val norm = normalizeRaw(raw)
        if (norm.isEmpty()) return null
        SAFE_PHRASES[norm]?.let { return it }
        val stripped = stripFillers(norm)
        return SAFE_PHRASES[stripped]
    }

    /**
     * Resolves a spoken Agent phrase (or chained clauses) into safe GREEN-tier HID chords.
     * Returns empty list for blocked or unknown phrases.
     */
    fun resolve(rawText: String): List<HidAgentChord> {
        if (rawText.isBlank()) return emptyList()
        if (RED_BLOCK_RE.containsMatchIn(rawText)) return emptyList()

        lookupClause(rawText)?.let { return listOf(it) }

        val parts = CHAIN_SPLIT.split(rawText.trim()).map { it.trim() }.filter { it.isNotEmpty() }
        if (parts.size <= 1) return emptyList()

        val out = mutableListOf<HidAgentChord>()
        for (part in parts.take(5)) {
            val chord = lookupClause(part) ?: return emptyList()
            out.add(chord)
        }
        return out
    }

    /**
     * Executes resolved safe HID chords directly on [transport].
     * Returns display summary (e.g. `"Win + V"`) or `null` if unmatched/blocked.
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
                delay(if (chord.modifiers == MOD_ALT && chord.keyCode == HidConstants.KEY_TAB) 220L else 90L)
            }
        }
        return chords.joinToString(" → ") { it.label }
    }
}
