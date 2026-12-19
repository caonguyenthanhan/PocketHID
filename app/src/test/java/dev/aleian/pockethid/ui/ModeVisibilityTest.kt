package dev.aleian.pockethid.ui

import dev.aleian.pockethid.model.AppSettings
import dev.aleian.pockethid.model.SettingsRepository
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class ModeVisibilityTest {

    @Before
    fun setup() {
        SettingsRepository.resetToDefaults()
    }

    @Test
    fun testDefaultVisibility() {
        val settings = SettingsRepository.settings.value
        assertTrue(settings.modeKeyboardVisible)
        assertTrue(settings.modeMouseVisible)
        assertFalse(settings.modeGamepadVisible)
        assertTrue(settings.modePresenterVisible)
        assertTrue(settings.modeOneHandVisible)
        assertFalse(settings.modeDrawVisible)
    }

    @Test
    fun testHideGamepadAndDraw() {
        // By default Gamepad and Draw are hidden. Let's explicitly try hiding others.
        // E.g., user hides Presenter
        var settings = SettingsRepository.settings.value
        val updated = settings.copy(modePresenterVisible = false)
        SettingsRepository.updateSettings(updated)
        
        settings = SettingsRepository.settings.value
        assertFalse(settings.modePresenterVisible)
    }

    @Test
    fun testReenableHiddenMode() {
        var settings = SettingsRepository.settings.value
        // Enable Gamepad
        val updated = settings.copy(modeGamepadVisible = true)
        SettingsRepository.updateSettings(updated)
        
        settings = SettingsRepository.settings.value
        assertTrue(settings.modeGamepadVisible)
    }

    @Test
    fun testMinimumThreeVisibleModesEnforced() {
        var settings = SettingsRepository.settings.value
        // Currently 4 are visible (KB, Mouse, Presenter, One-Hand)
        // Hide One-Hand -> 3 visible
        var updated = settings.copy(modeOneHandVisible = false)
        SettingsRepository.updateSettings(updated)
        
        settings = SettingsRepository.settings.value
        assertFalse(settings.modeOneHandVisible) // Succeeds
        
        // Try to hide Presenter -> would leave 2 visible (KB, Mouse)
        updated = settings.copy(modePresenterVisible = false)
        SettingsRepository.updateSettings(updated)
        
        settings = SettingsRepository.settings.value
        // Should be ignored, presenter remains visible
        assertTrue("Presenter should remain visible to enforce minimum 3 modes", settings.modePresenterVisible)
    }

    @Test
    fun testPersistenceAfterRelaunch() {
        val prefs = FakePrefs.createFakePrefs()
        SettingsRepository.init(prefs)

        var settings = SettingsRepository.settings.value
        val updated = settings.copy(modeDrawVisible = true, modeKeyboardVisible = false) // Now Draw is visible, KB hidden
        SettingsRepository.updateSettings(updated)
        
        // SettingsRepository keeps the updated values in memory, but we also want to test persistence.
        // Simulate relaunch by re-initializing repository with the same fake SharedPreferences
        SettingsRepository.init(prefs)
        
        settings = SettingsRepository.settings.value
        assertTrue(settings.modeDrawVisible)
        assertFalse(settings.modeKeyboardVisible)
    }

    @Test
    fun testVoiceSilenceTimeoutClampingAndContinuousPersistence() {
        val prefs = FakePrefs.createFakePrefs()
        SettingsRepository.init(prefs)

        // Defaults: 0 = Manual (Never auto-stop!)
        assertEquals(0, SettingsRepository.settings.value.voiceSilenceTimeoutMs)
        assertTrue(SettingsRepository.settings.value.voiceContinuousDictation)

        // 0 is explicitly valid and NOT clamped to 800
        SettingsRepository.updateSettings(
            SettingsRepository.settings.value.copy(voiceSilenceTimeoutMs = 0)
        )
        assertEquals(0, SettingsRepository.settings.value.voiceSilenceTimeoutMs)

        // Negative values normalize to 0 (manual mode)
        SettingsRepository.updateSettings(
            SettingsRepository.settings.value.copy(voiceSilenceTimeoutMs = -500)
        )
        assertEquals(0, SettingsRepository.settings.value.voiceSilenceTimeoutMs)

        // Non-zero values clamp to 800..10000
        SettingsRepository.updateSettings(
            SettingsRepository.settings.value.copy(voiceSilenceTimeoutMs = 200, voiceContinuousDictation = false)
        )
        assertEquals(800, SettingsRepository.settings.value.voiceSilenceTimeoutMs)
        assertFalse(SettingsRepository.settings.value.voiceContinuousDictation)

        SettingsRepository.updateSettings(
            SettingsRepository.settings.value.copy(voiceSilenceTimeoutMs = 15000)
        )
        assertEquals(10000, SettingsRepository.settings.value.voiceSilenceTimeoutMs)

        // Persist valid presets (1500, 3000, 5000, 0) and reload from SharedPreferences
        for (preset in listOf(1500, 3000, 5000, 0)) {
            SettingsRepository.updateSettings(
                SettingsRepository.settings.value.copy(voiceSilenceTimeoutMs = preset)
            )
            SettingsRepository.init(prefs)
            assertEquals(preset, SettingsRepository.settings.value.voiceSilenceTimeoutMs)
        }
    }

    @Test
    fun testGlossarySettingsPersistenceAndLastWriteWinsSync() {
        val prefs = FakePrefs.createFakePrefs()
        SettingsRepository.init(prefs)

        assertTrue(SettingsRepository.settings.value.glossaryEnabled)
        assertTrue(SettingsRepository.settings.value.domainContextEnabled)
        assertEquals("", SettingsRepository.settings.value.glossaryKeywords)
        assertEquals("", SettingsRepository.settings.value.glossaryAliases)
        assertEquals(0L, SettingsRepository.settings.value.glossaryUpdatedAtSec)

        SettingsRepository.updateSettings(
            SettingsRepository.settings.value.copy(
                glossaryEnabled = false,
                domainContextEnabled = true,
                glossaryKeywords = "Tiny LLM, Context Window",
                glossaryAliases = "tia libya = Tiny LLM",
                glossaryUpdatedAtSec = 1766150000L
            )
        )
        SettingsRepository.init(prefs)
        val reloaded = SettingsRepository.settings.value
        assertFalse(reloaded.glossaryEnabled)
        assertTrue(reloaded.domainContextEnabled)
        assertEquals("Tiny LLM, Context Window", reloaded.glossaryKeywords)
        assertEquals("tia libya = Tiny LLM", reloaded.glossaryAliases)
        assertEquals(1766150000L, reloaded.glossaryUpdatedAtSec)

        // Older incoming payload is ignored
        val olderApplied = SettingsRepository.applyGlossarySync(
            dev.aleian.pockethid.model.GlossarySyncPayload(
                glossaryEnabled = true,
                domainContextEnabled = false,
                userKeywords = listOf("Old"),
                userAliases = mapOf("old" to "new"),
                updatedAt = 1766149999L
            )
        )
        assertFalse(olderApplied)
        assertEquals(1766150000L, SettingsRepository.settings.value.glossaryUpdatedAtSec)

        // Newer incoming payload wins and persists
        val newerApplied = SettingsRepository.applyGlossarySync(
            dev.aleian.pockethid.model.GlossarySyncPayload(
                glossaryEnabled = true,
                domainContextEnabled = false,
                userKeywords = listOf("PSCAD", "TRV"),
                userAliases = mapOf("bị up a" to "PWA"),
                updatedAt = 1766150500L
            )
        )
        assertTrue(newerApplied)
        SettingsRepository.init(prefs)
        assertTrue(SettingsRepository.settings.value.glossaryEnabled)
        assertFalse(SettingsRepository.settings.value.domainContextEnabled)
        assertEquals("PSCAD, TRV", SettingsRepository.settings.value.glossaryKeywords)
        assertEquals("bị up a = PWA", SettingsRepository.settings.value.glossaryAliases)
        assertEquals(1766150500L, SettingsRepository.settings.value.glossaryUpdatedAtSec)
    }
}
