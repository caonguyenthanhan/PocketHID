package dev.aleian.pockethid.mapping

import java.text.Normalizer
import java.util.Locale

/**
 * Pure JVM & Android ICU-safe inline Vietnamese dictation punctuation & newline formatter.
 *
 * Mirrors PocketHID Desktop Companion `voice_commands.py` inline punctuation rules:
 * - Converts spoken structural commands (`xuống hai dòng`, `đoạn mới`, `xuống dòng`,
 *   `xuống hàng`, `gạch đầu dòng`) and punctuation (`dấu phẩy`, `dấu chấm`, `chấm hỏi`,
 *   `chấm than`, `chấm phẩy`, `ba chấm`, `hai chấm`, `mở/đóng ngoặc`, `mở/đóng ngoặc kép`).
 * - Guards short `phẩy`, short `chấm`, and `xuống hàng` against Vietnamese compound words
 *   using explicit token inspection (zero variable-length lookbehinds, 100% safe on Android ICU).
 * - Cleans punctuation spacing and auto-capitalizes after `. `, `! `, `? `, `\n`, and `\n- `.
 */
object VoicePunctuationFormatter {

    private val VI_LOCALE = Locale("vi", "VN")

    private const val WB_START = "(?<![\\p{L}\\p{N}_])"
    private const val WB_END = "(?![\\p{L}\\p{N}_])"

    private const val OPEN_QUOTE_TOKEN = "\uE001"
    private const val CLOSE_QUOTE_TOKEN = "\uE002"
    private const val ELLIPSIS_TOKEN = "\uE003"
    private const val BULLET_TOKEN = "\uE004"

    private fun wordRegex(pattern: String): Regex =
        Regex("$WB_START(?:$pattern)$WB_END", RegexOption.IGNORE_CASE)

    // Ordered longest / most specific first to avoid partial matches
    private val PARAGRAPH_RE = wordRegex("xuống\\s+(?:hai|2)\\s+dòng|đoạn\\s+mới")
    private val NEWLINE_XUONG_DONG_RE = wordRegex("xuống\\s+dòng")
    private val NEWLINE_XUONG_HANG_RE = wordRegex("xuống\\s+hàng")
    private val BULLET_RE = wordRegex("gạch\\s+đầu\\s+dòng")

    private val QUESTION_RE = wordRegex("dấu\\s+chấm\\s+hỏi|hỏi\\s+chấm|chấm\\s+hỏi")
    private val EXCLAMATION_RE = wordRegex("dấu\\s+chấm\\s+than|chấm\\s+than")
    private val SEMICOLON_RE = wordRegex("dấu\\s+chấm\\s+phẩy|chấm\\s+phẩy")
    private val ELLIPSIS_RE = wordRegex("dấu\\s+ba\\s+chấm|ba\\s+chấm")
    private val COLON_RE = wordRegex("dấu\\s+hai\\s+chấm|hai\\s+chấm")

    private val OPEN_DOUBLE_QUOTE_RE = wordRegex("mở\\s+ngoặc\\s+kép")
    private val CLOSE_DOUBLE_QUOTE_RE = wordRegex("đóng\\s+ngoặc\\s+kép")
    private val OPEN_PAREN_RE = wordRegex("mở\\s+ngoặc(?:\\s+đơn)?")
    private val CLOSE_PAREN_RE = wordRegex("đóng\\s+ngoặc(?:\\s+đơn)?")

    private val EXPLICIT_COMMA_RE = wordRegex("dấu\\s+phẩy")
    private val EXPLICIT_PERIOD_RE = wordRegex("dấu\\s+chấm")

    private val SHORT_COMMA_RE = wordRegex("phẩy")
    private val SHORT_PERIOD_RE = wordRegex("chấm")

    private val XUONG_HANG_NEXT_GUARDS = setOf("hóa", "hoá")
    private val PHAY_NEXT_GUARDS = setOf("tay", "nhẹ", "bụi", "bút")
    private val CHAM_PREV_GUARDS = setOf(
        "nước", "muối", "mắm", "tương", "sốt", "xốt",
        "đồ", "món", "bảng", "máy", "cô", "thầy", "khảo"
    )
    private val CHAM_NEXT_GUARDS = setOf(
        "công", "điểm", "bài", "dứt", "hết", "mút",
        "bi", "phá", "tròn", "nhỏ", "thi", "số", "lương", "mực", "sơn", "nét"
    )

    private val HORIZONTAL_SPACES_RE = Regex("[ \\t\\u000B\\u000C]+")
    private val SPACE_BEFORE_PUNCT_RE = Regex("[ \\t]+([,.;:!?)]|$ELLIPSIS_TOKEN|$CLOSE_QUOTE_TOKEN)")
    private val SPACE_AFTER_OPEN_RE = Regex("([(]|$OPEN_QUOTE_TOKEN)[ \\t]+")
    private val SPACE_BEFORE_OPEN_RE = Regex("([\\p{L}\\p{N},.;:!?])([(]|$OPEN_QUOTE_TOKEN)")
    private val SPACE_AFTER_CLOSE_RE = Regex("([)]|$CLOSE_QUOTE_TOKEN)([\\p{L}\\p{N}])")
    private val SPACE_AFTER_PUNCT_RE = Regex("([,.;:!?]|$ELLIPSIS_TOKEN)([\\p{L}])")
    private val SPACE_AROUND_NEWLINE_RE = Regex("[ \\t]*\\n[ \\t]*")

    /**
     * Converts inline spoken punctuation/formatting commands into symbols/newlines,
     * cleans spacing, and auto-capitalizes after `. `, `! `, `? `, `\n`, and `\n- `.
     */
    fun format(rawText: String): String {
        if (rawText.isBlank()) return ""

        var text = Normalizer.normalize(rawText, Normalizer.Form.NFC)
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .trim(' ', '\t', '\u000B', '\u000C')

        // 1. Structural newline & list commands
        text = PARAGRAPH_RE.replace(text, "\n\n")
        text = BULLET_RE.replace(text, "\n$BULLET_TOKEN")
        text = NEWLINE_XUONG_DONG_RE.replace(text, "\n")
        text = replaceGuarded(
            source = text,
            regex = NEWLINE_XUONG_HANG_RE,
            replacement = "\n",
            nextWordGuards = XUONG_HANG_NEXT_GUARDS
        )

        // 2. Multi-word punctuation commands (longest first)
        text = QUESTION_RE.replace(text, "?")
        text = EXCLAMATION_RE.replace(text, "!")
        text = SEMICOLON_RE.replace(text, ";")
        text = ELLIPSIS_RE.replace(text, ELLIPSIS_TOKEN)
        text = COLON_RE.replace(text, ":")

        text = OPEN_DOUBLE_QUOTE_RE.replace(text, OPEN_QUOTE_TOKEN)
        text = CLOSE_DOUBLE_QUOTE_RE.replace(text, CLOSE_QUOTE_TOKEN)
        text = OPEN_PAREN_RE.replace(text, "(")
        text = CLOSE_PAREN_RE.replace(text, ")")

        text = EXPLICIT_COMMA_RE.replace(text, ",")
        text = EXPLICIT_PERIOD_RE.replace(text, ".")

        // 3. Guarded short Vietnamese commands
        text = replaceGuarded(
            source = text,
            regex = SHORT_COMMA_RE,
            replacement = ",",
            nextWordGuards = PHAY_NEXT_GUARDS
        )
        text = replaceGuarded(
            source = text,
            regex = SHORT_PERIOD_RE,
            replacement = ".",
            prevWordGuards = CHAM_PREV_GUARDS,
            nextWordGuards = CHAM_NEXT_GUARDS
        )

        // 4. Clean spacing around newlines, punctuation, quotes, and bullets
        text = HORIZONTAL_SPACES_RE.replace(text, " ")
        text = SPACE_AROUND_NEWLINE_RE.replace(text, "\n")
        text = SPACE_BEFORE_PUNCT_RE.replace(text, "$1")
        text = SPACE_AFTER_OPEN_RE.replace(text, "$1")
        text = SPACE_BEFORE_OPEN_RE.replace(text, "$1 $2")
        text = SPACE_AFTER_CLOSE_RE.replace(text, "$1 $2")
        text = SPACE_AFTER_PUNCT_RE.replace(text, "$1 $2")

        // Restore sentinel tokens
        text = text
            .replace(Regex("$BULLET_TOKEN[ \\t]*"), "- ")
            .replace(ELLIPSIS_TOKEN, "...")
            .replace(OPEN_QUOTE_TOKEN, "\"")
            .replace(CLOSE_QUOTE_TOKEN, "\"")

        // Trim stray leading/trailing horizontal spaces while preserving intentional newlines
        text = text.trim(' ', '\t')

        // 5. Auto-capitalize after ". ", "! ", "? ", "\n", and "\n- "
        return autoCapitalizeAfterBoundaries(text)
    }

    private fun replaceGuarded(
        source: String,
        regex: Regex,
        replacement: String,
        prevWordGuards: Set<String> = emptySet(),
        nextWordGuards: Set<String> = emptySet()
    ): String {
        return regex.replace(source) { match ->
            val prevWord = if (prevWordGuards.isNotEmpty()) extractPreviousWord(source, match.range.first) else null
            val nextWord = if (nextWordGuards.isNotEmpty()) extractNextWord(source, match.range.last + 1) else null
            if ((prevWord != null && prevWord in prevWordGuards) ||
                (nextWord != null && nextWord in nextWordGuards)
            ) {
                match.value
            } else {
                replacement
            }
        }
    }

    private fun extractPreviousWord(text: String, beforeIndex: Int): String? {
        var i = beforeIndex - 1
        while (i >= 0 && (text[i] == ' ' || text[i] == '\t')) i--
        if (i < 0 || !isWordChar(text[i])) return null
        val end = i + 1
        while (i >= 0 && isWordChar(text[i])) i--
        return text.substring(i + 1, end).lowercase(VI_LOCALE)
    }

    private fun extractNextWord(text: String, fromIndex: Int): String? {
        var i = fromIndex
        val n = text.length
        while (i < n && (text[i] == ' ' || text[i] == '\t')) i++
        if (i >= n || !isWordChar(text[i])) return null
        val start = i
        while (i < n && isWordChar(text[i])) i++
        return text.substring(start, i).lowercase(VI_LOCALE)
    }

    private fun isWordChar(ch: Char): Boolean = ch.isLetterOrDigit() || ch == '_'

    private fun autoCapitalizeAfterBoundaries(input: String): String {
        if (input.isEmpty()) return input
        val sb = StringBuilder(input.length)
        var capitalizeNext = false
        var i = 0
        val n = input.length

        while (i < n) {
            val ch = input[i]
            if (capitalizeNext && ch.isLetter()) {
                sb.append(ch.toString().uppercase(VI_LOCALE))
                capitalizeNext = false
                i++
                continue
            }

            sb.append(ch)
            when {
                ch == '\n' -> {
                    capitalizeNext = true
                }
                capitalizeNext && (ch == ' ' || ch == '\t' || ch == '-' || ch == '"' || ch == '(') -> {
                    // Keep capitalizeNext armed across bullet "- ", quotes, or spaces after newline/sentence-end
                }
                ch == '.' || ch == '!' || ch == '?' -> {
                    val isEllipsisMid = ch == '.' && (
                        (i > 0 && input[i - 1] == '.') ||
                            (i + 1 < n && input[i + 1] == '.')
                        )
                    if (!isEllipsisMid && i + 1 < n && input[i + 1] == ' ') {
                        capitalizeNext = true
                    } else {
                        capitalizeNext = false
                    }
                }
                else -> {
                    capitalizeNext = false
                }
            }
            i++
        }

        return sb.toString()
    }
}
