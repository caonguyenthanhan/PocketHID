package dev.aleian.pockethid.ui.screens

import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.Keyboard
import androidx.compose.material.icons.filled.Mouse
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Save
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.SportsEsports
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.ui.components.pocketClickable
import dev.aleian.pockethid.ui.theme.CyanAccent
import dev.aleian.pockethid.ui.theme.DarkBg
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurfaceVariant
import dev.aleian.pockethid.ui.theme.OnPrimaryContainer
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.PrimaryContainer
import dev.aleian.pockethid.ui.theme.SurfaceCard
import dev.aleian.pockethid.ui.theme.SurfaceContainerLowest
import dev.aleian.pockethid.ui.theme.TextPrimary
import dev.aleian.pockethid.ui.theme.TextSecondary
import java.time.Instant
import java.util.Locale

private const val SETTINGS_TAB_ESSENTIALS = 0
private const val SETTINGS_TAB_CONTROLS = 1
private const val SETTINGS_TAB_SYSTEM = 2

private const val CONTROL_SECTION_MOUSE = "mouse"
private const val CONTROL_SECTION_KEYBOARD = "keyboard"
private const val CONTROL_SECTION_ONE_HAND = "one_hand"
private const val CONTROL_SECTION_GAMEPAD = "gamepad"

@Composable
fun SettingsScreen(
    transport: InputTransport?,
    onBack: () -> Unit,
    onScanQrClick: () -> Unit = {}
) {
    val context = LocalContext.current
    val currentSettings by SettingsRepository.settings.collectAsState()
    val connState by (transport?.connectionState?.collectAsState()
        ?: remember { mutableStateOf(ConnectionState.Disconnected) })

    var selectedTab by rememberSaveable { mutableIntStateOf(SETTINGS_TAB_ESSENTIALS) }
    var expandedControlSection by rememberSaveable { mutableStateOf<String?>(CONTROL_SECTION_MOUSE) }
    var glossaryExpanded by rememberSaveable { mutableStateOf(false) }

    var pollingRate by remember(currentSettings) { mutableFloatStateOf(currentSettings.pollingRate) }
    var deadZone by remember(currentSettings) { mutableIntStateOf(currentSettings.deadZonePx) }
    var accelFactor by remember(currentSettings) { mutableFloatStateOf(currentSettings.accelerationFactor) }
    var hapticTrackpad by remember(currentSettings) { mutableStateOf(currentSettings.hapticsTrackpad) }
    var hapticIntensity by remember(currentSettings) { mutableStateOf(currentSettings.hapticIntensity) }
    var naturalScroll by remember(currentSettings) { mutableStateOf(currentSettings.naturalScroll) }
    var dragLock by remember(currentSettings) { mutableStateOf(currentSettings.dragLock) }
    var pasteDelay by remember(currentSettings) { mutableLongStateOf(currentSettings.pasteDelayMs) }
    var keyboardHaptics by remember(currentSettings) { mutableStateOf(currentSettings.keyboardHaptics) }
    var hapticsEnabled by remember(currentSettings) { mutableStateOf(currentSettings.hapticsEnabled) }
    var soundEffectsEnabled by remember(currentSettings) { mutableStateOf(currentSettings.soundEffectsEnabled) }
    var keepAwake by remember(currentSettings) { mutableStateOf(currentSettings.keepAwakeTimeout) }
    var gpLeftDeadzone by remember(currentSettings) { mutableFloatStateOf(currentSettings.gamepadLeftDeadzone) }
    var gpLeftSens by remember(currentSettings) { mutableFloatStateOf(currentSettings.gamepadLeftSensitivity) }
    var gpLeftCurve by remember(currentSettings) { mutableStateOf(currentSettings.gamepadLeftCurve) }
    var gpRightDeadzone by remember(currentSettings) { mutableFloatStateOf(currentSettings.gamepadRightDeadzone) }
    var gpRightSens by remember(currentSettings) { mutableFloatStateOf(currentSettings.gamepadRightSensitivity) }
    var gpRightCurve by remember(currentSettings) { mutableStateOf(currentSettings.gamepadRightCurve) }
    var gpTriggerSens by remember(currentSettings) { mutableFloatStateOf(currentSettings.gamepadTriggerSensitivity) }
    var gpInvertY by remember(currentSettings) { mutableStateOf(currentSettings.gamepadInvertY) }
    var pinchZoomEnabled by remember(currentSettings) { mutableStateOf(currentSettings.pinchZoomEnabled) }
    var pinchThreshold by remember(currentSettings) { mutableFloatStateOf(currentSettings.pinchThresholdPx) }
    var zoomMode by remember(currentSettings) { mutableStateOf(currentSettings.zoomMode) }
    var keepScreenAwake by remember(currentSettings) { mutableStateOf(currentSettings.keepScreenAwake) }
    var screenSleepTimeoutMinutes by remember(currentSettings) { mutableIntStateOf(currentSettings.screenSleepTimeoutMinutes) }
    var oneHandHandedness by remember(currentSettings) { mutableStateOf(currentSettings.oneHandHandedness) }
    var oneHandSeekStep by remember(currentSettings) { mutableIntStateOf(currentSettings.oneHandSeekStepSeconds) }
    var oneHandScrollSens by remember(currentSettings) { mutableFloatStateOf(currentSettings.oneHandScrollSensitivity) }
    var fastScrollEnabled by remember(currentSettings) { mutableStateOf(currentSettings.fastScrollEnabled) }
    var fastScrollMultiplier by remember(currentSettings) { mutableFloatStateOf(currentSettings.fastScrollMultiplier) }
    var appLanguage by remember(currentSettings) { mutableStateOf(currentSettings.language) }
    var voiceLanguage by remember(currentSettings) { mutableStateOf(currentSettings.voiceLanguage) }
    var voiceAppendTrailingSpace by remember(currentSettings) { mutableStateOf(currentSettings.voiceAppendTrailingSpace) }
    var voiceInlinePunctuation by remember(currentSettings) { mutableStateOf(currentSettings.voiceInlinePunctuation) }
    var voiceSilenceTimeoutMs by remember(currentSettings) { mutableIntStateOf(currentSettings.voiceSilenceTimeoutMs) }
    var voiceContinuousDictation by remember(currentSettings) { mutableStateOf(currentSettings.voiceContinuousDictation) }
    var showOnLockScreen by remember(currentSettings) { mutableStateOf(currentSettings.showOnLockScreen) }
    var glossaryEnabled by remember(currentSettings) { mutableStateOf(currentSettings.glossaryEnabled) }
    var domainContextEnabled by remember(currentSettings) { mutableStateOf(currentSettings.domainContextEnabled) }
    var glossaryKeywords by remember(currentSettings) { mutableStateOf(currentSettings.glossaryKeywords) }
    var glossaryAliases by remember(currentSettings) { mutableStateOf(currentSettings.glossaryAliases) }

    var modeKeyboardVisible by remember(currentSettings) { mutableStateOf(currentSettings.modeKeyboardVisible) }
    var modeMouseVisible by remember(currentSettings) { mutableStateOf(currentSettings.modeMouseVisible) }
    var modeGamepadVisible by remember(currentSettings) { mutableStateOf(currentSettings.modeGamepadVisible) }
    var modePresenterVisible by remember(currentSettings) { mutableStateOf(currentSettings.modePresenterVisible) }
    var modeOneHandVisible by remember(currentSettings) { mutableStateOf(currentSettings.modeOneHandVisible) }
    var modeDrawVisible by remember(currentSettings) { mutableStateOf(currentSettings.modeDrawVisible) }

    var desktopBridgeEnabled by remember(currentSettings) { mutableStateOf(currentSettings.desktopBridgeEnabled) }
    var desktopBridgeHost by remember(currentSettings) { mutableStateOf(currentSettings.desktopBridgeHost) }
    var desktopBridgePortText by remember(currentSettings) { mutableStateOf(currentSettings.desktopBridgePort.toString()) }
    var desktopBridgeToken by remember(currentSettings) { mutableStateOf(currentSettings.desktopBridgeToken) }
    var autoCheckUpdates by remember(currentSettings) { mutableStateOf(currentSettings.autoCheckUpdates) }

    val visibleModesCount = listOf(
        modeKeyboardVisible, modeMouseVisible, modeGamepadVisible,
        modePresenterVisible, modeOneHandVisible, modeDrawVisible
    ).count { it }

    val handleModeVisibilityChange: (Boolean, (Boolean) -> Unit) -> Unit = { newValue, setter ->
        if (!newValue && visibleModesCount <= 3) {
            Toast.makeText(context, PocketStrings.settingsMinModesToast(appLanguage), Toast.LENGTH_SHORT).show()
        } else {
            setter(newValue)
        }
    }

    val hostName = when (connState) {
        is ConnectionState.Connected -> (connState as ConnectionState.Connected).device.name ?: "BT-HID-HOST"
        else -> "WIN-11-PRO-DESK"
    }

    val hasUnsavedChanges = pollingRate != currentSettings.pollingRate ||
        deadZone != currentSettings.deadZonePx ||
        accelFactor != currentSettings.accelerationFactor ||
        hapticTrackpad != currentSettings.hapticsTrackpad ||
        hapticIntensity != currentSettings.hapticIntensity ||
        naturalScroll != currentSettings.naturalScroll ||
        dragLock != currentSettings.dragLock ||
        pasteDelay != currentSettings.pasteDelayMs ||
        keyboardHaptics != currentSettings.keyboardHaptics ||
        hapticsEnabled != currentSettings.hapticsEnabled ||
        soundEffectsEnabled != currentSettings.soundEffectsEnabled ||
        keepAwake != currentSettings.keepAwakeTimeout ||
        gpLeftDeadzone != currentSettings.gamepadLeftDeadzone ||
        gpLeftSens != currentSettings.gamepadLeftSensitivity ||
        gpLeftCurve != currentSettings.gamepadLeftCurve ||
        gpRightDeadzone != currentSettings.gamepadRightDeadzone ||
        gpRightSens != currentSettings.gamepadRightSensitivity ||
        gpRightCurve != currentSettings.gamepadRightCurve ||
        gpTriggerSens != currentSettings.gamepadTriggerSensitivity ||
        gpInvertY != currentSettings.gamepadInvertY ||
        pinchZoomEnabled != currentSettings.pinchZoomEnabled ||
        pinchThreshold != currentSettings.pinchThresholdPx ||
        zoomMode != currentSettings.zoomMode ||
        keepScreenAwake != currentSettings.keepScreenAwake ||
        screenSleepTimeoutMinutes != currentSettings.screenSleepTimeoutMinutes ||
        oneHandHandedness != currentSettings.oneHandHandedness ||
        oneHandSeekStep != currentSettings.oneHandSeekStepSeconds ||
        oneHandScrollSens != currentSettings.oneHandScrollSensitivity ||
        fastScrollEnabled != currentSettings.fastScrollEnabled ||
        fastScrollMultiplier != currentSettings.fastScrollMultiplier ||
        appLanguage != currentSettings.language ||
        voiceLanguage != currentSettings.voiceLanguage ||
        voiceAppendTrailingSpace != currentSettings.voiceAppendTrailingSpace ||
        voiceInlinePunctuation != currentSettings.voiceInlinePunctuation ||
        voiceSilenceTimeoutMs != currentSettings.voiceSilenceTimeoutMs ||
        voiceContinuousDictation != currentSettings.voiceContinuousDictation ||
        showOnLockScreen != currentSettings.showOnLockScreen ||
        glossaryEnabled != currentSettings.glossaryEnabled ||
        domainContextEnabled != currentSettings.domainContextEnabled ||
        glossaryKeywords != currentSettings.glossaryKeywords ||
        glossaryAliases != currentSettings.glossaryAliases ||
        modeKeyboardVisible != currentSettings.modeKeyboardVisible ||
        modeMouseVisible != currentSettings.modeMouseVisible ||
        modeGamepadVisible != currentSettings.modeGamepadVisible ||
        modePresenterVisible != currentSettings.modePresenterVisible ||
        modeOneHandVisible != currentSettings.modeOneHandVisible ||
        modeDrawVisible != currentSettings.modeDrawVisible ||
        desktopBridgeEnabled != currentSettings.desktopBridgeEnabled ||
        desktopBridgeHost.trim() != currentSettings.desktopBridgeHost ||
        desktopBridgePortText != currentSettings.desktopBridgePort.toString() ||
        desktopBridgeToken.trim() != currentSettings.desktopBridgeToken ||
        autoCheckUpdates != currentSettings.autoCheckUpdates

    val saveAllSettings: () -> Unit = {
        val resolvedBridgePort = desktopBridgePortText.toIntOrNull()
            ?.takeIf { it in DesktopLanBridgeClient.MIN_PORT..DesktopLanBridgeClient.MAX_PORT }
            ?: DesktopLanBridgeClient.DEFAULT_PORT
        desktopBridgePortText = resolvedBridgePort.toString()
        val glossaryChanged = glossaryEnabled != currentSettings.glossaryEnabled ||
            domainContextEnabled != currentSettings.domainContextEnabled ||
            glossaryKeywords != currentSettings.glossaryKeywords ||
            glossaryAliases != currentSettings.glossaryAliases
        val nextGlossaryUpdatedAtSec = if (glossaryChanged) {
            maxOf(Instant.now().epochSecond, currentSettings.glossaryUpdatedAtSec + 1L)
        } else {
            currentSettings.glossaryUpdatedAtSec
        }
        val updated = currentSettings.copy(
            pollingRate = pollingRate,
            deadZonePx = deadZone,
            accelerationFactor = accelFactor,
            hapticsTrackpad = hapticTrackpad,
            hapticIntensity = hapticIntensity,
            naturalScroll = naturalScroll,
            dragLock = dragLock,
            pasteDelayMs = pasteDelay,
            keyboardHaptics = keyboardHaptics,
            hapticsEnabled = hapticsEnabled,
            soundEffectsEnabled = soundEffectsEnabled,
            keepAwakeTimeout = keepAwake,
            gamepadLeftDeadzone = gpLeftDeadzone,
            gamepadLeftSensitivity = gpLeftSens,
            gamepadLeftCurve = gpLeftCurve,
            gamepadRightDeadzone = gpRightDeadzone,
            gamepadRightSensitivity = gpRightSens,
            gamepadRightCurve = gpRightCurve,
            gamepadTriggerSensitivity = gpTriggerSens,
            gamepadInvertY = gpInvertY,
            pinchZoomEnabled = pinchZoomEnabled,
            pinchThresholdPx = pinchThreshold,
            zoomMode = zoomMode,
            keepScreenAwake = keepScreenAwake,
            screenSleepTimeoutMinutes = screenSleepTimeoutMinutes,
            oneHandHandedness = oneHandHandedness,
            oneHandSeekStepSeconds = oneHandSeekStep,
            oneHandScrollSensitivity = oneHandScrollSens,
            fastScrollEnabled = fastScrollEnabled,
            fastScrollMultiplier = fastScrollMultiplier,
            language = appLanguage,
            modeKeyboardVisible = modeKeyboardVisible,
            modeMouseVisible = modeMouseVisible,
            modeGamepadVisible = modeGamepadVisible,
            modePresenterVisible = modePresenterVisible,
            modeOneHandVisible = modeOneHandVisible,
            modeDrawVisible = modeDrawVisible,
            voiceLanguage = voiceLanguage,
            voiceAppendTrailingSpace = voiceAppendTrailingSpace,
            voiceInlinePunctuation = voiceInlinePunctuation,
            voiceSilenceTimeoutMs = SettingsRepository.clampVoiceSilenceTimeoutMs(voiceSilenceTimeoutMs),
            voiceContinuousDictation = voiceContinuousDictation,
            showOnLockScreen = showOnLockScreen,
            glossaryEnabled = glossaryEnabled,
            domainContextEnabled = domainContextEnabled,
            glossaryKeywords = glossaryKeywords,
            glossaryAliases = glossaryAliases,
            glossaryUpdatedAtSec = nextGlossaryUpdatedAtSec,
            desktopBridgeEnabled = desktopBridgeEnabled,
            desktopBridgeHost = desktopBridgeHost.trim(),
            desktopBridgePort = resolvedBridgePort,
            desktopBridgeToken = desktopBridgeToken.trim(),
            autoCheckUpdates = autoCheckUpdates
        )
        SettingsRepository.updateSettings(updated)
        Toast.makeText(context, PocketStrings.settingsSavedToast(appLanguage), Toast.LENGTH_SHORT).show()
    }

    val resetAllSettings: () -> Unit = {
        SettingsRepository.resetToDefaults()
        pollingRate = 125f
        deadZone = 1
        accelFactor = 1.5f
        hapticTrackpad = true
        hapticIntensity = "Medium"
        naturalScroll = false
        dragLock = true
        pasteDelay = 15L
        keyboardHaptics = true
        hapticsEnabled = true
        soundEffectsEnabled = true
        keepAwake = "10 Minutes"
        appLanguage = AppLanguage.ENGLISH
        gpLeftDeadzone = 0.10f
        gpLeftSens = 1.0f
        gpLeftCurve = "Linear"
        gpRightDeadzone = 0.10f
        gpRightSens = 1.0f
        gpRightCurve = "Linear"
        gpTriggerSens = 1.0f
        gpInvertY = false
        pinchZoomEnabled = true
        pinchThreshold = 35.0f
        zoomMode = "Wheel"
        keepScreenAwake = false
        screenSleepTimeoutMinutes = 10
        oneHandHandedness = "Right"
        oneHandSeekStep = 10
        oneHandScrollSens = 1.0f
        fastScrollEnabled = true
        fastScrollMultiplier = 2.5f
        modeKeyboardVisible = true
        modeMouseVisible = true
        modeGamepadVisible = false
        modePresenterVisible = true
        modeOneHandVisible = true
        modeDrawVisible = false
        voiceLanguage = AppLanguage.ENGLISH
        voiceAppendTrailingSpace = true
        voiceInlinePunctuation = true
        voiceSilenceTimeoutMs = SettingsRepository.DEFAULT_VOICE_SILENCE_TIMEOUT_MS
        voiceContinuousDictation = true
        showOnLockScreen = false
        glossaryEnabled = true
        domainContextEnabled = true
        glossaryKeywords = ""
        glossaryAliases = ""
        desktopBridgeEnabled = false
        desktopBridgeHost = ""
        desktopBridgePortText = DesktopLanBridgeClient.DEFAULT_PORT.toString()
        desktopBridgeToken = ""
        autoCheckUpdates = true
        Toast.makeText(context, PocketStrings.settingsResetToast(AppLanguage.ENGLISH), Toast.LENGTH_SHORT).show()
    }

    val scrollState = rememberScrollState()
    LaunchedEffect(selectedTab) {
        scrollState.scrollTo(0)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(DarkBg)
            .navigationBarsPadding()
    ) {
        // Pinned Header Bar with 1-Tap Save Pill
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .background(SurfaceContainerLowest)
                .statusBarsPadding()
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(
                    modifier = Modifier.weight(1f),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(10.dp))
                            .background(SurfaceCard)
                            .pocketClickable(
                                onClickLabel = PocketStrings.a11yBack(appLanguage),
                                enforceMinTouchTarget = true,
                                onClick = onBack
                            ),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = PocketStrings.a11yBack(appLanguage),
                            tint = TextSecondary,
                            modifier = Modifier.size(20.dp)
                        )
                    }
                    Spacer(modifier = Modifier.width(12.dp))
                    Text(
                        text = PocketStrings.settingsTitle(appLanguage),
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                        color = TextPrimary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }

                Spacer(modifier = Modifier.width(8.dp))

                // High-visibility 1-tap Save pill button accessible from any tab
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(22.dp))
                        .background(PrimaryContainer)
                        .border(
                            width = if (hasUnsavedChanges) 1.5.dp else 1.dp,
                            color = if (hasUnsavedChanges) CyanAccent else PrimaryBlue,
                            shape = RoundedCornerShape(22.dp)
                        )
                        .pocketClickable(
                            onClickLabel = PocketStrings.settingsSave(appLanguage),
                            enforceMinTouchTarget = true,
                            onClick = saveAllSettings
                        )
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Icon(
                        imageVector = Icons.Default.Save,
                        contentDescription = null,
                        tint = OnPrimaryContainer,
                        modifier = Modifier.size(16.dp)
                    )
                    Text(
                        text = PocketStrings.settingsSaveShort(appLanguage),
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = OnPrimaryContainer,
                        maxLines = 1,
                        softWrap = false
                    )
                }
            }

            // Compact 3-Tab Segmented Bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = 14.dp, end = 14.dp, bottom = 10.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(DarkSurfaceVariant)
                    .border(1.dp, DarkBorder, RoundedCornerShape(10.dp))
                    .padding(3.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                SettingsTabButton(
                    icon = Icons.Default.Bolt,
                    label = PocketStrings.settingsTabEssentials(appLanguage),
                    isSelected = selectedTab == SETTINGS_TAB_ESSENTIALS,
                    language = appLanguage,
                    modifier = Modifier.weight(1f),
                    onClick = { selectedTab = SETTINGS_TAB_ESSENTIALS }
                )
                SettingsTabButton(
                    icon = Icons.Default.Tune,
                    label = PocketStrings.settingsTabControls(appLanguage),
                    isSelected = selectedTab == SETTINGS_TAB_CONTROLS,
                    language = appLanguage,
                    modifier = Modifier.weight(1f),
                    onClick = { selectedTab = SETTINGS_TAB_CONTROLS }
                )
                SettingsTabButton(
                    icon = Icons.Default.Settings,
                    label = PocketStrings.settingsTabSystem(appLanguage),
                    isSelected = selectedTab == SETTINGS_TAB_SYSTEM,
                    language = appLanguage,
                    modifier = Modifier.weight(1f),
                    onClick = { selectedTab = SETTINGS_TAB_SYSTEM }
                )
            }

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )
        }

        // Single Scrollable Body for Active Tab
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(scrollState)
                .padding(horizontal = 14.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            when (selectedTab) {
                SETTINGS_TAB_ESSENTIALS -> {
                    // 1. Compact Language & Voice Language Card
                    LanguageAndVoiceSettingsCard(
                        appLanguage = appLanguage,
                        onAppLanguageChange = { appLanguage = it },
                        voiceLanguage = voiceLanguage,
                        onVoiceLanguageChange = { voiceLanguage = it }
                    )

                    // 2. Voice Dictation Card
                    VoiceDictationSettingsCard(
                        voiceSilenceTimeoutMs = voiceSilenceTimeoutMs,
                        onVoiceSilenceTimeoutMsChange = { voiceSilenceTimeoutMs = it },
                        voiceContinuousDictation = voiceContinuousDictation,
                        onVoiceContinuousDictationChange = { voiceContinuousDictation = it },
                        voiceInlinePunctuation = voiceInlinePunctuation,
                        onVoiceInlinePunctuationChange = { voiceInlinePunctuation = it },
                        voiceAppendTrailingSpace = voiceAppendTrailingSpace,
                        onVoiceAppendTrailingSpaceChange = { voiceAppendTrailingSpace = it },
                        language = appLanguage
                    )

                    // 2b. Compact Collapsible Personal Glossary & Domain Context Card (default collapsed)
                    GlossaryAndContextSettingsCard(
                        glossaryEnabled = glossaryEnabled,
                        onGlossaryEnabledChange = { glossaryEnabled = it },
                        domainContextEnabled = domainContextEnabled,
                        onDomainContextEnabledChange = { domainContextEnabled = it },
                        glossaryKeywords = glossaryKeywords,
                        onGlossaryKeywordsChange = { glossaryKeywords = it },
                        glossaryAliases = glossaryAliases,
                        onGlossaryAliasesChange = { glossaryAliases = it },
                        glossaryUpdatedAtSec = currentSettings.glossaryUpdatedAtSec,
                        expanded = glossaryExpanded,
                        onToggleExpanded = { glossaryExpanded = !glossaryExpanded },
                        language = appLanguage
                    )

                    // 3. Lock-Screen & Background Mic Card (compact collapsible permissions)
                    LockScreenBackgroundSettingsSection(
                        showOnLockScreen = showOnLockScreen,
                        onShowOnLockScreenChange = { showOnLockScreen = it },
                        language = appLanguage
                    )

                    // 4. PC Connection & QR Pairing Card (manual LAN inputs collapsed)
                    DesktopBridgeSettingsSection(
                        desktopBridgeEnabled = desktopBridgeEnabled,
                        onDesktopBridgeEnabledChange = { desktopBridgeEnabled = it },
                        desktopBridgeHost = desktopBridgeHost,
                        onDesktopBridgeHostChange = { desktopBridgeHost = it },
                        desktopBridgePortText = desktopBridgePortText,
                        onDesktopBridgePortTextChange = { desktopBridgePortText = it },
                        desktopBridgeToken = desktopBridgeToken,
                        onDesktopBridgeTokenChange = { desktopBridgeToken = it },
                        onScanQrClick = onScanQrClick,
                        language = appLanguage
                    )
                }

                SETTINGS_TAB_CONTROLS -> {
                    val toggleControlSection: (String) -> Unit = { key ->
                        expandedControlSection = if (expandedControlSection == key) null else key
                    }

                    val mouseSummary = "${pollingRate.toInt()} Hz • ${String.format(Locale.US, "%.1f", accelFactor)}×" +
                        if (naturalScroll) {
                            if (appLanguage == AppLanguage.VIETNAMESE) " • Cuộn tự nhiên" else " • Natural scroll"
                        } else {
                            ""
                        }

                    CollapsibleSettingsCard(
                        title = PocketStrings.settingsSectionMouseTitle(appLanguage),
                        subtitle = mouseSummary,
                        expanded = expandedControlSection == CONTROL_SECTION_MOUSE,
                        onToggle = { toggleControlSection(CONTROL_SECTION_MOUSE) },
                        icon = Icons.Default.Mouse,
                        language = appLanguage
                    ) {
                        MouseTrackpadSettingsSection(
                            pollingRate = pollingRate,
                            onPollingRateChange = { pollingRate = it },
                            deadZone = deadZone,
                            onDeadZoneChange = { deadZone = it },
                            accelFactor = accelFactor,
                            onAccelFactorChange = { accelFactor = it },
                            hapticTrackpad = hapticTrackpad,
                            onHapticTrackpadChange = { hapticTrackpad = it },
                            hapticIntensity = hapticIntensity,
                            onHapticIntensityChange = { hapticIntensity = it },
                            naturalScroll = naturalScroll,
                            onNaturalScrollChange = { naturalScroll = it },
                            dragLock = dragLock,
                            onDragLockChange = { dragLock = it },
                            pinchZoomEnabled = pinchZoomEnabled,
                            onPinchZoomEnabledChange = { pinchZoomEnabled = it },
                            pinchThreshold = pinchThreshold,
                            onPinchThresholdChange = { pinchThreshold = it },
                            zoomMode = zoomMode,
                            onZoomModeChange = { zoomMode = it },
                            fastScrollEnabled = fastScrollEnabled,
                            onFastScrollEnabledChange = { fastScrollEnabled = it },
                            fastScrollMultiplier = fastScrollMultiplier,
                            onFastScrollMultiplierChange = { fastScrollMultiplier = it },
                            language = appLanguage,
                            embedded = true
                        )
                    }

                    val keyboardSummary = if (appLanguage == AppLanguage.VIETNAMESE) {
                        "${pasteDelay}ms • Rung: ${if (hapticsEnabled) "Bật" else "Tắt"} • Âm: ${if (soundEffectsEnabled) "Bật" else "Tắt"}"
                    } else {
                        "${pasteDelay}ms • Haptics: ${if (hapticsEnabled) "On" else "Off"} • Sound: ${if (soundEffectsEnabled) "On" else "Off"}"
                    }

                    CollapsibleSettingsCard(
                        title = PocketStrings.settingsSectionKeyboardTitle(appLanguage),
                        subtitle = keyboardSummary,
                        expanded = expandedControlSection == CONTROL_SECTION_KEYBOARD,
                        onToggle = { toggleControlSection(CONTROL_SECTION_KEYBOARD) },
                        icon = Icons.Default.Keyboard,
                        language = appLanguage
                    ) {
                        KeyboardSettingsSection(
                            pasteDelay = pasteDelay,
                            onPasteDelayChange = { pasteDelay = it },
                            keyboardHaptics = keyboardHaptics,
                            onKeyboardHapticsChange = { keyboardHaptics = it },
                            hapticsEnabled = hapticsEnabled,
                            onHapticsEnabledChange = { hapticsEnabled = it },
                            soundEffectsEnabled = soundEffectsEnabled,
                            onSoundEffectsEnabledChange = { soundEffectsEnabled = it },
                            language = appLanguage,
                            embedded = true
                        )
                    }

                    val handednessLabel = if (oneHandHandedness == "Right") {
                        PocketStrings.oneHandRightHand(appLanguage)
                    } else {
                        PocketStrings.oneHandLeftHand(appLanguage)
                    }
                    val oneHandSummary = "$handednessLabel • ${oneHandSeekStep}s • ${String.format(Locale.US, "%.1f", oneHandScrollSens)}×"

                    CollapsibleSettingsCard(
                        title = PocketStrings.settingsSectionOneHandTitle(appLanguage),
                        subtitle = oneHandSummary,
                        expanded = expandedControlSection == CONTROL_SECTION_ONE_HAND,
                        onToggle = { toggleControlSection(CONTROL_SECTION_ONE_HAND) },
                        icon = Icons.Default.PanTool,
                        language = appLanguage
                    ) {
                        OneHandSettingsSection(
                            oneHandHandedness = oneHandHandedness,
                            onOneHandHandednessChange = { oneHandHandedness = it },
                            oneHandSeekStep = oneHandSeekStep,
                            onOneHandSeekStepChange = { oneHandSeekStep = it },
                            oneHandScrollSens = oneHandScrollSens,
                            onOneHandScrollSensChange = { oneHandScrollSens = it },
                            language = appLanguage,
                            embedded = true
                        )
                    }

                    val gamepadSummary = "L ${(gpLeftDeadzone * 100).toInt()}% • R ${(gpRightDeadzone * 100).toInt()}%" +
                        if (gpInvertY) {
                            if (appLanguage == AppLanguage.VIETNAMESE) " • Đảo Y" else " • Invert Y"
                        } else {
                            ""
                        }

                    CollapsibleSettingsCard(
                        title = PocketStrings.settingsSectionGamepadTitle(appLanguage),
                        subtitle = gamepadSummary,
                        expanded = expandedControlSection == CONTROL_SECTION_GAMEPAD,
                        onToggle = { toggleControlSection(CONTROL_SECTION_GAMEPAD) },
                        icon = Icons.Default.SportsEsports,
                        language = appLanguage
                    ) {
                        GamepadSettingsSection(
                            gpLeftDeadzone = gpLeftDeadzone,
                            onGpLeftDeadzoneChange = { gpLeftDeadzone = it },
                            gpLeftSens = gpLeftSens,
                            onGpLeftSensChange = { gpLeftSens = it },
                            gpLeftCurve = gpLeftCurve,
                            onGpLeftCurveChange = { gpLeftCurve = it },
                            gpRightDeadzone = gpRightDeadzone,
                            onGpRightDeadzoneChange = { gpRightDeadzone = it },
                            gpRightSens = gpRightSens,
                            onGpRightSensChange = { gpRightSens = it },
                            gpRightCurve = gpRightCurve,
                            onGpRightCurveChange = { gpRightCurve = it },
                            gpTriggerSens = gpTriggerSens,
                            onGpTriggerSensChange = { gpTriggerSens = it },
                            gpInvertY = gpInvertY,
                            onGpInvertYChange = { gpInvertY = it },
                            language = appLanguage,
                            embedded = true
                        )
                    }
                }

                SETTINGS_TAB_SYSTEM -> {
                    SettingsTelemetryBanner(
                        hostName = hostName,
                        pollingRate = pollingRate,
                        language = appLanguage
                    )

                    UsageStatsSettingsSection(
                        language = appLanguage
                    )

                    VisibleModesSection(
                        modeKeyboardVisible = modeKeyboardVisible,
                        onModeKeyboardVisibleChange = { handleModeVisibilityChange(it) { modeKeyboardVisible = it } },
                        modeMouseVisible = modeMouseVisible,
                        onModeMouseVisibleChange = { handleModeVisibilityChange(it) { modeMouseVisible = it } },
                        modeGamepadVisible = modeGamepadVisible,
                        onModeGamepadVisibleChange = { handleModeVisibilityChange(it) { modeGamepadVisible = it } },
                        modePresenterVisible = modePresenterVisible,
                        onModePresenterVisibleChange = { handleModeVisibilityChange(it) { modePresenterVisible = it } },
                        modeOneHandVisible = modeOneHandVisible,
                        onModeOneHandVisibleChange = { handleModeVisibilityChange(it) { modeOneHandVisible = it } },
                        modeDrawVisible = modeDrawVisible,
                        onModeDrawVisibleChange = { handleModeVisibilityChange(it) { modeDrawVisible = it } },
                        language = appLanguage
                    )

                    ScreenBehaviorSettingsSection(
                        keepScreenAwake = keepScreenAwake,
                        onKeepScreenAwakeChange = { keepScreenAwake = it },
                        screenSleepTimeoutMinutes = screenSleepTimeoutMinutes,
                        onScreenSleepTimeoutMinutesChange = { screenSleepTimeoutMinutes = it },
                        language = appLanguage
                    )

                    AppUpdateSettingsSection(
                        autoCheckUpdates = autoCheckUpdates,
                        onAutoCheckUpdatesChange = { autoCheckUpdates = it },
                        language = appLanguage
                    )

                    DiagnosticsSummarySection(
                        hostName = hostName,
                        language = appLanguage
                    )

                    OutlinedButton(
                        onClick = resetAllSettings,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp),
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = TextSecondary
                        )
                    ) {
                        Icon(
                            imageVector = Icons.Default.RestartAlt,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp)
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Text(
                            text = PocketStrings.settingsReset(appLanguage),
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun SettingsTabButton(
    icon: ImageVector,
    label: String,
    isSelected: Boolean,
    language: AppLanguage,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Row(
        modifier = modifier
            .clip(RoundedCornerShape(8.dp))
            .background(if (isSelected) PrimaryContainer else Color.Transparent)
            .pocketClickable(
                onClickLabel = PocketStrings.a11ySelectSettingsTab(language, label),
                role = Role.Tab,
                enforceMinTouchTarget = true,
                onClick = onClick
            )
            .padding(horizontal = 6.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = if (isSelected) OnPrimaryContainer else TextSecondary,
            modifier = Modifier.size(15.dp)
        )
        Spacer(modifier = Modifier.width(5.dp))
        Text(
            text = label,
            fontSize = 11.5.sp,
            fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
            color = if (isSelected) OnPrimaryContainer else TextSecondary,
            maxLines = 1,
            softWrap = false,
            overflow = TextOverflow.Ellipsis
        )
    }
}
