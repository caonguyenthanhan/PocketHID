package dev.aleian.pockethid.stats

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

/**
 * Single calendar day bucket of local PocketHID usage & productivity metrics.
 */
data class DailyUsageBucket(
    val date: String,
    val activeSeconds: Long = 0L,
    val connectedSeconds: Long = 0L,
    val voiceSeconds: Long = 0L,
    val utterancesCount: Long = 0L,
    val wordsCount: Long = 0L,
    val commandsCount: Long = 0L
) {
    val estimatedMinutesSaved: Float
        get() = UsageStatsEngine.computeEstimatedMinutesSaved(
            wordsCount = wordsCount,
            commandsCount = commandsCount,
            voiceSeconds = voiceSeconds
        )
}

/**
 * Aggregated usage metrics over a reporting window (Today / Last 7 Days / All-Time).
 */
data class UsageAggregate(
    val activeSeconds: Long = 0L,
    val connectedSeconds: Long = 0L,
    val voiceSeconds: Long = 0L,
    val utterancesCount: Long = 0L,
    val wordsCount: Long = 0L,
    val commandsCount: Long = 0L,
    val estimatedMinutesSaved: Float = 0f
)

data class UsageStatsSnapshot(
    val today: UsageAggregate = UsageAggregate(),
    val last7Days: UsageAggregate = UsageAggregate(),
    val allTime: UsageAggregate = UsageAggregate()
)

/**
 * Pure JVM daily-bucketed usage & ROI tracker with stdlib-only JSON serialization.
 */
class UsageStatsEngine {

    companion object {
        /** Manual typing baseline in words per minute (WPM). */
        const val TYPING_BASELINE_WPM: Float = 40f

        /** Average seconds saved per hands-free voice command. */
        const val SECONDS_SAVED_PER_COMMAND: Float = 1.5f

        private val ISO_DATE = DateTimeFormatter.ISO_LOCAL_DATE

        fun computeEstimatedMinutesSaved(
            wordsCount: Long,
            commandsCount: Long = 0L,
            voiceSeconds: Long = 0L
        ): Float {
            val safeWords = wordsCount.coerceAtLeast(0L)
            val safeCommands = commandsCount.coerceAtLeast(0L)
            val safeVoiceSec = voiceSeconds.coerceAtLeast(0L)

            val manualTypingMin = safeWords.toFloat() / TYPING_BASELINE_WPM
            val voiceSpeakMin = safeVoiceSec.toFloat() / 60f
            val dictationSavedMin = (manualTypingMin - voiceSpeakMin).coerceAtLeast(0f)
            val commandSavedMin = (safeCommands.toFloat() * SECONDS_SAVED_PER_COMMAND) / 60f
            val total = dictationSavedMin + commandSavedMin
            return (total * 10f).roundToInt() / 10f
        }

        fun countWords(text: String): Long {
            val trimmed = text.trim()
            if (trimmed.isEmpty()) return 0L
            return trimmed.split(Regex("\\s+")).count { it.isNotEmpty() }.toLong()
        }

        fun todayIsoDate(): String = LocalDate.now().format(ISO_DATE)
    }

    private val buckets = LinkedHashMap<String, DailyUsageBucket>()

    @Synchronized
    fun recordHeartbeat(
        date: String,
        deltaSeconds: Long,
        isConnected: Boolean
    ) {
        if (date.isBlank() || deltaSeconds <= 0L) return
        val existing = buckets[date] ?: DailyUsageBucket(date = date)
        buckets[date] = existing.copy(
            activeSeconds = existing.activeSeconds + deltaSeconds,
            connectedSeconds = existing.connectedSeconds + if (isConnected) deltaSeconds else 0L
        )
    }

    @Synchronized
    fun recordVoiceUtterance(
        date: String,
        text: String,
        durationSeconds: Long = 0L,
        isCommand: Boolean = false
    ) {
        if (date.isBlank()) return
        val words = if (isCommand) 0L else countWords(text)
        val safeDuration = durationSeconds.coerceAtLeast(0L)
        if (words == 0L && !isCommand && safeDuration == 0L) return

        val existing = buckets[date] ?: DailyUsageBucket(date = date)
        buckets[date] = existing.copy(
            voiceSeconds = existing.voiceSeconds + safeDuration,
            utterancesCount = existing.utterancesCount + if (words > 0L || isCommand) 1L else 0L,
            wordsCount = existing.wordsCount + words,
            commandsCount = existing.commandsCount + if (isCommand) 1L else 0L
        )
    }

    @Synchronized
    fun recordVoiceStreamDuration(
        date: String,
        durationSeconds: Long,
        committed: Boolean
    ) {
        if (date.isBlank()) return
        val safeDuration = durationSeconds.coerceAtLeast(0L)
        if (safeDuration == 0L && !committed) return
        val existing = buckets[date] ?: DailyUsageBucket(date = date)
        buckets[date] = existing.copy(
            voiceSeconds = existing.voiceSeconds + safeDuration,
            utterancesCount = existing.utterancesCount + if (committed) 1L else 0L
        )
    }

    @Synchronized
    fun recordCommand(date: String, count: Long = 1L) {
        if (date.isBlank() || count <= 0L) return
        val existing = buckets[date] ?: DailyUsageBucket(date = date)
        buckets[date] = existing.copy(
            commandsCount = existing.commandsCount + count
        )
    }

    @Synchronized
    fun getBucket(date: String): DailyUsageBucket? = buckets[date]

    @Synchronized
    fun getSnapshot(todayDate: String = todayIsoDate()): UsageStatsSnapshot {
        val todayLocal = runCatching { LocalDate.parse(todayDate, ISO_DATE) }.getOrNull()
        val cutoff7Days = todayLocal?.minusDays(6)

        val todayBucket = buckets[todayDate]
        val todayAgg = aggregate(if (todayBucket != null) listOf(todayBucket) else emptyList())

        val last7Buckets = buckets.values.filter { bucket ->
            if (todayLocal == null || cutoff7Days == null) {
                bucket.date == todayDate
            } else {
                val parsed = runCatching { LocalDate.parse(bucket.date, ISO_DATE) }.getOrNull()
                parsed != null && !parsed.isBefore(cutoff7Days) && !parsed.isAfter(todayLocal)
            }
        }
        val last7Agg = aggregate(last7Buckets)
        val allTimeAgg = aggregate(buckets.values)

        return UsageStatsSnapshot(
            today = todayAgg,
            last7Days = last7Agg,
            allTime = allTimeAgg
        )
    }

    @Synchronized
    fun reset() {
        buckets.clear()
    }

    @Synchronized
    fun toJson(): String {
        val sb = StringBuilder()
        sb.append("{\"version\":1,\"days\":[")
        val sorted = buckets.values.sortedBy { it.date }
        sorted.forEachIndexed { idx, bucket ->
            if (idx > 0) sb.append(',')
            sb.append("{\"date\":\"").append(escapeJson(bucket.date)).append('"')
            sb.append(",\"active_seconds\":").append(bucket.activeSeconds)
            sb.append(",\"connected_seconds\":").append(bucket.connectedSeconds)
            sb.append(",\"voice_seconds\":").append(bucket.voiceSeconds)
            sb.append(",\"utterances_count\":").append(bucket.utterancesCount)
            sb.append(",\"words_count\":").append(bucket.wordsCount)
            sb.append(",\"commands_count\":").append(bucket.commandsCount)
            sb.append('}')
        }
        sb.append("]}")
        return sb.toString()
    }

    @Synchronized
    fun loadFromJson(json: String): Boolean {
        val trimmed = json.trim()
        if (trimmed.isEmpty()) return false
        val daysStart = trimmed.indexOf('[')
        val daysEnd = trimmed.lastIndexOf(']')
        if (daysStart < 0 || daysEnd <= daysStart) return false

        val arrayBody = trimmed.substring(daysStart + 1, daysEnd).trim()
        val parsedBuckets = LinkedHashMap<String, DailyUsageBucket>()
        if (arrayBody.isNotEmpty()) {
            var i = 0
            val n = arrayBody.length
            while (i < n) {
                val objStart = arrayBody.indexOf('{', i)
                if (objStart < 0) break
                val objEnd = arrayBody.indexOf('}', objStart)
                if (objEnd < 0) return false
                val objText = arrayBody.substring(objStart, objEnd + 1)
                val bucket = parseBucketObject(objText) ?: return false
                parsedBuckets[bucket.date] = bucket
                i = objEnd + 1
            }
        }

        buckets.clear()
        buckets.putAll(parsedBuckets)
        return true
    }

    private fun aggregate(items: Collection<DailyUsageBucket>): UsageAggregate {
        var active = 0L
        var connected = 0L
        var voice = 0L
        var utterances = 0L
        var words = 0L
        var commands = 0L
        var minutesSaved = 0f

        for (item in items) {
            active += item.activeSeconds
            connected += item.connectedSeconds
            voice += item.voiceSeconds
            utterances += item.utterancesCount
            words += item.wordsCount
            commands += item.commandsCount
            minutesSaved += item.estimatedMinutesSaved
        }

        return UsageAggregate(
            activeSeconds = active,
            connectedSeconds = connected,
            voiceSeconds = voice,
            utterancesCount = utterances,
            wordsCount = words,
            commandsCount = commands,
            estimatedMinutesSaved = (minutesSaved * 10f).roundToInt() / 10f
        )
    }

    private fun parseBucketObject(objText: String): DailyUsageBucket? {
        val dateMatch = Regex("\"date\"\\s*:\\s*\"([^\"]+)\"").find(objText) ?: return null
        val date = dateMatch.groupValues[1]
        if (date.isBlank()) return null

        fun readLong(key: String): Long {
            val match = Regex("\"$key\"\\s*:\\s*(-?\\d+)").find(objText) ?: return 0L
            return (match.groupValues[1].toLongOrNull() ?: 0L).coerceAtLeast(0L)
        }

        return DailyUsageBucket(
            date = date,
            activeSeconds = readLong("active_seconds"),
            connectedSeconds = readLong("connected_seconds"),
            voiceSeconds = readLong("voice_seconds"),
            utterancesCount = readLong("utterances_count"),
            wordsCount = readLong("words_count"),
            commandsCount = readLong("commands_count")
        )
    }

    private fun escapeJson(value: String): String {
        val sb = StringBuilder(value.length)
        for (ch in value) {
            when (ch) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }
}

/**
 * Local-only Android persistence wrapper for [UsageStatsEngine].
 * Persisted to `filesDir/pockethid_usage_stats.json` and excluded from Android cloud backup.
 */
object UsageStatsStore {

    const val STATS_FILE_NAME: String = "pockethid_usage_stats.json"

    private val engine = UsageStatsEngine()
    private val fileLock = Any()

    @Volatile
    private var storageFile: File? = null

    private val _stats = MutableStateFlow(UsageStatsSnapshot())
    val stats: StateFlow<UsageStatsSnapshot> = _stats.asStateFlow()

    fun init(context: Context) {
        val appContext = context.applicationContext ?: context
        val target = File(appContext.filesDir, STATS_FILE_NAME)
        synchronized(fileLock) {
            if (storageFile?.absolutePath == target.absolutePath) {
                refreshStateFlow()
                return
            }
            storageFile = target
            if (target.isFile) {
                runCatching {
                    engine.loadFromJson(target.readText(Charsets.UTF_8))
                }
            }
            refreshStateFlow()
        }
    }

    fun recordHeartbeat(deltaSeconds: Long, isConnected: Boolean) {
        if (deltaSeconds <= 0L) return
        engine.recordHeartbeat(UsageStatsEngine.todayIsoDate(), deltaSeconds, isConnected)
        persistAndRefresh()
    }

    fun recordVoiceUtterance(
        text: String,
        durationSeconds: Long = 0L,
        isCommand: Boolean = false
    ) {
        engine.recordVoiceUtterance(
            date = UsageStatsEngine.todayIsoDate(),
            text = text,
            durationSeconds = durationSeconds,
            isCommand = isCommand
        )
        persistAndRefresh()
    }

    fun recordVoiceStreamDuration(durationSeconds: Long, committed: Boolean) {
        engine.recordVoiceStreamDuration(
            date = UsageStatsEngine.todayIsoDate(),
            durationSeconds = durationSeconds,
            committed = committed
        )
        persistAndRefresh()
    }

    fun recordCommand(count: Long = 1L) {
        engine.recordCommand(UsageStatsEngine.todayIsoDate(), count)
        persistAndRefresh()
    }

    fun reset() {
        engine.reset()
        synchronized(fileLock) {
            storageFile?.let { file ->
                runCatching {
                    file.writeText(engine.toJson(), Charsets.UTF_8)
                }
            }
            refreshStateFlow()
        }
    }

    fun formatDuration(totalSeconds: Long): String {
        val safe = totalSeconds.coerceAtLeast(0L)
        val hours = safe / 3600L
        val minutes = (safe % 3600L) / 60L
        val seconds = safe % 60L
        return when {
            hours > 0L -> String.format(Locale.US, "%dh %02dm", hours, minutes)
            minutes > 0L -> String.format(Locale.US, "%dm %02ds", minutes, seconds)
            else -> String.format(Locale.US, "%ds", seconds)
        }
    }

    private fun persistAndRefresh() {
        synchronized(fileLock) {
            val json = engine.toJson()
            storageFile?.let { file ->
                runCatching {
                    val tmp = File(file.parentFile, "$STATS_FILE_NAME.tmp")
                    tmp.writeText(json, Charsets.UTF_8)
                    if (!tmp.renameTo(file)) {
                        file.writeText(json, Charsets.UTF_8)
                        tmp.delete()
                    }
                }
            }
            refreshStateFlow()
        }
    }

    private fun refreshStateFlow() {
        _stats.value = engine.getSnapshot(UsageStatsEngine.todayIsoDate())
    }
}
