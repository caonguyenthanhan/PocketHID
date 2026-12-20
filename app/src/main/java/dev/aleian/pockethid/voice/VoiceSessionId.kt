package dev.aleian.pockethid.voice

import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

/**
 * Generates collision-free recording session IDs shared across Android voice
 * lifecycle events (status, audio stream, dictation, and Agent commands).
 */
object VoiceSessionId {
    private val seq = AtomicLong(0L)

    fun next(prefix: String = "and"): String {
        val cleanPrefix = prefix.trim().lowercase().ifBlank { "and" }
        val n = seq.incrementAndGet()
        val rand = UUID.randomUUID().toString().replace("-", "").take(8)
        return "$cleanPrefix-$n-$rand"
    }
}
