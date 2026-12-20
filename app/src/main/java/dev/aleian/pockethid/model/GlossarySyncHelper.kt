package dev.aleian.pockethid.model

import java.text.Normalizer
import java.util.Locale
import java.util.regex.Matcher
import java.util.regex.Pattern

data class GlossarySyncPayload(
    val glossaryEnabled: Boolean = true,
    val domainContextEnabled: Boolean = true,
    val userKeywords: List<String> = emptyList(),
    val userAliases: Map<String, String> = emptyMap(),
    val updatedAt: Long = 0L,
    val migrationVersion: Int = GlossarySyncHelper.CURRENT_GLOSSARY_MIGRATION_VERSION
)

/**
 * Pure Kotlin personal glossary & domain-context helper and Last-Write-Wins sync codec.
 * Zero Android framework dependencies so JVM unit tests run reliably without Robolectric.
 */
object GlossarySyncHelper {

    const val MAX_KEYWORDS: Int = 80
    const val MAX_ALIASES: Int = 150
    const val CMD_SYNC_GLOSSARY: String = "sync_glossary"
    const val CURRENT_GLOSSARY_MIGRATION_VERSION: Int = 1

    /** Exact deprecated built-in alias pairs stripped from un-migrated peers/payloads. */
    val DEPRECATED_DEFAULT_ALIASES: Map<String, String> = mapOf(
        "áp" to "app",
        "asen" to "Agent",
        "asian" to "Agent",
        "cái lốc" to "cái log",
        "like option" to "Live Caption"
    )

    fun stripDeprecatedDefaultAliases(aliases: Map<String, String>): Map<String, String> {
        val cleaned = LinkedHashMap<String, String>()
        for ((rawK, rawV) in aliases) {
            val k = Normalizer.normalize(rawK.trim(), Normalizer.Form.NFC).lowercase(Locale.ROOT)
            val v = Normalizer.normalize(rawV.trim(), Normalizer.Form.NFC)
            if (DEPRECATED_DEFAULT_ALIASES[k] == v) continue
            cleaned[rawK] = rawV
        }
        return cleaned
    }

    private val KEYWORD_SPLIT_RE = Regex("[,\\r\\n]+")
    private val LINE_SPLIT_RE = Regex("\\r?\\n")

    fun parseKeywords(raw: String): List<String> {
        if (raw.isBlank()) return emptyList()
        val seen = HashSet<String>()
        val result = ArrayList<String>()
        for (part in KEYWORD_SPLIT_RE.split(raw)) {
            val cleaned = Normalizer.normalize(part.trim(), Normalizer.Form.NFC)
            if (cleaned.isEmpty()) continue
            val dedupKey = cleaned.lowercase(Locale.ROOT)
            if (seen.add(dedupKey)) {
                result.add(cleaned)
                if (result.size >= MAX_KEYWORDS) break
            }
        }
        return result
    }

    fun formatKeywords(keywords: List<String>): String {
        return keywords
            .asSequence()
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .take(MAX_KEYWORDS)
            .joinToString(", ")
    }

    fun parseAliases(raw: String): Map<String, String> {
        if (raw.isBlank()) return emptyMap()
        val result = LinkedHashMap<String, String>()
        for (line in LINE_SPLIT_RE.split(raw)) {
            val trimmedLine = line.trim()
            if (trimmedLine.isEmpty()) continue
            val sepIdx = trimmedLine.indexOf('=')
            if (sepIdx <= 0 || sepIdx >= trimmedLine.lastIndex) continue
            val wrong = Normalizer.normalize(
                trimmedLine.substring(0, sepIdx).trim(),
                Normalizer.Form.NFC
            ).lowercase(Locale.ROOT)
            val right = Normalizer.normalize(
                trimmedLine.substring(sepIdx + 1).trim(),
                Normalizer.Form.NFC
            )
            if (wrong.isEmpty() || right.isEmpty()) continue
            if (!result.containsKey(wrong) && result.size >= MAX_ALIASES) continue
            result[wrong] = right
        }
        return result
    }

    fun formatAliases(aliases: Map<String, String>): String {
        return aliases.entries
            .asSequence()
            .filter { (k, v) -> k.isNotBlank() && v.isNotBlank() }
            .take(MAX_ALIASES)
            .joinToString("\n") { (k, v) -> "${k.trim()} = ${v.trim()}" }
    }

    fun sanitizePayload(payload: GlossarySyncPayload): GlossarySyncPayload {
        val seen = HashSet<String>()
        val cleanKeywords = ArrayList<String>(payload.userKeywords.size.coerceAtMost(MAX_KEYWORDS))
        for (kw in payload.userKeywords) {
            val cleaned = Normalizer.normalize(kw.trim(), Normalizer.Form.NFC)
            if (cleaned.isEmpty()) continue
            if (seen.add(cleaned.lowercase(Locale.ROOT))) {
                cleanKeywords.add(cleaned)
                if (cleanKeywords.size >= MAX_KEYWORDS) break
            }
        }

        val cleanAliases = LinkedHashMap<String, String>()
        for ((rawWrong, rawRight) in payload.userAliases) {
            val wrong = Normalizer.normalize(rawWrong.trim(), Normalizer.Form.NFC).lowercase(Locale.ROOT)
            val right = Normalizer.normalize(rawRight.trim(), Normalizer.Form.NFC)
            if (wrong.isEmpty() || right.isEmpty()) continue
            if (!cleanAliases.containsKey(wrong) && cleanAliases.size >= MAX_ALIASES) continue
            cleanAliases[wrong] = right
        }

        return GlossarySyncPayload(
            glossaryEnabled = payload.glossaryEnabled,
            domainContextEnabled = payload.domainContextEnabled,
            userKeywords = cleanKeywords,
            userAliases = cleanAliases,
            updatedAt = payload.updatedAt.coerceAtLeast(0L),
            migrationVersion = payload.migrationVersion.coerceAtLeast(0)
        )
    }

    fun fromSettings(settings: AppSettings): GlossarySyncPayload {
        val migVer = settings.glossaryMigrationVersion.coerceAtLeast(0)
        val parsedAliases = parseAliases(settings.glossaryAliases)
        val effectiveAliases = if (migVer < CURRENT_GLOSSARY_MIGRATION_VERSION) {
            stripDeprecatedDefaultAliases(parsedAliases)
        } else {
            parsedAliases
        }
        return GlossarySyncPayload(
            glossaryEnabled = settings.glossaryEnabled,
            domainContextEnabled = settings.domainContextEnabled,
            userKeywords = parseKeywords(settings.glossaryKeywords),
            userAliases = effectiveAliases,
            updatedAt = settings.glossaryUpdatedAtSec.coerceAtLeast(0L),
            migrationVersion = migVer
        )
    }

    fun applyToSettings(settings: AppSettings, payload: GlossarySyncPayload): AppSettings {
        val clean = sanitizePayload(payload)
        return settings.copy(
            glossaryEnabled = clean.glossaryEnabled,
            domainContextEnabled = clean.domainContextEnabled,
            glossaryKeywords = formatKeywords(clean.userKeywords),
            glossaryAliases = formatAliases(clean.userAliases),
            glossaryUpdatedAtSec = clean.updatedAt,
            glossaryMigrationVersion = clean.migrationVersion.coerceAtLeast(settings.glossaryMigrationVersion)
        )
    }

    /**
     * Deterministic Last-Write-Wins conflict resolution across 1 Phone <-> Multiple PCs.
     * Newer `updatedAt` epoch second always wins; ties keep [local].
     */
    fun resolveLastWriteWins(
        local: GlossarySyncPayload,
        incoming: GlossarySyncPayload
    ): GlossarySyncPayload {
        return if (
            incoming.updatedAt > local.updatedAt ||
            (incoming.updatedAt == local.updatedAt && incoming.migrationVersion > local.migrationVersion)
        ) {
            incoming
        } else {
            local
        }
    }

    /**
     * Applies user alias replacements with Unicode word boundaries (longest-first).
     * Never alters text when [enabled] is false or [aliases] is empty.
     */
    fun applyAliases(
        text: String,
        aliases: Map<String, String>,
        enabled: Boolean = true
    ): String {
        if (!enabled || text.isBlank() || aliases.isEmpty()) return text
        var result = Normalizer.normalize(text, Normalizer.Form.NFC)
        val sortedEntries = aliases.entries
            .mapNotNull { (k, v) ->
                val wrong = Normalizer.normalize(k.trim(), Normalizer.Form.NFC)
                val right = Normalizer.normalize(v.trim(), Normalizer.Form.NFC)
                if (wrong.isEmpty() || right.isEmpty()) null else wrong to right
            }
            .sortedByDescending { it.first.length }

        for ((wrong, right) in sortedEntries) {
            val pattern = Pattern.compile(
                "(?<![\\p{L}\\p{N}_])${Pattern.quote(wrong)}(?![\\p{L}\\p{N}_])",
                Pattern.CASE_INSENSITIVE or Pattern.UNICODE_CASE
            )
            result = pattern.matcher(result).replaceAll(Matcher.quoteReplacement(right))
        }
        return result
    }

    fun buildJsonPayload(payload: GlossarySyncPayload): String {
        val clean = sanitizePayload(payload)
        val sb = StringBuilder(256)
        sb.append("{\"cmd\":\"")
        sb.append(CMD_SYNC_GLOSSARY)
        sb.append("\",\"glossary_enabled\":")
        sb.append(clean.glossaryEnabled)
        sb.append(",\"domain_context_enabled\":")
        sb.append(clean.domainContextEnabled)
        sb.append(",\"user_keywords\":[")
        clean.userKeywords.forEachIndexed { idx, kw ->
            if (idx > 0) sb.append(',')
            appendJsonString(sb, kw)
        }
        sb.append("],\"user_aliases\":{")
        var aliasIdx = 0
        for ((wrong, right) in clean.userAliases) {
            if (aliasIdx > 0) sb.append(',')
            appendJsonString(sb, wrong)
            sb.append(':')
            appendJsonString(sb, right)
            aliasIdx++
        }
        sb.append("},\"updated_at\":")
        sb.append(clean.updatedAt)
        sb.append(",\"migration_version\":")
        sb.append(clean.migrationVersion)
        sb.append('}')
        return sb.toString()
    }

    fun buildSyncFrame(payload: GlossarySyncPayload): String {
        return buildJsonPayload(payload) + "\n"
    }

    /**
     * Parses a `sync_glossary` JSON frame or HTTP response into a [GlossarySyncPayload].
     * When [requireCmd] is `true`, only frames with `"cmd":"sync_glossary"` are accepted.
     */
    fun parseSyncFrame(json: String, requireCmd: Boolean = true): GlossarySyncPayload? {
        val trimmed = json.trim()
        if (trimmed.isEmpty()) return null
        val rootObj = parseGlossaryJsonObject(trimmed) ?: return null
        // Unwrap Desktop POST /glossary response envelope: {"ok":true,"action":"...","glossary":{...}}
        @Suppress("UNCHECKED_CAST")
        val nestedGlossary = rootObj["glossary"] as? Map<String, Any?>
        val obj = if (!requireCmd && nestedGlossary != null) nestedGlossary else rootObj

        val cmdValue = obj["cmd"]
        if (requireCmd) {
            val cmdStr = (cmdValue as? String)?.trim()?.lowercase(Locale.ROOT) ?: return null
            if (cmdStr != CMD_SYNC_GLOSSARY) return null
        } else if (cmdValue != null) {
            val cmdStr = (cmdValue as? String)?.trim()?.lowercase(Locale.ROOT) ?: return null
            if (cmdStr != CMD_SYNC_GLOSSARY) return null
        }

        val hasGlossaryField = obj.containsKey("glossary_enabled") ||
            obj.containsKey("domain_context_enabled") ||
            obj.containsKey("user_keywords") ||
            obj.containsKey("user_aliases") ||
            obj.containsKey("updated_at")
        if (!hasGlossaryField) return null

        val glossaryEnabled = (obj["glossary_enabled"] as? Boolean) ?: true
        val domainContextEnabled = (obj["domain_context_enabled"] as? Boolean) ?: true
        val updatedAt = (obj["updated_at"] as? Number)?.toLong()?.coerceAtLeast(0L) ?: 0L
        val migrationVersion = (obj["migration_version"] as? Number)?.toInt()?.coerceAtLeast(0) ?: 0

        @Suppress("UNCHECKED_CAST")
        val keywords = (obj["user_keywords"] as? List<String>) ?: emptyList()

        @Suppress("UNCHECKED_CAST")
        val rawAliases = (obj["user_aliases"] as? Map<String, String>) ?: emptyMap()
        val aliases = if (migrationVersion < CURRENT_GLOSSARY_MIGRATION_VERSION) {
            stripDeprecatedDefaultAliases(rawAliases)
        } else {
            rawAliases
        }

        return sanitizePayload(
            GlossarySyncPayload(
                glossaryEnabled = glossaryEnabled,
                domainContextEnabled = domainContextEnabled,
                userKeywords = keywords,
                userAliases = aliases,
                updatedAt = updatedAt,
                migrationVersion = migrationVersion.coerceAtLeast(CURRENT_GLOSSARY_MIGRATION_VERSION)
            )
        )
    }

    private fun appendJsonString(sb: StringBuilder, value: String) {
        sb.append('"')
        for (ch in value) {
            when (ch) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\b' -> sb.append("\\b")
                '\u000C' -> sb.append("\\f")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> {
                    if (ch.code < 0x20) {
                        sb.append(String.format(Locale.ROOT, "\\u%04x", ch.code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
        }
        sb.append('"')
    }

    private fun parseGlossaryJsonObject(json: String): Map<String, Any?>? {
        val n = json.length
        var i = 0

        fun skipWs() {
            while (i < n && json[i] <= ' ') i++
        }

        fun parseString(): String? {
            if (i >= n || json[i] != '"') return null
            i++
            val sb = StringBuilder()
            while (i < n) {
                val ch = json[i++]
                when {
                    ch == '"' -> return sb.toString()
                    ch == '\\' -> {
                        if (i >= n) return null
                        when (val esc = json[i++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (i + 4 > n) return null
                                val hex = json.substring(i, i + 4)
                                val codePoint = hex.toIntOrNull(16) ?: return null
                                sb.append(codePoint.toChar())
                                i += 4
                            }
                            else -> return null
                        }
                    }
                    ch.code < 0x20 -> return null
                    else -> sb.append(ch)
                }
            }
            return null
        }

        fun skipNested(openChar: Char, closeChar: Char): Boolean {
            if (i >= n || json[i] != openChar) return false
            var depth = 0
            while (i < n) {
                when (json[i]) {
                    '"' -> if (parseString() == null) return false
                    openChar -> {
                        depth++
                        i++
                    }
                    closeChar -> {
                        depth--
                        i++
                        if (depth == 0) return true
                    }
                    else -> i++
                }
            }
            return false
        }

        fun parseStringArray(): List<String>? {
            if (i >= n || json[i] != '[') return null
            i++
            skipWs()
            val out = ArrayList<String>()
            if (i < n && json[i] == ']') {
                i++
                return out
            }
            while (i < n) {
                skipWs()
                if (i >= n) return null
                if (json[i] == '"') {
                    val str = parseString() ?: return null
                    out.add(str)
                } else {
                    return null
                }
                skipWs()
                if (i >= n) return null
                when (json[i]) {
                    ',' -> i++
                    ']' -> {
                        i++
                        return out
                    }
                    else -> return null
                }
            }
            return null
        }

        fun parseStringMap(): Map<String, String>? {
            if (i >= n || json[i] != '{') return null
            i++
            skipWs()
            val out = LinkedHashMap<String, String>()
            if (i < n && json[i] == '}') {
                i++
                return out
            }
            while (i < n) {
                skipWs()
                val k = parseString() ?: return null
                skipWs()
                if (i >= n || json[i] != ':') return null
                i++
                skipWs()
                val v = parseString() ?: return null
                out[k] = v
                skipWs()
                if (i >= n) return null
                when (json[i]) {
                    ',' -> i++
                    '}' -> {
                        i++
                        return out
                    }
                    else -> return null
                }
            }
            return null
        }

        skipWs()
        if (i >= n || json[i] != '{') return null
        i++
        skipWs()

        val result = LinkedHashMap<String, Any?>()
        if (i < n && json[i] == '}') {
            i++
            skipWs()
            return if (i == n) result else null
        }

        while (i < n) {
            skipWs()
            val key = parseString() ?: return null
            skipWs()
            if (i >= n || json[i] != ':') return null
            i++
            skipWs()
            if (i >= n) return null

            val value: Any? = when {
                key == "user_keywords" && json[i] == '[' -> parseStringArray() ?: return null
                key == "user_aliases" && json[i] == '{' -> parseStringMap() ?: return null
                key == "glossary" && json[i] == '{' -> {
                    val nestedStart = i
                    if (!skipNested('{', '}')) return null
                    parseGlossaryJsonObject(json.substring(nestedStart, i)) ?: return null
                }
                json[i] == '"' -> parseString() ?: return null
                json[i] == '{' -> {
                    if (!skipNested('{', '}')) return null
                    null
                }
                json[i] == '[' -> {
                    if (!skipNested('[', ']')) return null
                    null
                }
                json[i] == 't' -> {
                    if (!json.startsWith("true", i)) return null
                    i += 4
                    true
                }
                json[i] == 'f' -> {
                    if (!json.startsWith("false", i)) return null
                    i += 5
                    false
                }
                json[i] == 'n' -> {
                    if (!json.startsWith("null", i)) return null
                    i += 4
                    null
                }
                json[i] == '-' || json[i] in '0'..'9' -> {
                    val start = i
                    if (json[i] == '-') i++
                    while (i < n && json[i] in '0'..'9') i++
                    var isFloat = false
                    if (i < n && json[i] == '.') {
                        isFloat = true
                        i++
                        while (i < n && json[i] in '0'..'9') i++
                    }
                    if (i < n && (json[i] == 'e' || json[i] == 'E')) {
                        isFloat = true
                        i++
                        if (i < n && (json[i] == '+' || json[i] == '-')) i++
                        while (i < n && json[i] in '0'..'9') i++
                    }
                    val numStr = json.substring(start, i)
                    if (isFloat) {
                        numStr.toDoubleOrNull() ?: return null
                    } else {
                        numStr.toLongOrNull() ?: return null
                    }
                }
                else -> return null
            }

            result[key] = value
            skipWs()
            if (i >= n) return null
            when (json[i]) {
                ',' -> i++
                '}' -> {
                    i++
                    skipWs()
                    return if (i == n) result else null
                }
                else -> return null
            }
        }
        return null
    }
}
