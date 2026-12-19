package dev.aleian.pockethid.voice

import kotlin.math.abs

/**
 * Pure JVM-testable policy helpers for detecting when the phone microphone is busy
 * (active cellular/VoIP call, system mic mute, or silenced by Android 10+ Concurrent
 * Capture Policy delivering pure digital zeros over [android.media.AudioRecord]).
 */
object MicBusyPolicy {
    // Raw int values matching android.media.AudioManager constants so JVM unit tests run without mocking.
    const val AUDIO_MODE_IN_CALL: Int = 2
    const val AUDIO_MODE_IN_COMMUNICATION: Int = 3

    const val REASON_CALL_ACTIVE: String = "call_active"
    const val REASON_MIC_MUTED: String = "mic_muted"
    const val REASON_SILENCED_BY_OS: String = "silenced_by_os"

    const val DEFAULT_SILENCE_PEAK_THRESHOLD: Int = 2
    const val DEFAULT_CONSECUTIVE_SILENT_CHUNKS: Int = 8 // 8 x 100 ms = 800 ms

    /**
     * Returns a machine-readable busy reason if the device is currently in a call
     * (`MODE_IN_CALL` / `MODE_IN_COMMUNICATION`) or the microphone is muted, else `null`.
     */
    fun detectCallOrMuteReason(audioMode: Int, isMicMuted: Boolean): String? {
        return when {
            audioMode == AUDIO_MODE_IN_CALL || audioMode == AUDIO_MODE_IN_COMMUNICATION ->
                REASON_CALL_ACTIVE
            isMicMuted -> REASON_MIC_MUTED
            else -> null
        }
    }

    /**
     * Returns `true` when every sample in `[0, count)` has absolute amplitude at or below
     * [peakThreshold] (pure digital silence or quantization floor). Empty slices return `false`.
     */
    fun isPcmChunkDigitalSilence(
        samples: ShortArray,
        count: Int = samples.size,
        peakThreshold: Int = DEFAULT_SILENCE_PEAK_THRESHOLD
    ): Boolean {
        val safeCount = count.coerceIn(0, samples.size)
        if (safeCount == 0) return false
        for (i in 0 until safeCount) {
            if (abs(samples[i].toInt()) > peakThreshold) {
                return false
            }
        }
        return true
    }

    /**
     * Tracks consecutive digitally silent PCM chunks and trips once [maxSilentChunks]
     * chunks in a row stay within [peakThreshold]. Any non-silent chunk resets the streak to 0.
     */
    class SilenceStreakTracker(
        val maxSilentChunks: Int = DEFAULT_CONSECUTIVE_SILENT_CHUNKS,
        val peakThreshold: Int = DEFAULT_SILENCE_PEAK_THRESHOLD
    ) {
        init {
            require(maxSilentChunks > 0) { "maxSilentChunks must be positive" }
            require(peakThreshold >= 0) { "peakThreshold must be non-negative" }
        }

        var consecutiveSilentChunks: Int = 0
            private set

        fun observe(samples: ShortArray, count: Int = samples.size): Boolean {
            val safeCount = count.coerceIn(0, samples.size)
            if (safeCount == 0) return false
            return if (isPcmChunkDigitalSilence(samples, safeCount, peakThreshold)) {
                consecutiveSilentChunks++
                consecutiveSilentChunks >= maxSilentChunks
            } else {
                consecutiveSilentChunks = 0
                false
            }
        }

        fun reset() {
            consecutiveSilentChunks = 0
        }
    }
}
