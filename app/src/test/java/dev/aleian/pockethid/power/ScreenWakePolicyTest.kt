package dev.aleian.pockethid.power

import dev.aleian.pockethid.model.AppSettings
import dev.aleian.pockethid.time.MonotonicClock
import dev.aleian.pockethid.time.SystemMonotonicClock
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tests the screen wakefulness and monotonic inactivity timeout policy calculations.
 */
class ScreenWakePolicyTest {

    @Test
    fun testDefaultAppSettingsScreenBehavior() {
        val settings = AppSettings()
        // Default must allow screen to sleep
        assertFalse(settings.keepScreenAwake)
        // Default timeout must be 10 minutes
        assertEquals(10, settings.screenSleepTimeoutMinutes)
    }

    @Test
    fun testScreenPolicyInactivityLogic() {
        val settings = AppSettings(
            keepScreenAwake = false,
            screenSleepTimeoutMinutes = 10
        )
        val timeoutMs = settings.screenSleepTimeoutMinutes * 60 * 1000L
        assertEquals(600_000L, timeoutMs)

        val lastInteraction = 1_000L
        val activeTime = lastInteraction + 5 * 60 * 1000L // 5 mins elapsed
        assertTrue(
            "Under 10 minutes should keep screen on during active use",
            ScreenWakeManager.shouldKeepScreenOn(activeTime, lastInteraction, settings)
        )

        val idleTime = lastInteraction + 11 * 60 * 1000L // 11 mins elapsed
        assertFalse(
            "Over 10 minutes should allow screen to naturally sleep",
            ScreenWakeManager.shouldKeepScreenOn(idleTime, lastInteraction, settings)
        )
    }

    @Test
    fun testKeepScreenAwakeOverridesTimeout() {
        val settings = AppSettings(
            keepScreenAwake = true,
            screenSleepTimeoutMinutes = 10
        )
        // When keepScreenAwake is true, timeout is ignored and screen stays awake while app is open
        assertTrue(
            ScreenWakeManager.shouldKeepScreenOn(
                nowElapsedMs = 1_000L + 24L * 60 * 60 * 1000L,
                lastInteractionElapsedMs = 1_000L,
                settings = settings
            )
        )
    }

    @Test
    fun testMonotonicTrackerEvaluatesElapsedTimeDeterministically() {
        var fakeElapsedMs = 10_000L
        val fakeClock = MonotonicClock { fakeElapsedMs }
        val tracker = ScreenWakeInactivityTracker(fakeClock)
        val settings = AppSettings(keepScreenAwake = false, screenSleepTimeoutMinutes = 10)

        // Immediately after creation: 10 minutes remaining
        assertTrue(tracker.shouldKeepScreenOn(settings))
        assertEquals(600_000L, tracker.remainingKeepAwakeMs(settings))

        // Advance 9m59.999s -> still active with 1ms remaining
        fakeElapsedMs += 599_999L
        assertTrue(tracker.shouldKeepScreenOn(settings))
        assertEquals(1L, tracker.remainingKeepAwakeMs(settings))

        // Advance 1ms to exact 10m boundary -> allowed to sleep
        fakeElapsedMs += 1L
        assertFalse(tracker.shouldKeepScreenOn(settings))
        assertEquals(0L, tracker.remainingKeepAwakeMs(settings))
    }

    @Test
    fun testMonotonicTrackerResetsDeadlineOnUserInteraction() {
        var fakeElapsedMs = 5_000L
        val fakeClock = MonotonicClock { fakeElapsedMs }
        val tracker = ScreenWakeInactivityTracker(fakeClock)
        val settings = AppSettings(keepScreenAwake = false, screenSleepTimeoutMinutes = 5)

        // Advance 4 minutes and interact
        fakeElapsedMs += 4 * 60 * 1000L
        tracker.recordInteraction()

        // 4 more minutes later (8m since start, 4m since last interaction) -> still awake
        fakeElapsedMs += 4 * 60 * 1000L
        assertTrue(tracker.shouldKeepScreenOn(settings))
        assertEquals(60_000L, tracker.remainingKeepAwakeMs(settings))

        // 1 more minute later (5m since last interaction) -> releases screen
        fakeElapsedMs += 60_000L
        assertFalse(tracker.shouldKeepScreenOn(settings))
        assertEquals(0L, tracker.remainingKeepAwakeMs(settings))
    }

    @Test
    fun testMonotonicClockIgnoresWallClockEpochAndJumps() {
        // Monotonic clock values are completely decoupled from wall-clock System.currentTimeMillis()
        // (e.g. shortly after boot at 500ms, regardless of NTP/DST/manual wall-clock shifts).
        var fakeElapsedMs = 500L
        val fakeClock = MonotonicClock { fakeElapsedMs }
        val tracker = ScreenWakeInactivityTracker(fakeClock)
        val settings = AppSettings(keepScreenAwake = false, screenSleepTimeoutMinutes = 10)

        fakeElapsedMs += 300_000L // 5 minutes monotonic elapsed
        assertTrue(tracker.shouldKeepScreenOn(settings))
        assertEquals(300_000L, tracker.remainingKeepAwakeMs(settings))

        fakeElapsedMs += 300_000L // 10 minutes monotonic elapsed
        assertFalse(tracker.shouldKeepScreenOn(settings))
    }

    @Test
    fun testSystemMonotonicClockWorksInJvmUnitTests() {
        val first = SystemMonotonicClock.elapsedRealtimeMs()
        val second = SystemMonotonicClock.elapsedRealtimeMs()
        assertTrue("Monotonic clock must never move backwards", second >= first)
    }
}
