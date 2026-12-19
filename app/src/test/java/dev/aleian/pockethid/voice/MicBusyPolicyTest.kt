package dev.aleian.pockethid.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MicBusyPolicyTest {

    @Test
    fun detectCallOrMuteReasonIdentifiesCallMuteAndNormalModes() {
        assertNull(MicBusyPolicy.detectCallOrMuteReason(audioMode = 0, isMicMuted = false))
        assertNull(MicBusyPolicy.detectCallOrMuteReason(audioMode = 1, isMicMuted = false))
        assertEquals(
            "call_active",
            MicBusyPolicy.detectCallOrMuteReason(
                audioMode = MicBusyPolicy.AUDIO_MODE_IN_CALL,
                isMicMuted = false
            )
        )
        assertEquals(
            "call_active",
            MicBusyPolicy.detectCallOrMuteReason(
                audioMode = MicBusyPolicy.AUDIO_MODE_IN_COMMUNICATION,
                isMicMuted = false
            )
        )
        // Call mode takes precedence when both call and mute are true
        assertEquals(
            "call_active",
            MicBusyPolicy.detectCallOrMuteReason(
                audioMode = MicBusyPolicy.AUDIO_MODE_IN_CALL,
                isMicMuted = true
            )
        )
        assertEquals(
            "mic_muted",
            MicBusyPolicy.detectCallOrMuteReason(audioMode = 0, isMicMuted = true)
        )
    }

    @Test
    fun isPcmChunkDigitalSilenceRespectsThresholdCountAndShortMinValue() {
        assertEquals(2, MicBusyPolicy.DEFAULT_SILENCE_PEAK_THRESHOLD)
        assertEquals(8, MicBusyPolicy.DEFAULT_CONSECUTIVE_SILENT_CHUNKS)

        assertTrue(MicBusyPolicy.isPcmChunkDigitalSilence(ShortArray(1600)))
        assertTrue(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(0, 1, -1, 2, -2))
        )
        assertFalse(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(0, 1, 3, 0))
        )
        assertFalse(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(0, -3, 0))
        )
        // Short.MIN_VALUE (-32768) must not overflow when taking abs
        assertFalse(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(Short.MIN_VALUE))
        )
        assertFalse(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(Short.MAX_VALUE))
        )
        // Respects explicit count slice
        assertTrue(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(0, 1, -2, 500), count = 3)
        )
        assertFalse(
            MicBusyPolicy.isPcmChunkDigitalSilence(shortArrayOf(0, 1, -2, 500), count = 4)
        )
        // Empty slice never falsely trips silence detection
        assertFalse(MicBusyPolicy.isPcmChunkDigitalSilence(ShortArray(0)))
        assertFalse(MicBusyPolicy.isPcmChunkDigitalSilence(ShortArray(16), count = 0))
    }

    @Test
    fun silenceStreakTrackerTripsAfterEightConsecutiveSilentChunksAndResetsOnAudio() {
        val tracker = MicBusyPolicy.SilenceStreakTracker()
        val silent = ShortArray(1600) { if (it % 5 == 0) 2 else -1 }
        val loud = ShortArray(1600).apply { this[42] = 10 }

        repeat(7) { idx ->
            assertFalse("Chunk #${idx + 1} should not trip yet", tracker.observe(silent))
        }
        assertEquals(7, tracker.consecutiveSilentChunks)

        // Audible chunk resets streak completely
        assertFalse(tracker.observe(loud))
        assertEquals(0, tracker.consecutiveSilentChunks)

        // Empty read does not advance streak
        assertFalse(tracker.observe(silent, count = 0))
        assertEquals(0, tracker.consecutiveSilentChunks)

        repeat(7) {
            assertFalse(tracker.observe(silent))
        }
        assertTrue("8th consecutive silent chunk must trip", tracker.observe(silent))
        assertEquals(8, tracker.consecutiveSilentChunks)

        tracker.reset()
        assertEquals(0, tracker.consecutiveSilentChunks)
        assertFalse(tracker.observe(silent))
    }

    @Test(expected = IllegalArgumentException::class)
    fun silenceStreakTrackerRejectsZeroMaxChunks() {
        MicBusyPolicy.SilenceStreakTracker(maxSilentChunks = 0)
    }

    @Test(expected = IllegalArgumentException::class)
    fun silenceStreakTrackerRejectsNegativeThreshold() {
        MicBusyPolicy.SilenceStreakTracker(peakThreshold = -1)
    }
}
