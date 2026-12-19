package dev.aleian.pockethid.stats

import dev.aleian.pockethid.time.MonotonicClock
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UsageStatsStoreTest {

    private class FakeClock(var nowMs: Long = 0L) : MonotonicClock {
        override fun elapsedRealtimeMs(): Long = nowMs
    }

    @Test
    fun `BatteryDrainEstimator returns null under 2 min or while charging and measures real drain after`() {
        val clock = FakeClock(10_000L)
        val estimator = BatteryDrainEstimator(clock = clock)

        // First sample sets anchor -> null
        assertNull(estimator.recordSample(batteryPct = 85, charging = false))

        // After 60 seconds (< 120s minimum window) -> still null (never fabricated!)
        clock.nowMs += 60_000L
        assertNull(estimator.recordSample(batteryPct = 84, charging = false))

        // After 30 minutes total (1,800,000 ms), dropped 3% -> 6.0 %/hr
        clock.nowMs += 1_740_000L
        val rate = estimator.recordSample(batteryPct = 82, charging = false)
        assertNotNull(rate)
        assertEquals(6.0f, rate!!, 0.1f)

        // Plugging in charger resets anchor and returns null
        clock.nowMs += 60_000L
        assertNull(estimator.recordSample(batteryPct = 83, charging = true))
    }

    @Test
    fun `UsageStatsEngine computes daily buckets, ROI minutes saved, and JSON round-trip`() {
        val engine = UsageStatsEngine()
        engine.recordHeartbeat("2026-12-19", deltaSeconds = 300L, isConnected = true)
        engine.recordVoiceUtterance(
            date = "2026-12-19",
            text = (1..80).joinToString(" ") { "tu$it" }, // 80 words -> 2.0 min manual typing
            durationSeconds = 30L, // 0.5 min voice -> 1.5 min saved
            isCommand = false
        )
        engine.recordVoiceUtterance(
            date = "2026-12-18",
            text = "một hai ba bốn",
            durationSeconds = 3L,
            isCommand = false
        )

        val snap = engine.getSnapshot(todayDate = "2026-12-19")
        assertEquals(80L, snap.today.wordsCount)
        assertEquals(300L, snap.today.connectedSeconds)
        assertEquals(1.5f, snap.today.estimatedMinutesSaved, 0.1f)
        assertEquals(84L, snap.last7Days.wordsCount)
        assertEquals(84L, snap.allTime.wordsCount)

        // JSON persistence round-trip
        val json = engine.toJson()
        val restored = UsageStatsEngine()
        assertTrue(restored.loadFromJson(json))
        assertEquals(84L, restored.getSnapshot("2026-12-19").allTime.wordsCount)

        restored.reset()
        assertEquals(0L, restored.getSnapshot("2026-12-19").allTime.wordsCount)
    }
}
