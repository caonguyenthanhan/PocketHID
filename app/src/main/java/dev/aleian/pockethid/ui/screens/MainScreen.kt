package dev.aleian.pockethid.ui.screens

import android.Manifest
import android.bluetooth.BluetoothDevice
import android.content.res.Configuration
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.Gesture
import androidx.compose.material.icons.filled.Keyboard
import androidx.compose.material.icons.filled.Mouse
import androidx.compose.material.icons.filled.Slideshow
import androidx.compose.material.icons.filled.SportsEsports
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.material.icons.filled.TouchApp
import androidx.compose.material.icons.filled.WarningAmber
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.BridgeResult
import dev.aleian.pockethid.bridge.BtVoiceCommand
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.bridge.DesktopPairingPayload
import dev.aleian.pockethid.bridge.DesktopQrPairing
import dev.aleian.pockethid.bridge.QrPairingParseResult
import dev.aleian.pockethid.mapping.TextInjector
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.FocusLockController
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.time.SystemMonotonicClock
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.ui.components.QrScannerDialog
import dev.aleian.pockethid.ui.components.TopCommandBar
import dev.aleian.pockethid.ui.components.pocketClickable
import dev.aleian.pockethid.update.GitHubAppUpdater
import dev.aleian.pockethid.update.UpdateUiState
import dev.aleian.pockethid.voice.AndroidVoicePlatform
import dev.aleian.pockethid.voice.VoiceInputController
import dev.aleian.pockethid.voice.VoiceState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale
import dev.aleian.pockethid.ui.theme.AccentAmber
import dev.aleian.pockethid.ui.theme.DarkBg
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurface
import dev.aleian.pockethid.ui.theme.DarkSurfaceVariant
import dev.aleian.pockethid.ui.theme.ErrorContainer
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.TextMuted
import dev.aleian.pockethid.ui.theme.TextPrimary
import dev.aleian.pockethid.ui.theme.TextSecondary

private val CyanAccent = Color(0xFF00E5FF)

@Composable
fun MainScreen(
    transport: InputTransport?,
    pairedDevices: List<BluetoothDevice>,
    onConnectToDevice: (BluetoothDevice) -> Unit,
    onMakeDiscoverable: () -> Unit,
    onToggleOrientation: () -> Unit = {},
    pendingPairingUri: String? = null,
    onConsumePendingPairingUri: () -> Unit = {}
) {
    val configuration = LocalConfiguration.current
    val context = LocalContext.current
    val isLandscape = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
    val settings by SettingsRepository.settings.collectAsState()
    val drawingController = remember { dev.aleian.pockethid.drawing.DrawingController() }
    val updateState by GitHubAppUpdater.state.collectAsState()
    val updateBannerDismissed by GitHubAppUpdater.bannerDismissed.collectAsState()

    LaunchedEffect(settings.autoCheckUpdates) {
        GitHubAppUpdater.cleanupOldApks(context)
        if (settings.autoCheckUpdates) {
            GitHubAppUpdater.checkForUpdate(context, force = false)
        }
    }

    val connectionState by (transport?.connectionState?.collectAsState()
        ?: remember { mutableStateOf(ConnectionState.Disconnected) })
    val snackbarHostState = remember { SnackbarHostState() }
    var showSettingsScreen by rememberSaveable { mutableStateOf(false) }
    var showQrScannerDialog by rememberSaveable { mutableStateOf(false) }

    val currentTransport by rememberUpdatedState(transport)
    val currentConnectionState by rememberUpdatedState(connectionState)
    val currentIsLandscape by rememberUpdatedState(isLandscape)
    val currentShowSettings by rememberUpdatedState(showSettingsScreen)
    val currentPairedDevices by rememberUpdatedState(pairedDevices)
    val currentOnConnectToDevice by rememberUpdatedState(onConnectToDevice)

    // Keep Zero-Setup Bluetooth RFCOMM Voice Bridge synchronized with active HID host
    LaunchedEffect(connectionState) {
        when (val state = connectionState) {
            is ConnectionState.Connected -> BluetoothVoiceBridge.syncWithHostDevice(state.device)
            is ConnectionState.Disconnected, is ConnectionState.Error -> BluetoothVoiceBridge.syncWithHostDevice(null)
            is ConnectionState.Connecting, is ConnectionState.Disconnecting -> Unit
        }
    }

    DisposableEffect(Unit) {
        onDispose {
            BluetoothVoiceBridge.disconnect()
        }
    }

    // Global PC-to-Phone Bluetooth Voice Trigger (works on ANY screen of PocketHID)
    val btVoiceScope = rememberCoroutineScope()
    val btVoicePlatform = remember(context) { AndroidVoicePlatform(context) }
    val btVoiceController = remember(btVoicePlatform) { VoiceInputController(btVoicePlatform) }
    val btVoiceState by btVoiceController.state.collectAsState()
    val btVoiceTranscript by btVoiceController.transcript.collectAsState()
    val btPartialTranscript by btVoiceController.partialTranscript.collectAsState()
    var isBtVoiceSessionActive by remember { mutableStateOf(false) }
    var pendingBtVoiceLocale by remember { mutableStateOf<String?>(null) }
    var lastBtPartialSentMs by remember { mutableLongStateOf(0L) }
    var lastBtPartialSentText by remember { mutableStateOf("") }

    fun showGlobalVoiceFeedback(message: String, longDuration: Boolean = false) {
        if (!currentIsLandscape && !currentShowSettings) {
            btVoiceScope.launch {
                snackbarHostState.currentSnackbarData?.dismiss()
                snackbarHostState.showSnackbar(
                    message,
                    duration = if (longDuration) SnackbarDuration.Long else SnackbarDuration.Short
                )
            }
        } else {
            val toastLen = if (longDuration) android.widget.Toast.LENGTH_LONG else android.widget.Toast.LENGTH_SHORT
            android.widget.Toast.makeText(context, message, toastLen).show()
        }
    }

    fun applyQrPairing(payload: DesktopPairingPayload) {
        val currentSettings = SettingsRepository.settings.value
        val lang = currentSettings.language
        val hasLan = payload.lanHost != null && payload.lanToken != null

        // 1. Match & auto-connect bonded Bluetooth device (triggers BT HID + BluetoothVoiceBridge)
        val matchedDevice = DesktopQrPairing.findMatchingBondedDevice(
            payload = payload,
            bondedDevices = currentPairedDevices
        )
        if (matchedDevice != null) {
            currentOnConnectToDevice(matchedDevice)
        }

        // 2. Sync & persist LAN Companion Bridge config and verify/register asynchronously
        if (hasLan) {
            val host = payload.lanHost!!
            val port = payload.lanPort
            val token = payload.lanToken!!
            SettingsRepository.updateSettings(
                currentSettings.copy(
                    desktopBridgeEnabled = true,
                    desktopBridgeHost = host,
                    desktopBridgePort = port,
                    desktopBridgeToken = token
                )
            )
            val deviceName = android.os.Build.MODEL?.takeIf { it.isNotBlank() } ?: "Android"
            btVoiceScope.launch {
                val health = DesktopLanBridgeClient.checkHealth(host, port, token)
                val reg = DesktopLanBridgeClient.registerPhoneMic(host, port, token, deviceName)
                if (health is BridgeResult.Failure && reg is BridgeResult.Failure && matchedDevice == null) {
                    showGlobalVoiceFeedback(
                        PocketStrings.qrLanVerifyWarning(lang, payload.pcName, health.reason),
                        longDuration = true
                    )
                }
            }
        }

        // 3. Bilingual sync status feedback
        val feedback = when {
            matchedDevice != null && hasLan -> PocketStrings.qrSyncedBtAndLan(lang, payload.pcName)
            hasLan && matchedDevice == null -> PocketStrings.qrSyncedLanNeedBt(lang, payload.pcName)
            matchedDevice != null -> PocketStrings.qrConnectingBtOnly(lang, payload.pcName)
            else -> PocketStrings.qrBtNotPairedYet(lang, payload.pcName)
        }
        showGlobalVoiceFeedback(feedback, longDuration = true)
    }

    // Handle pockethid://pair?... deep links from the phone's built-in Camera app
    LaunchedEffect(pendingPairingUri) {
        val rawUri = pendingPairingUri ?: return@LaunchedEffect
        var waitedMs = 0L
        while (currentTransport == null && waitedMs < 800L) {
            delay(50L)
            waitedMs += 50L
        }
        onConsumePendingPairingUri()
        when (val parsed = DesktopQrPairing.parse(rawUri)) {
            is QrPairingParseResult.Valid -> {
                dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                    dev.aleian.pockethid.audio.AudioEvent.CONNECTED
                )
                if (SettingsRepository.settings.value.hapticsEnabled) {
                    dev.aleian.pockethid.haptic.HapticFeedbackManager.play(
                        dev.aleian.pockethid.haptic.HapticEvent.CONNECTED
                    )
                }
                applyQrPairing(parsed.payload)
            }
            is QrPairingParseResult.Invalid -> {
                val lang = SettingsRepository.settings.value.language
                showGlobalVoiceFeedback(
                    PocketStrings.qrInvalidBanner(lang, parsed.reason),
                    longDuration = true
                )
            }
        }
    }

    DisposableEffect(btVoiceController) {
        onDispose {
            btVoiceController.cleanup()
        }
    }

    val btVoicePermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { isGranted ->
        val localeToStart = pendingBtVoiceLocale
        pendingBtVoiceLocale = null
        if (isGranted && localeToStart != null) {
            isBtVoiceSessionActive = true
            lastBtPartialSentText = ""
            dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                dev.aleian.pockethid.audio.AudioEvent.VOICE_LISTENING_STARTED
            )
            if (SettingsRepository.settings.value.hapticsEnabled) {
                dev.aleian.pockethid.haptic.HapticFeedbackManager.play(
                    dev.aleian.pockethid.haptic.HapticEvent.ACTION_ACCEPTED
                )
            }
            btVoiceController.startListening(localeToStart)
            btVoiceScope.launch {
                if (btVoiceController.state.value == VoiceState.LISTENING) {
                    BluetoothVoiceBridge.sendStatus("listening")
                } else {
                    isBtVoiceSessionActive = false
                    BluetoothVoiceBridge.sendStatus("error", error = "Speech recognizer unavailable")
                }
            }
        } else if (!isGranted && localeToStart != null) {
            btVoiceScope.launch {
                BluetoothVoiceBridge.sendStatus("error", error = "Cần cấp quyền Micro trên ĐT")
            }
        }
    }

    LaunchedEffect(btVoiceController) {
        BluetoothVoiceBridge.incomingCommands.collect { command ->
            when (command) {
                is BtVoiceCommand.StartVoice -> {
                    val currentSettings = SettingsRepository.settings.value
                    val locale = when (command.language.lowercase(Locale.ROOT)) {
                        "vi", "vi-vn" -> "vi-VN"
                        "en", "en-us" -> "en-US"
                        else -> if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                    }
                    if (!btVoicePlatform.checkAudioPermission()) {
                        pendingBtVoiceLocale = locale
                        btVoiceScope.launch {
                            BluetoothVoiceBridge.sendStatus(
                                state = "error",
                                error = "Cần cấp quyền Micro trên ĐT"
                            )
                        }
                        btVoicePermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                        return@collect
                    }
                    isBtVoiceSessionActive = true
                    lastBtPartialSentText = ""
                    val started = withContext(Dispatchers.Main.immediate) {
                        dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                            dev.aleian.pockethid.audio.AudioEvent.VOICE_LISTENING_STARTED
                        )
                        if (currentSettings.hapticsEnabled) {
                            dev.aleian.pockethid.haptic.HapticFeedbackManager.play(
                                dev.aleian.pockethid.haptic.HapticEvent.ACTION_ACCEPTED
                            )
                        }
                        if (btVoiceController.state.value == VoiceState.LISTENING ||
                            btVoiceController.state.value == VoiceState.PROCESSING
                        ) {
                            btVoiceController.cancel()
                        }
                        btVoiceController.startListening(locale)
                        btVoiceController.state.value == VoiceState.LISTENING
                    }
                    if (started) {
                        BluetoothVoiceBridge.sendStatus("listening")
                    } else {
                        isBtVoiceSessionActive = false
                        BluetoothVoiceBridge.sendStatus(
                            state = "error",
                            error = "Speech recognizer unavailable"
                        )
                    }
                }
                BtVoiceCommand.StopVoice -> {
                    isBtVoiceSessionActive = false
                    withContext(Dispatchers.Main.immediate) {
                        btVoiceController.cancel()
                    }
                    BluetoothVoiceBridge.sendStatus("idle")
                }
            }
        }
    }

    LaunchedEffect(isBtVoiceSessionActive, btVoiceState, btPartialTranscript) {
        if (!isBtVoiceSessionActive || btVoiceState != VoiceState.LISTENING || btPartialTranscript.isBlank()) {
            if (btVoiceState != VoiceState.LISTENING) {
                lastBtPartialSentText = ""
            }
            return@LaunchedEffect
        }
        val textToSend = btPartialTranscript
        if (textToSend == lastBtPartialSentText) return@LaunchedEffect

        val now = SystemMonotonicClock.elapsedRealtimeMs()
        val elapsed = now - lastBtPartialSentMs
        if (elapsed < 250L) {
            delay(250L - elapsed)
        }
        if (!isBtVoiceSessionActive || btVoiceState != VoiceState.LISTENING) return@LaunchedEffect

        lastBtPartialSentMs = SystemMonotonicClock.elapsedRealtimeMs()
        lastBtPartialSentText = textToSend
        BluetoothVoiceBridge.sendStatus(
            state = "listening",
            partialText = textToSend
        )
    }

    LaunchedEffect(btVoiceState) {
        if (!isBtVoiceSessionActive && btVoiceState == VoiceState.IDLE) return@LaunchedEffect
        val currentSettings = SettingsRepository.settings.value
        val currentLang = currentSettings.language
        val isVi = currentLang == AppLanguage.VIETNAMESE

        when (btVoiceState) {
            VoiceState.LISTENING -> Unit
            VoiceState.PROCESSING -> {
                if (isBtVoiceSessionActive) {
                    BluetoothVoiceBridge.sendStatus("processing")
                }
            }
            VoiceState.RESULT -> {
                dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                    dev.aleian.pockethid.audio.AudioEvent.VOICE_RESULT
                )
                val transcript = btVoiceController.transcript.value.trim()
                val wasSessionActive = isBtVoiceSessionActive
                isBtVoiceSessionActive = false
                btVoiceController.cancel()

                if (transcript.isNotBlank()) {
                    btVoiceScope.launch {
                        val sentViaBtRfcomm = BluetoothVoiceBridge.sendUnicodeText(
                            text = transcript,
                            autoCommands = true
                        )
                        if (sentViaBtRfcomm) {
                            BluetoothVoiceBridge.sendStatus("idle")
                            showGlobalVoiceFeedback(PocketStrings.oneHandVoiceLanSent(currentLang))
                        } else {
                            val activeTransport = currentTransport
                            val btHidReady = currentConnectionState is ConnectionState.Connected ||
                                activeTransport?.isConnected == true
                            if (btHidReady && activeTransport != null) {
                                val formatted = TextInjector.formatDictationText(
                                    rawText = transcript,
                                    appendTrailingSpace = currentSettings.voiceAppendTrailingSpace
                                )
                                if (formatted.isNotEmpty()) {
                                    TextInjector.injectText(
                                        text = formatted,
                                        transport = activeTransport,
                                        pasteDelayMs = currentSettings.pasteDelayMs
                                    )
                                }
                                showGlobalVoiceFeedback(transcript.take(36))
                            }
                            if (wasSessionActive) {
                                BluetoothVoiceBridge.sendStatus("idle")
                            }
                        }
                    }
                } else if (wasSessionActive) {
                    btVoiceScope.launch {
                        BluetoothVoiceBridge.sendStatus("idle")
                    }
                }
            }
            VoiceState.ERROR -> {
                dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                    dev.aleian.pockethid.audio.AudioEvent.VOICE_ERROR
                )
                dev.aleian.pockethid.haptic.HapticFeedbackManager.play(
                    dev.aleian.pockethid.haptic.HapticEvent.ERROR
                )
                val errMsg = if (!btVoicePlatform.checkAudioPermission()) {
                    if (isVi) "Cần cấp quyền Micro trên ĐT" else "Mic permission denied"
                } else if (btVoiceTranscript.isEmpty()) {
                    if (isVi) "Không nghe rõ (Thử lại)" else "No speech detected"
                } else {
                    if (isVi) "Lỗi nhận dạng giọng nói" else "Recognition error"
                }
                val wasSessionActive = isBtVoiceSessionActive
                isBtVoiceSessionActive = false
                btVoiceController.cancel()
                if (wasSessionActive) {
                    btVoiceScope.launch {
                        BluetoothVoiceBridge.sendStatus("error", error = errMsg)
                    }
                    showGlobalVoiceFeedback(errMsg)
                }
            }
            VoiceState.UNAVAILABLE -> {
                val wasSessionActive = isBtVoiceSessionActive
                isBtVoiceSessionActive = false
                if (wasSessionActive) {
                    btVoiceScope.launch {
                        BluetoothVoiceBridge.sendStatus("error", error = "Voice unavailable")
                    }
                    showGlobalVoiceFeedback(if (isVi) "Giọng nói không khả dụng" else "Voice unavailable")
                }
            }
            VoiceState.IDLE -> {
                if (isBtVoiceSessionActive) {
                    isBtVoiceSessionActive = false
                    btVoiceScope.launch {
                        BluetoothVoiceBridge.sendStatus("idle")
                    }
                }
            }
        }
    }

    if (showQrScannerDialog) {
        QrScannerDialog(
            language = settings.language,
            onDismiss = { showQrScannerDialog = false },
            onPaired = { payload ->
                showQrScannerDialog = false
                applyQrPairing(payload)
            }
        )
    }

    // When the phone is turned horizontally, launch the Landscape Command Deck
    if (isLandscape) {
        LandscapeDeckScreen(
            transport = transport,
            pairedDevices = pairedDevices,
            onConnectToDevice = onConnectToDevice,
            onMakeDiscoverable = onMakeDiscoverable,
            onExitLandscape = onToggleOrientation,
            onToggleOrientation = onToggleOrientation,
            drawingController = drawingController,
            onScanQrClick = { showQrScannerDialog = true }
        )
        return
    }

    var previousState by remember { mutableStateOf<ConnectionState?>(null) }

    // Automatic push notification feedback via Snackbar
    LaunchedEffect(connectionState) {
        val prev = previousState
        previousState = connectionState

        if (prev != null && prev != connectionState) {
            val lang = SettingsRepository.settings.value.language
            when (val current = connectionState) {
                is ConnectionState.Connected -> {
                    val name = current.device.name ?: current.device.address
                    dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.CONNECTED)
                    dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.CONNECTED)
                    snackbarHostState.showSnackbar(PocketStrings.snackbarConnected(lang, name))
                }
                is ConnectionState.Error -> {
                    dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.ERROR)
                    dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.ERROR)
                    snackbarHostState.showSnackbar(PocketStrings.snackbarError(lang, current.message), duration = SnackbarDuration.Long)
                }
                is ConnectionState.Disconnected -> {
                    FocusLockController.reset()
                    if (prev is ConnectionState.Connected) {
                        dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.DISCONNECTED)
                        dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.DISCONNECTED)
                        val name = (prev as ConnectionState.Connected).device.name ?: "Host"
                        snackbarHostState.showSnackbar(PocketStrings.snackbarDisconnected(lang, name))
                    } else if (prev is ConnectionState.Connecting) {
                        dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.ERROR)
                        dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.ERROR)
                        snackbarHostState.showSnackbar(PocketStrings.snackbarConnectFailed(lang))
                    }
                }
                is ConnectionState.Connecting -> {
                    val name = current.device?.name ?: "Host"
                    snackbarHostState.showSnackbar(PocketStrings.snackbarConnecting(lang, name))
                }
                is ConnectionState.Disconnecting -> {}
            }
        }
    }

    var selectedTab by rememberSaveable { mutableIntStateOf(0) } // 0: Keyboard, 1: Mouse, 2: Gamepad, 3: Presenter, 4: One-Hand, 5: Draw
    
    LaunchedEffect(settings) {
        val isCurrentTabVisible = when (selectedTab) {
            0 -> settings.modeKeyboardVisible
            1 -> settings.modeMouseVisible
            2 -> settings.modeGamepadVisible
            3 -> settings.modePresenterVisible
            4 -> settings.modeOneHandVisible
            5 -> settings.modeDrawVisible
            else -> false
        }
        if (!isCurrentTabVisible) {
            val firstVisible = listOf(
                0 to settings.modeKeyboardVisible,
                1 to settings.modeMouseVisible,
                2 to settings.modeGamepadVisible,
                3 to settings.modePresenterVisible,
                4 to settings.modeOneHandVisible,
                5 to settings.modeDrawVisible
            ).firstOrNull { it.second }?.first ?: 0
            
            val resolved = FocusLockController.resolveModeSwitch(selectedTab, firstVisible)
            selectedTab = resolved
        }
    }

    var isDrawModesExpanded by rememberSaveable { mutableStateOf(false) }
    val isFocusLocked by FocusLockController.isLocked.collectAsState()
    var showPairingSheet by rememberSaveable { mutableStateOf(false) }
    var showDiagnosticsSheet by rememberSaveable { mutableStateOf(false) }
    var showCommandPalette by rememberSaveable { mutableStateOf(false) }

    if (showSettingsScreen) {
        SettingsScreen(
            transport = transport,
            onBack = { showSettingsScreen = false },
            onScanQrClick = { showQrScannerDialog = true }
        )
        return
    }

    Scaffold(
        modifier = Modifier
            .fillMaxSize()
            .background(DarkBg)
            .statusBarsPadding()
            .navigationBarsPadding(),
        containerColor = DarkBg,
        snackbarHost = {
            SnackbarHost(hostState = snackbarHostState) { data ->
                Snackbar(
                    containerColor = DarkSurfaceVariant,
                    contentColor = TextPrimary,
                    shape = RoundedCornerShape(10.dp)
                ) {
                    Text(data.visuals.message, fontSize = 13.sp)
                }
            }
        },
        topBar = {
            Column {
                TopCommandBar(
                    connectionState = connectionState,
                    hapticEnabled = settings.keyboardHaptics,
                    onRotateClick = onToggleOrientation,
                    onHostClick = { showPairingSheet = true },
                    onToggleHaptic = {
                        SettingsRepository.updateSettings(
                            settings.copy(keyboardHaptics = !settings.keyboardHaptics)
                        )
                    },
                    onDiagnosticsClick = { showDiagnosticsSheet = true },
                    onSettingsClick = { showSettingsScreen = true },
                    onSearchClick = { showCommandPalette = true },
                    isFocusLocked = isFocusLocked,
                    onToggleFocusLock = { FocusLockController.toggle() }
                )

                // Inline Contextual Alert Banners
                val lang = settings.language
                val availableRelease = (updateState as? UpdateUiState.Available)?.release
                AnimatedVisibility(
                    visible = availableRelease != null && !updateBannerDismissed,
                    enter = fadeIn(),
                    exit = fadeOut()
                ) {
                    if (availableRelease != null) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 4.dp)
                                .clip(RoundedCornerShape(8.dp))
                                .background(CyanAccent.copy(alpha = 0.12f))
                                .border(1.dp, CyanAccent.copy(alpha = 0.6f), RoundedCornerShape(8.dp))
                                .padding(start = 12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Row(
                                modifier = Modifier
                                    .weight(1f)
                                    .pocketClickable(
                                        onClickLabel = PocketStrings.bannerUpdateAvailable(lang, availableRelease.tagName)
                                    ) {
                                        showSettingsScreen = true
                                    }
                                    .padding(vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Icon(
                                    imageVector = Icons.Default.SystemUpdate,
                                    contentDescription = null,
                                    tint = CyanAccent,
                                    modifier = Modifier.size(16.dp)
                                )
                                Spacer(modifier = Modifier.width(8.dp))
                                Text(
                                    text = PocketStrings.bannerUpdateAvailable(lang, availableRelease.tagName),
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = TextPrimary,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                            Box(
                                modifier = Modifier
                                    .pocketClickable(onClickLabel = PocketStrings.a11yDismissUpdateBanner(lang)) {
                                        GitHubAppUpdater.dismissBanner()
                                    },
                                contentAlignment = Alignment.Center
                            ) {
                                Icon(
                                    imageVector = Icons.Default.Close,
                                    contentDescription = PocketStrings.a11yDismissUpdateBanner(lang),
                                    tint = TextSecondary,
                                    modifier = Modifier.size(16.dp)
                                )
                            }
                        }
                    }
                }
                AnimatedVisibility(
                    visible = connectionState !is ConnectionState.Connected,
                    enter = fadeIn(),
                    exit = fadeOut()
                ) {
                    when (val state = connectionState) {
                        is ConnectionState.Disconnected -> {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 4.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(DarkSurfaceVariant)
                                    .border(1.dp, DarkBorder, RoundedCornerShape(8.dp))
                                    .pocketClickable(onClickLabel = PocketStrings.a11yOpenHostPairing(lang)) {
                                        showPairingSheet = true
                                    }
                                    .padding(horizontal = 12.dp, vertical = 8.dp),
                                contentAlignment = Alignment.CenterStart
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween
                                ) {
                                    Row(
                                        modifier = Modifier.weight(1f),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Icon(
                                            imageVector = Icons.Default.WarningAmber,
                                            contentDescription = null,
                                            tint = AccentAmber,
                                            modifier = Modifier.size(16.dp)
                                        )
                                        Spacer(modifier = Modifier.width(8.dp))
                                        Text(
                                            text = PocketStrings.noHostConnectedPrompt(lang),
                                            fontSize = 11.sp,
                                            color = TextSecondary
                                        )
                                    }
                                    Text(
                                        text = PocketStrings.btnConnect(lang),
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = PrimaryBlue
                                    )
                                }
                            }
                        }

                        is ConnectionState.Connecting -> {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 4.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(DarkSurfaceVariant)
                                    .border(1.dp, PrimaryBlue.copy(alpha = 0.5f), RoundedCornerShape(8.dp))
                                    .padding(horizontal = 12.dp, vertical = 8.dp)
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Icon(
                                        imageVector = Icons.Default.Sync,
                                        contentDescription = null,
                                        tint = PrimaryBlue,
                                        modifier = Modifier.size(16.dp)
                                    )
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Text(
                                        text = PocketStrings.bannerConnecting(lang, state.device?.name ?: "Host"),
                                        fontSize = 11.sp,
                                        color = PrimaryBlue
                                    )
                                }
                            }
                        }

                        is ConnectionState.Error -> {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 4.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(ErrorContainer.copy(alpha = 0.25f))
                                    .border(1.dp, Color(0xFFEF4444).copy(alpha = 0.5f), RoundedCornerShape(8.dp))
                                    .pocketClickable(onClickLabel = PocketStrings.a11yOpenHostPairing(lang)) {
                                        showPairingSheet = true
                                    }
                                    .padding(horizontal = 12.dp, vertical = 8.dp),
                                contentAlignment = Alignment.CenterStart
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween
                                ) {
                                    Row(
                                        modifier = Modifier.weight(1f),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Icon(
                                            imageVector = Icons.Default.ErrorOutline,
                                            contentDescription = null,
                                            tint = Color(0xFFEF4444),
                                            modifier = Modifier.size(16.dp)
                                        )
                                        Spacer(modifier = Modifier.width(8.dp))
                                        Text(
                                            text = state.message,
                                            fontSize = 11.sp,
                                            color = Color(0xFFEF4444)
                                        )
                                    }
                                    Text(
                                        text = PocketStrings.btnRetry(lang),
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = TextPrimary
                                    )
                                }
                            }
                        }

                        else -> {}
                    }
                }
            }
        },
        bottomBar = {
            if (selectedTab == 5 && !isDrawModesExpanded) {
                androidx.compose.material3.Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(30.dp)
                        .pocketClickable(
                            onClickLabel = PocketStrings.a11ySwitchMode(
                                settings.language,
                                PocketStrings.navDraw(settings.language)
                            ),
                            enforceMinTouchTarget = false
                        ) {
                            if (!isFocusLocked) {
                                isDrawModesExpanded = true
                            }
                        },
                    color = DarkSurface,
                    border = androidx.compose.foundation.BorderStroke(0.5.dp, DarkBorder)
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Default.Gesture,
                                contentDescription = null,
                                tint = CyanAccent,
                                modifier = Modifier.size(13.dp)
                            )
                            Text(
                                text = "DRAW TABLET (FULL SCREEN)",
                                color = TextSecondary,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.SemiBold,
                                letterSpacing = 0.5.sp
                            )
                        }
                        if (isFocusLocked) {
                            Text(
                                text = "🔒 FOCUS",
                                color = CyanAccent,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold
                            )
                        } else {
                            Text(
                                text = "MODES ⌃",
                                color = PrimaryBlue,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                }
            } else {
                val showNavLabels = configuration.screenWidthDp >= 360
                val onSelectTab: (Int) -> Unit = { targetIndex ->
                    val resolved = FocusLockController.resolveModeSwitch(selectedTab, targetIndex)
                    if (resolved != selectedTab) {
                        selectedTab = resolved
                        dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.MODE_CHANGED)
                        dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.MODE_CHANGED)
                    }
                    isDrawModesExpanded = false
                }

                NavigationBar(
                    containerColor = DarkSurface,
                    tonalElevation = 0.dp
                ) {
                    val navItemColors = NavigationBarItemDefaults.colors(
                        selectedIconColor = CyanAccent,
                        selectedTextColor = CyanAccent,
                        unselectedIconColor = if (isFocusLocked) TextMuted.copy(alpha = 0.4f) else TextMuted,
                        unselectedTextColor = if (isFocusLocked) TextMuted.copy(alpha = 0.4f) else TextMuted,
                        indicatorColor = CyanAccent.copy(alpha = 0.16f)
                    )

                    if (settings.modeKeyboardVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 0,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(0) },
                            icon = { Icon(Icons.Default.Keyboard, contentDescription = "Keyboard") },
                            label = {
                                Text(
                                    text = PocketStrings.navKeyboard(settings.language),
                                    fontWeight = if (selectedTab == 0) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                    if (settings.modeMouseVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 1,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(1) },
                            icon = { Icon(Icons.Default.Mouse, contentDescription = "Mouse") },
                            label = {
                                Text(
                                    text = PocketStrings.navMouse(settings.language),
                                    fontWeight = if (selectedTab == 1) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                    if (settings.modeGamepadVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 2,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(2) },
                            icon = { Icon(Icons.Default.SportsEsports, contentDescription = "Gamepad") },
                            label = {
                                Text(
                                    text = PocketStrings.navGamepad(settings.language),
                                    fontWeight = if (selectedTab == 2) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                    if (settings.modePresenterVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 3,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(3) },
                            icon = { Icon(Icons.Default.Slideshow, contentDescription = "Presenter") },
                            label = {
                                Text(
                                    text = PocketStrings.navPresenter(settings.language),
                                    fontWeight = if (selectedTab == 3) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                    if (settings.modeOneHandVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 4,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(4) },
                            icon = { Icon(Icons.Default.TouchApp, contentDescription = "1-Hand") },
                            label = {
                                Text(
                                    text = PocketStrings.navOneHand(settings.language),
                                    fontWeight = if (selectedTab == 4) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                    if (settings.modeDrawVisible) {
                        NavigationBarItem(
                            selected = selectedTab == 5,
                            alwaysShowLabel = showNavLabels,
                            onClick = { onSelectTab(5) },
                            icon = { Icon(Icons.Default.Gesture, contentDescription = "Draw") },
                            label = {
                                Text(
                                    text = PocketStrings.navDraw(settings.language),
                                    fontWeight = if (selectedTab == 5) FontWeight.Bold else FontWeight.Medium,
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    softWrap = false,
                                    overflow = TextOverflow.Ellipsis
                                )
                            },
                            colors = navItemColors
                        )
                    }
                }
            }
        }
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
        ) {
            when (selectedTab) {
                0 -> KeyboardScreen(
                    transport = transport,
                    connectionState = connectionState
                )
                1 -> MouseScreen(
                    transport = transport,
                    connectionState = connectionState,
                    onPairClick = { showPairingSheet = true },
                    onHostInfoClick = { showDiagnosticsSheet = true },
                    onSettingsClick = { showSettingsScreen = true }
                )
                2 -> GamepadScreen(
                    transport = transport,
                    connectionState = connectionState,
                    onOpenDiagnostics = { showDiagnosticsSheet = true }
                )
                3 -> PresenterScreen(transport = transport)
                4 -> OneHandScreen(
                    transport = transport,
                    connectionState = connectionState,
                    onScanQrClick = { showQrScannerDialog = true }
                )
                5 -> DrawingScreen(
                    controller = drawingController,
                    transport = transport,
                    hostOs = settings.hostOs,
                    isFocusLocked = isFocusLocked
                )
            }
        }

        if (showPairingSheet) {
            PairingSheet(
                transport = transport,
                onDismiss = { showPairingSheet = false },
                pairedDevices = pairedDevices,
                onSelectDevice = { device ->
                    showPairingSheet = false
                    onConnectToDevice(device)
                },
                onMakeDiscoverable = onMakeDiscoverable,
                onOpenSettings = {
                    showPairingSheet = false
                    showSettingsScreen = true
                },
                onScanQrClick = {
                    showPairingSheet = false
                    showQrScannerDialog = true
                }
            )
        }

        if (showDiagnosticsSheet) {
            DiagnosticsSheet(
                connectionState = connectionState,
                transport = transport,
                onDismiss = { showDiagnosticsSheet = false }
            )
        }

        if (showCommandPalette) {
            CommandPaletteSheet(
                transport = transport,
                onDismiss = { showCommandPalette = false }
            )
        }
    }
}
