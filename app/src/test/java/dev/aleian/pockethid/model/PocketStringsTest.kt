package dev.aleian.pockethid.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PocketStringsTest {

    @Test
    fun `navigation strings in English do not break words`() {
        val keyboard = PocketStrings.navKeyboard(AppLanguage.ENGLISH)
        val mouse = PocketStrings.navMouse(AppLanguage.ENGLISH)
        val gamepad = PocketStrings.navGamepad(AppLanguage.ENGLISH)
        val presenter = PocketStrings.navPresenter(AppLanguage.ENGLISH)
        val oneHand = PocketStrings.navOneHand(AppLanguage.ENGLISH)
        val draw = PocketStrings.navDraw(AppLanguage.ENGLISH)

        assertEquals("Keyboard", keyboard)
        assertEquals("Mouse", mouse)
        assertEquals("Gamepad", gamepad)
        assertEquals("Presenter", presenter)
        assertEquals("1-Hand", oneHand)
        assertEquals("Draw", draw)

        assertFalse(oneHand.contains(" "))
    }

    @Test
    fun `navigation strings in Vietnamese are complete`() {
        val keyboard = PocketStrings.navKeyboard(AppLanguage.VIETNAMESE)
        val mouse = PocketStrings.navMouse(AppLanguage.VIETNAMESE)
        val gamepad = PocketStrings.navGamepad(AppLanguage.VIETNAMESE)
        val presenter = PocketStrings.navPresenter(AppLanguage.VIETNAMESE)
        val oneHand = PocketStrings.navOneHand(AppLanguage.VIETNAMESE)
        val draw = PocketStrings.navDraw(AppLanguage.VIETNAMESE)

        assertEquals("Bàn phím", keyboard)
        assertEquals("Chuột", mouse)
        assertEquals("Tay cầm", gamepad)
        assertEquals("Thuyết trình", presenter)
        assertEquals("1-Tay", oneHand)
        assertEquals("Bảng vẽ", draw)
    }

    @Test
    fun `all supported languages have non-empty essential strings`() {
        for (lang in AppLanguage.entries) {
            assertTrue(PocketStrings.navKeyboard(lang).isNotBlank())
            assertTrue(PocketStrings.navMouse(lang).isNotBlank())
            assertTrue(PocketStrings.navGamepad(lang).isNotBlank())
            assertTrue(PocketStrings.navPresenter(lang).isNotBlank())
            assertTrue(PocketStrings.navOneHand(lang).isNotBlank())
            assertTrue(PocketStrings.navDraw(lang).isNotBlank())

            assertTrue(PocketStrings.statusConnected(lang).isNotBlank())
            assertTrue(PocketStrings.statusConnecting(lang).isNotBlank())
            assertTrue(PocketStrings.statusDisconnected(lang).isNotBlank())

            assertTrue(PocketStrings.presenterStart(lang).isNotBlank())
            assertTrue(PocketStrings.presenterResume(lang).isNotBlank())
            assertTrue(PocketStrings.presenterExitSafe(lang).isNotBlank())

            assertTrue(PocketStrings.gamepadLandscapeHint(lang).isNotBlank())
            assertTrue(PocketStrings.settingsSave(lang).isNotBlank())
            assertTrue(PocketStrings.settingsReset(lang).isNotBlank())
        }
    }

    @Test
    fun `all newly added localization strings are non-blank and distinct between EN and VI`() {
        val stringEvaluators: List<Pair<String, (AppLanguage) -> String>> = listOf(
            // Service notifications
            "notifInitializing" to { PocketStrings.notifInitializing(it) },
            "notifConnected" to { PocketStrings.notifConnected(it, "WorkPC") },
            "notifConnecting" to { PocketStrings.notifConnecting(it, "WorkPC") },
            "notifReady" to { PocketStrings.notifReady(it) },
            "notifDisconnecting" to { PocketStrings.notifDisconnecting(it) },
            "notifError" to { PocketStrings.notifError(it, "Timeout") },
            // MainActivity Bluetooth toasts
            "toastEnableBluetooth" to { PocketStrings.toastEnableBluetooth(it) },
            "toastConnectRequestFailed" to { PocketStrings.toastConnectRequestFailed(it, "WorkPC") },
            // MainScreen snackbars & banners
            "snackbarConnected" to { PocketStrings.snackbarConnected(it, "WorkPC") },
            "snackbarDisconnected" to { PocketStrings.snackbarDisconnected(it, "WorkPC") },
            "snackbarConnectFailed" to { PocketStrings.snackbarConnectFailed(it) },
            "snackbarConnecting" to { PocketStrings.snackbarConnecting(it, "WorkPC") },
            "snackbarError" to { PocketStrings.snackbarError(it, "Timeout") },
            "bannerConnecting" to { PocketStrings.bannerConnecting(it, "WorkPC") },
            "btnRetry" to { PocketStrings.btnRetry(it) },
            // Common screen toasts
            "toastConnectHostFirst" to { PocketStrings.toastConnectHostFirst(it) },
            "toastPingSent" to { PocketStrings.toastPingSent(it) },
            "toastActionTriggered" to { PocketStrings.toastActionTriggered(it, "Lock PC") },
            // PermissionScreen
            "permTitle" to { PocketStrings.permTitle(it) },
            "permDescription" to { PocketStrings.permDescription(it) },
            "permAdvertiseTitle" to { PocketStrings.permAdvertiseTitle(it) },
            "permAdvertiseDesc" to { PocketStrings.permAdvertiseDesc(it) },
            "permConnectTitle" to { PocketStrings.permConnectTitle(it) },
            "permConnectDesc" to { PocketStrings.permConnectDesc(it) },
            "permGrantButton" to { PocketStrings.permGrantButton(it) },
            "permOpenSettingsButton" to { PocketStrings.permOpenSettingsButton(it) },
            // UnsupportedScreen
            "unsupportedTitle" to { PocketStrings.unsupportedTitle(it) },
            "unsupportedDefaultReason" to { PocketStrings.unsupportedDefaultReason(it) },
            "unsupportedDetail" to { PocketStrings.unsupportedDetail(it) },
            "unsupportedRetryButton" to { PocketStrings.unsupportedRetryButton(it) },
            // One-Hand Voice & Desktop Companion Bridge
            "oneHandVoiceMic" to { PocketStrings.oneHandVoiceMic(it) },
            "oneHandVoicePhone" to { PocketStrings.oneHandVoicePhone(it) },
            "oneHandVoiceTriggered" to { PocketStrings.oneHandVoiceTriggered(it) },
            "oneHandVoiceLanSent" to { PocketStrings.oneHandVoiceLanSent(it) },
            "oneHandVoiceLanFailed" to { PocketStrings.oneHandVoiceLanFailed(it, "Refused") },
            "settingsDesktopBridgeTitle" to { PocketStrings.settingsDesktopBridgeTitle(it) },
            "settingsDesktopBridgeSubtitle" to { PocketStrings.settingsDesktopBridgeSubtitle(it) },
            "settingsDesktopBridgeEnable" to { PocketStrings.settingsDesktopBridgeEnable(it) },
            "settingsDesktopBridgeHost" to { PocketStrings.settingsDesktopBridgeHost(it) },
            "settingsDesktopBridgePort" to { PocketStrings.settingsDesktopBridgePort(it) },
            "settingsDesktopBridgeToken" to { PocketStrings.settingsDesktopBridgeToken(it) },
            "settingsDesktopBridgeTest" to { PocketStrings.settingsDesktopBridgeTest(it) },
            "settingsDesktopBridgeTestOk" to { PocketStrings.settingsDesktopBridgeTestOk(it) },
            "settingsDesktopBridgeTestFail" to { PocketStrings.settingsDesktopBridgeTestFail(it, "Refused") },
            "settingsDesktopBridgeHotkeyHint" to { PocketStrings.settingsDesktopBridgeHotkeyHint(it) },
            // Hands-Free Desk Mic & PC Auto-Discovery
            "oneHandDeskMicTitle" to { PocketStrings.oneHandDeskMicTitle(it) },
            "oneHandDeskMicArmed" to { PocketStrings.oneHandDeskMicArmed(it) },
            "oneHandDeskMicListening" to { PocketStrings.oneHandDeskMicListening(it) },
            "oneHandDeskMicSetupNeeded" to { PocketStrings.oneHandDeskMicSetupNeeded(it) },
            "oneHandDeskMicTapToArm" to { PocketStrings.oneHandDeskMicTapToArm(it) },
            "oneHandBtDeskMicReady" to { PocketStrings.oneHandBtDeskMicReady(it) },
            "oneHandBtDeskMicWaiting" to { PocketStrings.oneHandBtDeskMicWaiting(it) },
            "settingsVoiceTrailingSpace" to { PocketStrings.settingsVoiceTrailingSpace(it) },
            "settingsVoiceTrailingSpaceDesc" to { PocketStrings.settingsVoiceTrailingSpaceDesc(it) },
            "settingsDesktopBridgeBtHint" to { PocketStrings.settingsDesktopBridgeBtHint(it) },
            "settingsDiscoverPc" to { PocketStrings.settingsDiscoverPc(it) },
            "settingsDiscoveringPc" to { PocketStrings.settingsDiscoveringPc(it) },
            "settingsDiscoverPcFound" to { PocketStrings.settingsDiscoverPcFound(it, "DeskPC", "192.168.1.50") },
            "settingsDiscoverPcNone" to { PocketStrings.settingsDiscoverPcNone(it) },
            // Accessibility labels
            "a11yOpenHostPairing" to { PocketStrings.a11yOpenHostPairing(it) },
            "a11yToggleFocusLock" to { PocketStrings.a11yToggleFocusLock(it) },
            "a11yRotateScreen" to { PocketStrings.a11yRotateScreen(it) },
            "a11yOpenSettings" to { PocketStrings.a11yOpenSettings(it) },
            "a11ySwitchMode" to { PocketStrings.a11ySwitchMode(it, "Mouse") },
            "a11yTriggerVoice" to { PocketStrings.a11yTriggerVoice(it) },
            "a11ySelectLanguage" to { PocketStrings.a11ySelectLanguage(it, "English") },
            // In-App Auto-Update (GitHub Releases)
            "settingsUpdateTitle" to { PocketStrings.settingsUpdateTitle(it) },
            "settingsUpdateSubtitle" to { PocketStrings.settingsUpdateSubtitle(it) },
            "settingsUpdateCurrentVersion" to { PocketStrings.settingsUpdateCurrentVersion(it, "1.3.0") },
            "settingsUpdateAutoCheck" to { PocketStrings.settingsUpdateAutoCheck(it) },
            "settingsUpdateCheckButton" to { PocketStrings.settingsUpdateCheckButton(it) },
            "settingsUpdateChecking" to { PocketStrings.settingsUpdateChecking(it) },
            "settingsUpdateUpToDate" to { PocketStrings.settingsUpdateUpToDate(it, "1.3.0") },
            "settingsUpdateAvailable" to { PocketStrings.settingsUpdateAvailable(it, "v1.4.0") },
            "settingsUpdateDownloadInstall" to { PocketStrings.settingsUpdateDownloadInstall(it) },
            "settingsUpdateDownloading" to { PocketStrings.settingsUpdateDownloading(it, 65) },
            "settingsUpdateVerifying" to { PocketStrings.settingsUpdateVerifying(it) },
            "settingsUpdateInstallNow" to { PocketStrings.settingsUpdateInstallNow(it) },
            "settingsUpdateNeedPermission" to { PocketStrings.settingsUpdateNeedPermission(it) },
            "settingsUpdateError" to { PocketStrings.settingsUpdateError(it, "Timeout") },
            "bannerUpdateAvailable" to { PocketStrings.bannerUpdateAvailable(it, "v1.4.0") },
            "a11yDismissUpdateBanner" to { PocketStrings.a11yDismissUpdateBanner(it) },
            // Offline PC QR Pairing & Sync
            "qrScanButton" to { PocketStrings.qrScanButton(it) },
            "qrScanButtonSubtitle" to { PocketStrings.qrScanButtonSubtitle(it) },
            "qrScannerTitle" to { PocketStrings.qrScannerTitle(it) },
            "qrScannerInstruction" to { PocketStrings.qrScannerInstruction(it) },
            "qrClose" to { PocketStrings.qrClose(it) },
            "qrCameraPermissionTitle" to { PocketStrings.qrCameraPermissionTitle(it) },
            "qrCameraPermissionDesc" to { PocketStrings.qrCameraPermissionDesc(it) },
            "qrCameraPermissionRetry" to { PocketStrings.qrCameraPermissionRetry(it) },
            "qrCameraOpenSettings" to { PocketStrings.qrCameraOpenSettings(it) },
            "qrCameraInitError" to { PocketStrings.qrCameraInitError(it, "No camera") },
            "qrInvalidBanner" to { PocketStrings.qrInvalidBanner(it, "Wrong scheme") },
            "qrSyncedBtAndLan" to { PocketStrings.qrSyncedBtAndLan(it, "WorkPC") },
            "qrSyncedLanNeedBt" to { PocketStrings.qrSyncedLanNeedBt(it, "WorkPC") },
            "qrConnectingBtOnly" to { PocketStrings.qrConnectingBtOnly(it, "WorkPC") },
            "qrBtNotPairedYet" to { PocketStrings.qrBtNotPairedYet(it, "WorkPC") },
            "qrLanVerifyWarning" to { PocketStrings.qrLanVerifyWarning(it, "WorkPC", "Timeout") },
            // v2.0.0 Voice Finish/Cancel, Lock-Screen & Telemetry
            "notifActionRecord" to { PocketStrings.notifActionRecord(it) },
            "notifActionFinishCommit" to { PocketStrings.notifActionFinishCommit(it) },
            "notifActionCancel" to { PocketStrings.notifActionCancel(it) },
            "notifVoiceListeningLocked" to { PocketStrings.notifVoiceListening(it, true) },
            "notifVoiceListeningUnlocked" to { PocketStrings.notifVoiceListening(it, false) },
            "notifVoiceProcessing" to { PocketStrings.notifVoiceProcessing(it) },
            "voiceBtnFinishCommit" to { PocketStrings.voiceBtnFinishCommit(it) },
            "voiceBtnCancel" to { PocketStrings.voiceBtnCancel(it) },
            "settingsInlinePunctuationTitle" to { PocketStrings.settingsInlinePunctuationTitle(it) },
            "settingsInlinePunctuationDesc" to { PocketStrings.settingsInlinePunctuationDesc(it) },
            "settingsLockScreenSectionTitle" to { PocketStrings.settingsLockScreenSectionTitle(it) },
            "settingsLockScreenShowToggleTitle" to { PocketStrings.settingsLockScreenShowToggleTitle(it) },
            "settingsLockScreenShowToggleDesc" to { PocketStrings.settingsLockScreenShowToggleDesc(it) },
            "settingsPermMicLabel" to { PocketStrings.settingsPermMicLabel(it) },
            "settingsPermBatteryLabel" to { PocketStrings.settingsPermBatteryLabel(it) },
            "settingsPermNotifLabel" to { PocketStrings.settingsPermNotifLabel(it) },
            "settingsPermReady" to { PocketStrings.settingsPermReady(it) },
            "settingsPermGrantBtn" to { PocketStrings.settingsPermGrantBtn(it) },
            "settingsHyperOsTip" to { PocketStrings.settingsHyperOsTip(it) },
            "settingsStatsSectionTitle" to { PocketStrings.settingsStatsSectionTitle(it) },
            "settingsStatsPhoneLabel" to { PocketStrings.settingsStatsPhoneLabel(it) },
            "settingsStatsLaptopLabel" to { PocketStrings.settingsStatsLaptopLabel(it) },
            "settingsStatsResetBtn" to { PocketStrings.settingsStatsResetBtn(it) },
            // v2.1.0 AI Control / Agent Mode
            "oneHandAgentButton" to { PocketStrings.oneHandAgentButton(it) },
            "voiceBtnRunAgent" to { PocketStrings.voiceBtnRunAgent(it) },
            "notifActionAgent" to { PocketStrings.notifActionAgent(it) },
            "notifAgentListeningLocked" to { PocketStrings.notifAgentListening(it, true) },
            "notifAgentListeningUnlocked" to { PocketStrings.notifAgentListening(it, false) },
            "agentCommandSent" to { PocketStrings.agentCommandSent(it) },
            "agentHidExecuted" to { PocketStrings.agentHidExecuted(it, "Win + V") },
            "agentUnmatched" to { PocketStrings.agentUnmatched(it) },
            // v2.2.0 Voice Silence Timeout & Continuous Dictation
            "settingsVoiceSilenceTimeoutTitle" to { PocketStrings.settingsVoiceSilenceTimeoutTitle(it) },
            "settingsVoiceSilenceTimeoutDesc" to { PocketStrings.settingsVoiceSilenceTimeoutDesc(it) },
            "settingsVoiceSilenceFast" to { PocketStrings.settingsVoiceSilenceFast(it) },
            "settingsVoiceSilenceStandard" to { PocketStrings.settingsVoiceSilenceStandard(it) },
            "settingsVoiceSilenceLong" to { PocketStrings.settingsVoiceSilenceLong(it) },
            "settingsVoiceContinuousTitle" to { PocketStrings.settingsVoiceContinuousTitle(it) },
            "settingsVoiceContinuousDesc" to { PocketStrings.settingsVoiceContinuousDesc(it) },
            // v2.3.0 Streamlined 3-Tab Settings UI
            "settingsSaveShort" to { PocketStrings.settingsSaveShort(it) },
            "settingsSavedToast" to { PocketStrings.settingsSavedToast(it) },
            "settingsResetToast" to { PocketStrings.settingsResetToast(it) },
            "settingsMinModesToast" to { PocketStrings.settingsMinModesToast(it) },
            "settingsTabEssentials" to { PocketStrings.settingsTabEssentials(it) },
            "settingsTabControls" to { PocketStrings.settingsTabControls(it) },
            "settingsTabSystem" to { PocketStrings.settingsTabSystem(it) },
            "settingsLanguageCardTitle" to { PocketStrings.settingsLanguageCardTitle(it) },
            "settingsAppLanguageLabel" to { PocketStrings.settingsAppLanguageLabel(it) },
            "settingsVoiceLanguageLabel" to { PocketStrings.settingsVoiceLanguageLabel(it) },
            "settingsVoiceDictationTitle" to { PocketStrings.settingsVoiceDictationTitle(it) },
            "settingsPermSummaryTitle" to { PocketStrings.settingsPermSummaryTitle(it) },
            "settingsPermSummaryReady" to { PocketStrings.settingsPermSummaryReady(it, 3, 3) },
            "settingsPermSummaryAction" to { PocketStrings.settingsPermSummaryAction(it, 2, 3) },
            "settingsManualConfigTitle" to { PocketStrings.settingsManualConfigTitle(it) },
            "settingsManualConfigEmpty" to { PocketStrings.settingsManualConfigEmpty(it) },
            "settingsSectionMouseTitle" to { PocketStrings.settingsSectionMouseTitle(it) },
            "settingsSectionKeyboardTitle" to { PocketStrings.settingsSectionKeyboardTitle(it) },
            "settingsSectionOneHandTitle" to { PocketStrings.settingsSectionOneHandTitle(it) },
            "settingsSectionGamepadTitle" to { PocketStrings.settingsSectionGamepadTitle(it) },
            "a11yBack" to { PocketStrings.a11yBack(it) },
            "a11ySelectSettingsTab" to { PocketStrings.a11ySelectSettingsTab(it, "Essentials") },
            "a11yToggleSectionExpanded" to { PocketStrings.a11yToggleSection(it, "Mouse", true) },
            "a11yToggleSectionCollapsed" to { PocketStrings.a11yToggleSection(it, "Mouse", false) },
            // v2.4.0 Manual Stop Mode & Personal Glossary Sync
            "settingsVoiceSilenceManual" to { PocketStrings.settingsVoiceSilenceManual(it) },
            "settingsVoiceSilenceManualSub" to { PocketStrings.settingsVoiceSilenceManualSub(it) },
            "settingsVoiceSilenceManualHint" to { PocketStrings.settingsVoiceSilenceManualHint(it) },
            "settingsGlossaryCardTitle" to { PocketStrings.settingsGlossaryCardTitle(it) },
            "settingsGlossarySummary" to { PocketStrings.settingsGlossarySummary(it, 3, 5) },
            "settingsGlossaryEnableTitle" to { PocketStrings.settingsGlossaryEnableTitle(it) },
            "settingsGlossaryEnableDesc" to { PocketStrings.settingsGlossaryEnableDesc(it) },
            "settingsDomainContextEnableTitle" to { PocketStrings.settingsDomainContextEnableTitle(it) },
            "settingsDomainContextEnableDesc" to { PocketStrings.settingsDomainContextEnableDesc(it) },
            "settingsGlossaryKeywordsLabel" to { PocketStrings.settingsGlossaryKeywordsLabel(it) },
            "settingsGlossaryAliasesLabel" to { PocketStrings.settingsGlossaryAliasesLabel(it) },
            "settingsGlossarySyncHint" to { PocketStrings.settingsGlossarySyncHint(it) },
            "settingsGlossaryLastUpdated" to { PocketStrings.settingsGlossaryLastUpdated(it, "2026-12-19 22:00") }
        )

        for (lang in AppLanguage.entries) {
            assertTrue(PocketStrings.settingsGlossaryKeywordsPlaceholder(lang).isNotBlank())
            assertTrue(PocketStrings.settingsGlossaryAliasesPlaceholder(lang).isNotBlank())
        }

        for ((name, evaluator) in stringEvaluators) {
            val en = evaluator(AppLanguage.ENGLISH)
            val vi = evaluator(AppLanguage.VIETNAMESE)
            assertTrue("$name EN must not be blank", en.isNotBlank())
            assertTrue("$name VI must not be blank", vi.isNotBlank())
            assertNotEquals("$name EN and VI must be localized distinctly", en, vi)
        }
    }

    @Test
    fun `parameterized localization strings interpolate dynamic arguments`() {
        for (lang in AppLanguage.entries) {
            assertTrue(PocketStrings.notifConnected(lang, "Studio-Mac").contains("Studio-Mac"))
            assertTrue(PocketStrings.notifConnecting(lang, "Studio-Mac").contains("Studio-Mac"))
            assertTrue(PocketStrings.notifError(lang, "BT_ERR").contains("BT_ERR"))
            assertTrue(PocketStrings.toastConnectRequestFailed(lang, "DeskPC").contains("DeskPC"))
            assertTrue(PocketStrings.snackbarConnected(lang, "DeskPC").contains("DeskPC"))
            assertTrue(PocketStrings.snackbarDisconnected(lang, "DeskPC").contains("DeskPC"))
            assertTrue(PocketStrings.snackbarConnecting(lang, "DeskPC").contains("DeskPC"))
            assertTrue(PocketStrings.snackbarError(lang, "ERR_42").contains("ERR_42"))
            assertTrue(PocketStrings.bannerConnecting(lang, "DeskPC").contains("DeskPC"))
            assertTrue(PocketStrings.toastActionTriggered(lang, "Show Desktop").contains("Show Desktop"))
            assertTrue(PocketStrings.oneHandVoiceLanFailed(lang, "HTTP 401").contains("HTTP 401"))
            assertTrue(PocketStrings.settingsDesktopBridgeTestFail(lang, "Timeout").contains("Timeout"))
            assertTrue(PocketStrings.settingsDiscoverPcFound(lang, "DeskPC", "192.168.1.50").contains("DeskPC"))
            assertTrue(PocketStrings.settingsDiscoverPcFound(lang, "DeskPC", "192.168.1.50").contains("192.168.1.50"))
            assertTrue(PocketStrings.a11ySwitchMode(lang, "Presenter").contains("Presenter"))
            assertTrue(PocketStrings.a11ySelectLanguage(lang, "Tiếng Việt").contains("Tiếng Việt"))
            assertTrue(PocketStrings.settingsUpdateCurrentVersion(lang, "1.3.0").contains("1.3.0"))
            assertTrue(PocketStrings.settingsUpdateUpToDate(lang, "1.3.0").contains("1.3.0"))
            assertTrue(PocketStrings.settingsUpdateAvailable(lang, "v1.4.0").contains("v1.4.0"))
            assertTrue(PocketStrings.settingsUpdateDownloading(lang, 72).contains("72"))
            assertTrue(PocketStrings.settingsUpdateError(lang, "SHA-256 mismatch").contains("SHA-256 mismatch"))
            assertTrue(PocketStrings.bannerUpdateAvailable(lang, "v1.4.0").contains("v1.4.0"))
            assertTrue(PocketStrings.qrCameraInitError(lang, "Busy").contains("Busy"))
            assertTrue(PocketStrings.qrInvalidBanner(lang, "Bad host").contains("Bad host"))
            assertTrue(PocketStrings.qrSyncedBtAndLan(lang, "StudioPC").contains("StudioPC"))
            assertTrue(PocketStrings.qrSyncedLanNeedBt(lang, "StudioPC").contains("StudioPC"))
            assertTrue(PocketStrings.qrConnectingBtOnly(lang, "StudioPC").contains("StudioPC"))
            assertTrue(PocketStrings.qrBtNotPairedYet(lang, "StudioPC").contains("StudioPC"))
            assertTrue(PocketStrings.qrLanVerifyWarning(lang, "StudioPC", "Refused").contains("StudioPC"))
            assertTrue(PocketStrings.qrLanVerifyWarning(lang, "StudioPC", "Refused").contains("Refused"))
            assertTrue(PocketStrings.settingsPermSummaryReady(lang, 3, 3).contains("3/3"))
            assertTrue(PocketStrings.settingsPermSummaryAction(lang, 1, 3).contains("1/3"))
            assertTrue(PocketStrings.a11ySelectSettingsTab(lang, "Controls").contains("Controls"))
            assertTrue(PocketStrings.a11yToggleSection(lang, "Gamepad", true).contains("Gamepad"))
            assertTrue(PocketStrings.a11yToggleSection(lang, "Gamepad", false).contains("Gamepad"))
            assertNotEquals(
                PocketStrings.a11yToggleSection(lang, "Gamepad", true),
                PocketStrings.a11yToggleSection(lang, "Gamepad", false)
            )
            assertTrue(PocketStrings.settingsGlossarySummary(lang, 7, 12).contains("7"))
            assertTrue(PocketStrings.settingsGlossarySummary(lang, 7, 12).contains("12"))
            assertTrue(PocketStrings.settingsGlossaryLastUpdated(lang, "2026-12-19 22:30").contains("2026-12-19 22:30"))
        }
    }
}
