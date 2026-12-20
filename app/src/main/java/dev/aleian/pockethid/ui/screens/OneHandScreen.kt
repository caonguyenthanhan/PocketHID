package dev.aleian.pockethid.ui.screens

import android.Manifest
import android.os.Build
import android.speech.SpeechRecognizer
import android.view.HapticFeedbackConstants
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.automirrored.filled.VolumeDown
import androidx.compose.material.icons.automirrored.filled.VolumeMute
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.FastForward
import androidx.compose.material.icons.filled.FastRewind
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.KeyboardVoice
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.filled.Tv
import androidx.compose.material3.Icon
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.aleian.pockethid.action.ActionDispatcher
import dev.aleian.pockethid.action.PocketAction
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.BridgeResult
import dev.aleian.pockethid.bridge.BtBridgeState
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.bridge.PhonePollCommand
import dev.aleian.pockethid.mapping.TextInjector
import dev.aleian.pockethid.mapping.VoiceAgentHidFallback
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.GlossarySyncHelper
import dev.aleian.pockethid.model.HidConstants
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.service.HidDeviceService
import dev.aleian.pockethid.stats.UsageStatsStore
import dev.aleian.pockethid.time.SystemMonotonicClock
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.ui.components.pocketClickable
import dev.aleian.pockethid.ui.theme.AccentAmber
import dev.aleian.pockethid.ui.theme.AccentRed
import dev.aleian.pockethid.ui.theme.CyanAccent
import dev.aleian.pockethid.ui.theme.DarkBg
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurface
import dev.aleian.pockethid.ui.theme.DarkSurfaceVariant
import dev.aleian.pockethid.ui.theme.OnPrimaryContainer
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.PrimaryContainer
import dev.aleian.pockethid.ui.theme.StatusConnected
import dev.aleian.pockethid.ui.theme.SurfaceCard
import dev.aleian.pockethid.ui.theme.SurfaceContainer
import dev.aleian.pockethid.ui.theme.SurfaceContainerHigh
import dev.aleian.pockethid.ui.theme.SurfaceContainerLowest
import dev.aleian.pockethid.ui.theme.TextMuted
import dev.aleian.pockethid.ui.theme.TextPrimary
import dev.aleian.pockethid.ui.theme.TextSecondary
import dev.aleian.pockethid.voice.AndroidVoicePlatform
import dev.aleian.pockethid.voice.VoiceInputController
import dev.aleian.pockethid.voice.VoiceState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale
import kotlin.math.abs

enum class OneHandSubMode {
    WEB,
    VIDEO
}

/**
 * Dedicated One-Hand Thumb Interaction Mode for PocketHID.
 * Allows effortless browsing and video playback control using primarily one thumb.
 */
@Composable
fun OneHandScreen(
    transport: InputTransport?,
    connectionState: ConnectionState,
    onScanQrClick: (() -> Unit)? = null,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val view = LocalView.current
    val scope = rememberCoroutineScope()
    val settings by SettingsRepository.settings.collectAsState()
    val lang = settings.language
    val isBtConnected = connectionState is ConnectionState.Connected || transport?.isConnected == true

    var subMode by rememberSaveable { mutableStateOf(OneHandSubMode.WEB) }
    var handedness by rememberSaveable { mutableStateOf(settings.oneHandHandedness) }

    // Transient HUD Banner feedback (e.g. "Scroll Down ↓", "Seek +10s ⏩")
    var feedbackText by remember { mutableStateOf("") }
    var feedbackTime by remember { mutableLongStateOf(0L) }
    var feedbackNonce by remember { mutableIntStateOf(0) }

    fun triggerFeedback(text: String, isLightHaptic: Boolean = true) {
        feedbackText = text
        feedbackTime = SystemMonotonicClock.elapsedRealtimeMs()
        feedbackNonce++
        if (isLightHaptic && settings.hapticsEnabled) {
            dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.ACTION_ACCEPTED)
        }
    }

    // Auto-dismiss HUD feedback after 1.4 seconds
    var isFeedbackVisible by remember { mutableStateOf(false) }
    LaunchedEffect(feedbackNonce, feedbackTime) {
        if (feedbackNonce > 0 && feedbackText.isNotEmpty()) {
            isFeedbackVisible = true
            delay(1400L)
            isFeedbackVisible = false
        } else {
            isFeedbackVisible = false
        }
    }

    // Hybrid Phone Mic Voice Controller
    val voicePlatform = remember(context) { AndroidVoicePlatform(context) }
    val voiceController = remember(voicePlatform) { VoiceInputController(voicePlatform) }
    val voiceState by voiceController.state.collectAsState()
    val voiceTranscript by voiceController.transcript.collectAsState()
    val partialTranscript by voiceController.partialTranscript.collectAsState()

    // Zero-Setup Bluetooth RFCOMM Voice Bridge status (preferred over LAN)
    val btBridgeState by BluetoothVoiceBridge.bridgeState.collectAsState()
    val btRemoteVoiceState by BluetoothVoiceBridge.remoteVoiceState.collectAsState()
    val btRemoteVoiceMode by BluetoothVoiceBridge.remoteVoiceMode.collectAsState()
    val btRemotePartialText by BluetoothVoiceBridge.remotePartialText.collectAsState()
    val isBtVoiceBridgeConnected = btBridgeState == BtBridgeState.CONNECTED

    // Hands-Free Desk Mic state ("1 tay cầm chuột PC + điện thoại đặt kế bên miệng")
    var isDeskMicArmed by rememberSaveable { mutableStateOf(false) }
    var isDeskMicSessionActive by remember { mutableStateOf(false) }
    var localVoiceMode by remember { mutableStateOf("dictation") }
    var isManualLocalDictation by remember { mutableStateOf(false) }
    var isSilentManualRestart by remember { mutableStateOf(false) }
    var pendingLocalAgentAfterPermission by remember { mutableStateOf(false) }
    var deskMicStatusError by remember { mutableStateOf<String?>(null) }
    var deskMicSetupWarning by remember { mutableStateOf(false) }
    var pendingArmDeskMicAfterPermission by remember { mutableStateOf(false) }
    var pendingBtMicPermissionOnly by remember { mutableStateOf(false) }
    var lastPartialSentMs by remember { mutableLongStateOf(0L) }
    var lastPartialSentText by remember { mutableStateOf("") }
    var activeVoiceSessionId by remember { mutableStateOf("") }
    var lastPartialChangedMs by remember { mutableLongStateOf(0L) }
    var lastObservedPartial by remember { mutableStateOf("") }

    fun effectiveLocalSilenceTimeoutMs(mode: String, configuredMs: Int): Long {
        val clamped = SettingsRepository.clampVoiceSilenceTimeoutMs(configuredMs)
        return when {
            mode.equals("agent", ignoreCase = true) -> {
                if (clamped == SettingsRepository.VOICE_SILENCE_MANUAL_MS) 1_100L
                else minOf(clamped.toLong(), 1_100L)
            }
            clamped == SettingsRepository.VOICE_SILENCE_MANUAL_MS -> 5_000L
            else -> clamped.toLong()
        }
    }

    fun registerLocalBridgeSession(sid: String) {
        val cur = SettingsRepository.settings.value
        val lanOk = cur.desktopBridgeEnabled &&
            DesktopLanBridgeClient.validateConfig(
                cur.desktopBridgeHost,
                cur.desktopBridgePort,
                cur.desktopBridgeToken
            ) == null
        if (BluetoothVoiceBridge.isConnected) {
            scope.launch { BluetoothVoiceBridge.sendStatus("listening", sessionId = sid) }
        } else if (lanOk) {
            scope.launch {
                DesktopLanBridgeClient.reportPhoneStatus(
                    host = cur.desktopBridgeHost,
                    port = cur.desktopBridgePort,
                    token = cur.desktopBridgeToken,
                    state = "listening",
                    sessionId = sid
                )
            }
        }
    }

    fun startLocalDictation() {
        localVoiceMode = "dictation"
        isManualLocalDictation = (settings.voiceSilenceTimeoutMs == SettingsRepository.VOICE_SILENCE_MANUAL_MS)
        isSilentManualRestart = false
        val sid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
        activeVoiceSessionId = sid
        val langCode = if (settings.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
        voiceController.startListening(
            langCode,
            effectiveLocalSilenceTimeoutMs("dictation", settings.voiceSilenceTimeoutMs)
        )
        if (voiceController.state.value == VoiceState.LISTENING) {
            registerLocalBridgeSession(sid)
        }
    }

    val isLanBridgeReady = settings.desktopBridgeEnabled &&
        DesktopLanBridgeClient.validateConfig(
            settings.desktopBridgeHost,
            settings.desktopBridgePort,
            settings.desktopBridgeToken
        ) == null

    LaunchedEffect(isBtVoiceBridgeConnected) {
        if (isBtVoiceBridgeConnected) {
            deskMicSetupWarning = false
            if (isDeskMicArmed) {
                isDeskMicArmed = false
            }
        }
    }

    LaunchedEffect(isLanBridgeReady) {
        if (isLanBridgeReady) {
            deskMicSetupWarning = false
        } else if (isDeskMicArmed) {
            isDeskMicArmed = false
        }
    }

    DisposableEffect(voiceController) {
        onDispose {
            voiceController.cleanup()
        }
    }

    // Keep screen awake while Bluetooth Desk Mic is ready or LAN Desk Mic is armed
    val shouldKeepScreenOn = isBtVoiceBridgeConnected || isDeskMicArmed
    DisposableEffect(view, shouldKeepScreenOn) {
        if (shouldKeepScreenOn) {
            view.keepScreenOn = true
        }
        onDispose {
            if (shouldKeepScreenOn) {
                view.keepScreenOn = false
            }
        }
    }

    val recordAudioLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { isGranted ->
        if (isGranted) {
            HidDeviceService.refreshForegroundServiceType(context)
            if (pendingBtMicPermissionOnly) {
                pendingBtMicPermissionOnly = false
                triggerFeedback(PocketStrings.oneHandBtDeskMicReady(settings.language))
            } else if (pendingArmDeskMicAfterPermission) {
                pendingArmDeskMicAfterPermission = false
                isDeskMicArmed = true
                triggerFeedback(PocketStrings.oneHandDeskMicArmed(settings.language))
            } else if (pendingLocalAgentAfterPermission) {
                pendingLocalAgentAfterPermission = false
                if (isBtVoiceBridgeConnected) {
                    HidDeviceService.triggerAgentStart(context)
                } else {
                    localVoiceMode = "agent"
                    isManualLocalDictation = false
                    isSilentManualRestart = false
                    val sid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
                    activeVoiceSessionId = sid
                    val langCode = if (settings.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                    voiceController.startListening(
                        langCode,
                        effectiveLocalSilenceTimeoutMs("agent", settings.voiceSilenceTimeoutMs)
                    )
                    if (voiceController.state.value == VoiceState.LISTENING) {
                        registerLocalBridgeSession(sid)
                    }
                }
            } else {
                startLocalDictation()
            }
        } else {
            pendingBtMicPermissionOnly = false
            pendingArmDeskMicAfterPermission = false
            pendingLocalAgentAfterPermission = false
            val isVi = settings.language == AppLanguage.VIETNAMESE
            triggerFeedback(if (isVi) "Thiếu quyền Microphone" else "Mic permission denied")
        }
    }

    // Background long-poll loop while Hands-Free Desk Mic is armed
    LaunchedEffect(
        isDeskMicArmed,
        settings.desktopBridgeEnabled,
        settings.desktopBridgeHost,
        settings.desktopBridgePort,
        settings.desktopBridgeToken
    ) {
        if (!isDeskMicArmed) {
            deskMicStatusError = null
            isDeskMicSessionActive = false
            return@LaunchedEffect
        }

        val host = settings.desktopBridgeHost
        val port = settings.desktopBridgePort
        val token = settings.desktopBridgeToken
        if (!settings.desktopBridgeEnabled || DesktopLanBridgeClient.validateConfig(host, port, token) != null) {
            deskMicSetupWarning = true
            isDeskMicArmed = false
            return@LaunchedEffect
        }

        deskMicSetupWarning = false
        deskMicStatusError = null
        val deviceName = Build.MODEL?.takeIf { it.isNotBlank() } ?: "Android"
        var registered = false

        try {
            when (val reg = DesktopLanBridgeClient.registerPhoneMic(host, port, token, deviceName)) {
                is BridgeResult.Success -> {
                    registered = true
                    deskMicStatusError = null
                }
                is BridgeResult.Failure -> {
                    deskMicStatusError = reg.reason
                }
            }

            while (isActive && isDeskMicArmed) {
                if (!registered) {
                    when (val regRetry = DesktopLanBridgeClient.registerPhoneMic(host, port, token, deviceName)) {
                        is BridgeResult.Success -> {
                            registered = true
                            deskMicStatusError = null
                        }
                        is BridgeResult.Failure -> {
                            deskMicStatusError = regRetry.reason
                            delay(2500L)
                            continue
                        }
                    }
                }

                when (val cmd = DesktopLanBridgeClient.pollPhoneCommand(host, port, token, timeoutSec = 20)) {
                    is PhonePollCommand.StartVoice -> {
                        deskMicStatusError = null
                        isDeskMicSessionActive = true
                        localVoiceMode = cmd.mode
                        isManualLocalDictation = (cmd.mode == "dictation" &&
                            SettingsRepository.settings.value.voiceSilenceTimeoutMs == SettingsRepository.VOICE_SILENCE_MANUAL_MS)
                        isSilentManualRestart = false
                        lastPartialSentText = ""
                        val currentSettings = SettingsRepository.settings.value
                        val locale = when (cmd.language.lowercase(Locale.ROOT)) {
                            "vi", "vi-vn" -> "vi-VN"
                            "en", "en-us" -> "en-US"
                            else -> if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                        }
                        val started = withContext(Dispatchers.Main.immediate) {
                            dev.aleian.pockethid.audio.AudioFeedbackManager.play(
                                dev.aleian.pockethid.audio.AudioEvent.VOICE_LISTENING_STARTED
                            )
                            if (currentSettings.hapticsEnabled) {
                                dev.aleian.pockethid.haptic.HapticFeedbackManager.play(
                                    dev.aleian.pockethid.haptic.HapticEvent.ACTION_ACCEPTED
                                )
                            }
                            if (voiceController.state.value == VoiceState.LISTENING ||
                                voiceController.state.value == VoiceState.PROCESSING
                            ) {
                                voiceController.cancel()
                            }
                            voiceController.startListening(
                                locale,
                                effectiveLocalSilenceTimeoutMs(cmd.mode, currentSettings.voiceSilenceTimeoutMs)
                            )
                            voiceController.state.value == VoiceState.LISTENING
                        }
                        val sid = dev.aleian.pockethid.voice.VoiceSessionId.next("lan")
                        activeVoiceSessionId = sid
                        if (started) {
                            DesktopLanBridgeClient.reportPhoneStatus(
                                host = host,
                                port = port,
                                token = token,
                                state = "listening",
                                sessionId = sid
                            )
                        } else {
                            isDeskMicSessionActive = false
                            activeVoiceSessionId = ""
                            DesktopLanBridgeClient.reportPhoneStatus(
                                host = host,
                                port = port,
                                token = token,
                                state = "error",
                                error = "Speech recognizer unavailable or mic permission missing",
                                sessionId = sid
                            )
                        }
                    }
                    PhonePollCommand.FinishVoice -> {
                        deskMicStatusError = null
                        isManualLocalDictation = false
                        isSilentManualRestart = false
                        val sid = activeVoiceSessionId
                        withContext(Dispatchers.Main.immediate) {
                            voiceController.finishListening()
                        }
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = host,
                            port = port,
                            token = token,
                            state = "processing",
                            sessionId = sid
                        )
                        scope.launch {
                            delay(1_200L)
                            if (voiceController.isFinishingForCommit) {
                                voiceController.commitPendingPartialIfNeeded()
                            }
                        }
                    }
                    PhonePollCommand.CancelVoice, PhonePollCommand.StopVoice -> {
                        deskMicStatusError = null
                        isManualLocalDictation = false
                        isSilentManualRestart = false
                        isDeskMicSessionActive = false
                        val sid = activeVoiceSessionId
                        activeVoiceSessionId = ""
                        withContext(Dispatchers.Main.immediate) {
                            voiceController.cancel()
                        }
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = host,
                            port = port,
                            token = token,
                            state = "canceled",
                            sessionId = sid
                        )
                    }
                    PhonePollCommand.Noop -> {
                        deskMicStatusError = null
                    }
                    is PhonePollCommand.Error -> {
                        deskMicStatusError = cmd.reason
                        registered = false
                        delay(2500L)
                    }
                }
            }
        } finally {
            isDeskMicSessionActive = false
            withContext(NonCancellable) {
                DesktopLanBridgeClient.unregisterPhoneMic(host, port, token)
            }
        }
    }

    // Active Silence Watchdog for local foreground dictation & LAN Desk Mic (monotonic clock)
    LaunchedEffect(voiceState, partialTranscript) {
        if (voiceState != VoiceState.LISTENING) {
            lastObservedPartial = ""
            lastPartialChangedMs = 0L
            return@LaunchedEffect
        }
        val trimmed = partialTranscript.trim()
        if (trimmed.isNotBlank() && trimmed != lastObservedPartial) {
            lastObservedPartial = trimmed
            lastPartialChangedMs = SystemMonotonicClock.elapsedRealtimeMs()
        }
    }

    LaunchedEffect(voiceState, localVoiceMode, settings.voiceSilenceTimeoutMs) {
        if (voiceState != VoiceState.LISTENING) return@LaunchedEffect
        val isManualDictation = localVoiceMode.equals("dictation", ignoreCase = true) &&
            SettingsRepository.clampVoiceSilenceTimeoutMs(settings.voiceSilenceTimeoutMs) ==
            SettingsRepository.VOICE_SILENCE_MANUAL_MS
        if (isManualDictation) return@LaunchedEffect
        val timeoutMs = effectiveLocalSilenceTimeoutMs(localVoiceMode, settings.voiceSilenceTimeoutMs)
        while (isActive && voiceController.state.value == VoiceState.LISTENING) {
            delay(150L)
            val currentPartial = voiceController.partialTranscript.value.trim()
            if (currentPartial.isNotBlank()) {
                val now = SystemMonotonicClock.elapsedRealtimeMs()
                if (currentPartial != lastObservedPartial) {
                    lastObservedPartial = currentPartial
                    lastPartialChangedMs = now
                } else if (lastPartialChangedMs > 0L && (now - lastPartialChangedMs) >= timeoutMs) {
                    voiceController.finishListening()
                    delay(1_200L)
                    if (voiceController.isFinishingForCommit) {
                        voiceController.commitPendingPartialIfNeeded()
                    }
                    break
                }
            }
        }
    }

    // Stream live partial speech updates to Desktop while Desk Mic is armed (throttled ~150ms)
    LaunchedEffect(isDeskMicArmed, voiceState, partialTranscript) {
        if (!isDeskMicArmed || voiceState != VoiceState.LISTENING || partialTranscript.isBlank()) {
            if (voiceState != VoiceState.LISTENING) {
                lastPartialSentText = ""
            }
            return@LaunchedEffect
        }
        val textToSend = partialTranscript
        if (textToSend == lastPartialSentText) return@LaunchedEffect

        val now = SystemMonotonicClock.elapsedRealtimeMs()
        val elapsed = now - lastPartialSentMs
        if (elapsed < 150L) {
            delay(150L - elapsed)
        }
        if (!isDeskMicArmed || voiceState != VoiceState.LISTENING) return@LaunchedEffect

        val currentSettings = SettingsRepository.settings.value
        if (currentSettings.desktopBridgeEnabled &&
            DesktopLanBridgeClient.validateConfig(
                currentSettings.desktopBridgeHost,
                currentSettings.desktopBridgePort,
                currentSettings.desktopBridgeToken
            ) == null
        ) {
            lastPartialSentMs = SystemMonotonicClock.elapsedRealtimeMs()
            lastPartialSentText = textToSend
            DesktopLanBridgeClient.reportPhoneStatus(
                host = currentSettings.desktopBridgeHost,
                port = currentSettings.desktopBridgePort,
                token = currentSettings.desktopBridgeToken,
                state = "listening",
                partialText = textToSend,
                sessionId = activeVoiceSessionId
            )
        }
    }

    LaunchedEffect(voiceState) {
        val currentSettings = SettingsRepository.settings.value
        val currentLang = currentSettings.language
        val isVi = currentLang == AppLanguage.VIETNAMESE
        val lanConfigValid = currentSettings.desktopBridgeEnabled &&
            DesktopLanBridgeClient.validateConfig(
                currentSettings.desktopBridgeHost,
                currentSettings.desktopBridgePort,
                currentSettings.desktopBridgeToken
            ) == null

        when (voiceState) {
            VoiceState.LISTENING -> {
                if (isDeskMicSessionActive) {
                    if (!isSilentManualRestart) {
                        triggerFeedback(PocketStrings.oneHandDeskMicListening(currentLang), isLightHaptic = false)
                    }
                } else if (!isSilentManualRestart) {
                    dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.VOICE_LISTENING_STARTED)
                    triggerFeedback(if (isVi) "Đang nghe..." else "Listening...")
                }
            }
            VoiceState.PROCESSING -> {
                triggerFeedback(if (isVi) "Đang xử lý..." else "Processing...", isLightHaptic = false)
                if (isDeskMicArmed && isDeskMicSessionActive && lanConfigValid) {
                    val sid = activeVoiceSessionId
                    scope.launch {
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = currentSettings.desktopBridgeHost,
                            port = currentSettings.desktopBridgePort,
                            token = currentSettings.desktopBridgeToken,
                            state = "processing",
                            sessionId = sid
                        )
                    }
                }
            }
            VoiceState.RESULT -> {
                dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.VOICE_RESULT)
                val text = voiceController.transcript.value.trim()
                val wasDeskMicSession = isDeskMicSessionActive
                val finishedMode = localVoiceMode
                val sessionId = activeVoiceSessionId
                activeVoiceSessionId = ""
                val shouldRestartManual = isManualLocalDictation &&
                    finishedMode == "dictation" &&
                    !wasDeskMicSession &&
                    SettingsRepository.clampVoiceSilenceTimeoutMs(currentSettings.voiceSilenceTimeoutMs) ==
                    SettingsRepository.VOICE_SILENCE_MANUAL_MS
                if (!shouldRestartManual) {
                    isDeskMicSessionActive = false
                    localVoiceMode = "dictation"
                    isManualLocalDictation = false
                    isSilentManualRestart = false
                }
                voiceController.cancel()
                if (text.isNotBlank()) {
                    UsageStatsStore.recordVoiceUtterance(
                        text = text,
                        durationSeconds = 2L,
                        isCommand = finishedMode == "agent"
                    )
                    scope.launch {
                        val btReady = connectionState is ConnectionState.Connected || transport?.isConnected == true
                        if (finishedMode == "agent") {
                            val sentAgentBt = if (BluetoothVoiceBridge.isConnected) {
                                BluetoothVoiceBridge.sendAgentCommand(text, sessionId = sessionId)
                            } else {
                                false
                            }
                            if (sentAgentBt) {
                                triggerFeedback(PocketStrings.agentCommandSent(currentLang))
                            } else if (lanConfigValid) {
                                when (val res = DesktopLanBridgeClient.sendAgentCommand(
                                    host = currentSettings.desktopBridgeHost,
                                    port = currentSettings.desktopBridgePort,
                                    token = currentSettings.desktopBridgeToken,
                                    text = text,
                                    sessionId = sessionId
                                )) {
                                    is BridgeResult.Success -> {
                                        triggerFeedback(PocketStrings.agentCommandSent(currentLang))
                                        if (wasDeskMicSession && isDeskMicArmed) {
                                            DesktopLanBridgeClient.reportPhoneStatus(
                                                host = currentSettings.desktopBridgeHost,
                                                port = currentSettings.desktopBridgePort,
                                                token = currentSettings.desktopBridgeToken,
                                                state = "idle",
                                                sessionId = sessionId
                                            )
                                        }
                                    }
                                    is BridgeResult.Failure -> {
                                        // P0-06: NEVER bypass Desktop rejection or uncertain post-send timeout via HID.
                                        val hidSum = if (res.canFallbackToHid && btReady && transport != null) {
                                            VoiceAgentHidFallback.execute(text, transport)
                                        } else {
                                            null
                                        }
                                        triggerFeedback(
                                            if (hidSum != null) {
                                                PocketStrings.agentHidExecuted(currentLang, hidSum)
                                            } else {
                                                PocketStrings.oneHandVoiceLanFailed(currentLang, res.reason)
                                            }
                                        )
                                    }
                                }
                            } else if (btReady && transport != null) {
                                val hidSum = VoiceAgentHidFallback.execute(text, transport)
                                triggerFeedback(
                                    if (hidSum != null) {
                                        PocketStrings.agentHidExecuted(currentLang, hidSum)
                                    } else {
                                        PocketStrings.agentUnmatched(currentLang)
                                    }
                                )
                            } else {
                                triggerFeedback(PocketStrings.noHostConnectedPrompt(currentLang))
                            }
                            return@launch
                        }
                        val sentViaBtRfcomm = if (BluetoothVoiceBridge.isConnected) {
                            BluetoothVoiceBridge.sendUnicodeText(
                                text = text,
                                autoCommands = true,
                                sessionId = sessionId
                            )
                        } else {
                            false
                        }

                        if (sentViaBtRfcomm) {
                            triggerFeedback(PocketStrings.oneHandVoiceLanSent(currentLang))
                        } else if (lanConfigValid) {
                            when (val res = DesktopLanBridgeClient.sendUnicodeText(
                                host = currentSettings.desktopBridgeHost,
                                port = currentSettings.desktopBridgePort,
                                token = currentSettings.desktopBridgeToken,
                                text = text,
                                sessionId = sessionId
                            )) {
                                is BridgeResult.Success -> {
                                    triggerFeedback(PocketStrings.oneHandVoiceLanSent(currentLang))
                                    if (wasDeskMicSession && isDeskMicArmed) {
                                        DesktopLanBridgeClient.reportPhoneStatus(
                                            host = currentSettings.desktopBridgeHost,
                                            port = currentSettings.desktopBridgePort,
                                            token = currentSettings.desktopBridgeToken,
                                            state = "idle",
                                            sessionId = sessionId
                                        )
                                    }
                                }
                                is BridgeResult.Failure -> {
                                    // P0-06: NEVER fall back to HID after Desktop rejected or transport state is ambiguous.
                                    if (res.canFallbackToHid && btReady && transport != null) {
                                        val aliased = GlossarySyncHelper.applyAliases(
                                            text = text,
                                            aliases = GlossarySyncHelper.parseAliases(currentSettings.glossaryAliases),
                                            enabled = currentSettings.glossaryEnabled
                                        )
                                        val formatted = TextInjector.formatDictationText(
                                            rawText = aliased,
                                            appendTrailingSpace = currentSettings.voiceAppendTrailingSpace,
                                            applyInlinePunctuation = currentSettings.voiceInlinePunctuation
                                        )
                                        if (formatted.isNotEmpty()) {
                                            TextInjector.injectText(formatted, transport, currentSettings.pasteDelayMs)
                                        }
                                        triggerFeedback(formatted.take(28))
                                    } else {
                                        triggerFeedback(PocketStrings.oneHandVoiceLanFailed(currentLang, res.reason))
                                    }
                                    if (wasDeskMicSession && isDeskMicArmed && res.action != "stale_ignored") {
                                        DesktopLanBridgeClient.reportPhoneStatus(
                                            host = currentSettings.desktopBridgeHost,
                                            port = currentSettings.desktopBridgePort,
                                            token = currentSettings.desktopBridgeToken,
                                            state = "error",
                                            error = res.reason,
                                            sessionId = sessionId
                                        )
                                    }
                                }
                            }
                        } else if (btReady && transport != null) {
                            val aliased = GlossarySyncHelper.applyAliases(
                                text = text,
                                aliases = GlossarySyncHelper.parseAliases(currentSettings.glossaryAliases),
                                enabled = currentSettings.glossaryEnabled
                            )
                            val formatted = TextInjector.formatDictationText(
                                rawText = aliased,
                                appendTrailingSpace = currentSettings.voiceAppendTrailingSpace,
                                applyInlinePunctuation = currentSettings.voiceInlinePunctuation
                            )
                            if (formatted.isNotEmpty()) {
                                TextInjector.injectText(formatted, transport, currentSettings.pasteDelayMs)
                            }
                            triggerFeedback(formatted.take(28))
                        } else {
                            triggerFeedback(PocketStrings.noHostConnectedPrompt(currentLang))
                        }
                    }
                } else if (wasDeskMicSession && isDeskMicArmed && lanConfigValid) {
                    scope.launch {
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = currentSettings.desktopBridgeHost,
                            port = currentSettings.desktopBridgePort,
                            token = currentSettings.desktopBridgeToken,
                            state = "idle",
                            sessionId = sessionId
                        )
                    }
                }
                if (shouldRestartManual) {
                    scope.launch {
                        delay(120L)
                        if (isManualLocalDictation && localVoiceMode == "dictation") {
                            isSilentManualRestart = true
                            val nextSid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
                            activeVoiceSessionId = nextSid
                            val langCode = if (SettingsRepository.settings.value.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                            voiceController.startListening(langCode, 5_000L)
                            if (voiceController.state.value == VoiceState.LISTENING) {
                                registerLocalBridgeSession(nextSid)
                            }
                        }
                    }
                }
            }
            VoiceState.ERROR -> {
                val lastErrCode = voiceController.lastErrorCode
                val pendingText = voiceController.partialTranscript.value.trim()
                    .ifBlank { voiceController.transcript.value.trim() }
                val isBenignNoSpeech = lastErrCode == SpeechRecognizer.ERROR_NO_MATCH ||
                    lastErrCode == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
                if (isManualLocalDictation && localVoiceMode == "dictation" && !isDeskMicSessionActive && isBenignNoSpeech) {
                    val sid = activeVoiceSessionId
                    activeVoiceSessionId = ""
                    voiceController.cancel()
                    if (pendingText.isNotBlank()) {
                        val btReady = connectionState is ConnectionState.Connected || transport?.isConnected == true
                        scope.launch {
                            val sentViaBtRfcomm = if (BluetoothVoiceBridge.isConnected) {
                                BluetoothVoiceBridge.sendUnicodeText(
                                    text = pendingText,
                                    autoCommands = true,
                                    sessionId = sid
                                )
                            } else {
                                false
                            }
                            if (!sentViaBtRfcomm && btReady && transport != null) {
                                val aliased = GlossarySyncHelper.applyAliases(
                                    text = pendingText,
                                    aliases = GlossarySyncHelper.parseAliases(currentSettings.glossaryAliases),
                                    enabled = currentSettings.glossaryEnabled
                                )
                                val formatted = TextInjector.formatDictationText(
                                    rawText = aliased,
                                    appendTrailingSpace = currentSettings.voiceAppendTrailingSpace,
                                    applyInlinePunctuation = currentSettings.voiceInlinePunctuation
                                )
                                if (formatted.isNotEmpty()) {
                                    TextInjector.injectText(formatted, transport, currentSettings.pasteDelayMs)
                                }
                            }
                        }
                    }
                    scope.launch {
                        delay(120L)
                        if (isManualLocalDictation && localVoiceMode == "dictation") {
                            isSilentManualRestart = true
                            val nextSid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
                            activeVoiceSessionId = nextSid
                            val langCode = if (SettingsRepository.settings.value.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                            voiceController.startListening(langCode, 5_000L)
                            if (voiceController.state.value == VoiceState.LISTENING) {
                                registerLocalBridgeSession(nextSid)
                            }
                        }
                    }
                    return@LaunchedEffect
                }
                val sid = activeVoiceSessionId
                activeVoiceSessionId = ""
                isManualLocalDictation = false
                isSilentManualRestart = false
                dev.aleian.pockethid.audio.AudioFeedbackManager.play(dev.aleian.pockethid.audio.AudioEvent.VOICE_ERROR)
                dev.aleian.pockethid.haptic.HapticFeedbackManager.play(dev.aleian.pockethid.haptic.HapticEvent.ERROR)
                val msg = if (!voicePlatform.checkAudioPermission()) {
                    if (isVi) "Thiếu quyền Microphone" else "Mic permission denied"
                } else if (voiceTranscript.isEmpty()) {
                    if (isVi) "Không nghe rõ (Thử lại)" else "No speech detected"
                } else {
                    if (isVi) "Lỗi nhận dạng giọng nói" else "Recognition error"
                }
                val wasDeskMicSession = isDeskMicSessionActive
                isDeskMicSessionActive = false
                triggerFeedback(msg, isLightHaptic = false)
                voiceController.cancel()
                if (wasDeskMicSession && isDeskMicArmed && lanConfigValid) {
                    scope.launch {
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = currentSettings.desktopBridgeHost,
                            port = currentSettings.desktopBridgePort,
                            token = currentSettings.desktopBridgeToken,
                            state = "error",
                            error = msg,
                            sessionId = sid
                        )
                    }
                }
            }
            VoiceState.UNAVAILABLE -> {
                isManualLocalDictation = false
                isSilentManualRestart = false
                val sid = activeVoiceSessionId
                activeVoiceSessionId = ""
                triggerFeedback(if (isVi) "Giọng nói không khả dụng" else "Voice unavailable")
                if (isDeskMicArmed && isDeskMicSessionActive && lanConfigValid) {
                    isDeskMicSessionActive = false
                    scope.launch {
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = currentSettings.desktopBridgeHost,
                            port = currentSettings.desktopBridgePort,
                            token = currentSettings.desktopBridgeToken,
                            state = "error",
                            error = "Voice unavailable",
                            sessionId = sid
                        )
                    }
                }
            }
            VoiceState.IDLE -> {
                val lastErrCode = voiceController.lastErrorCode
                val isBenignNoSpeech = lastErrCode == SpeechRecognizer.ERROR_NO_MATCH ||
                    lastErrCode == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
                if (isManualLocalDictation && localVoiceMode == "dictation" && !isDeskMicSessionActive && isBenignNoSpeech) {
                    val sid = activeVoiceSessionId
                    activeVoiceSessionId = ""
                    val pendingText = voiceController.partialTranscript.value.trim()
                        .ifBlank { voiceController.transcript.value.trim() }
                    if (pendingText.isNotBlank()) {
                        val btReady = connectionState is ConnectionState.Connected || transport?.isConnected == true
                        scope.launch {
                            val sentViaBtRfcomm = if (BluetoothVoiceBridge.isConnected) {
                                BluetoothVoiceBridge.sendUnicodeText(
                                    text = pendingText,
                                    autoCommands = true,
                                    sessionId = sid
                                )
                            } else {
                                false
                            }
                            if (!sentViaBtRfcomm && btReady && transport != null) {
                                val aliased = GlossarySyncHelper.applyAliases(
                                    text = pendingText,
                                    aliases = GlossarySyncHelper.parseAliases(currentSettings.glossaryAliases),
                                    enabled = currentSettings.glossaryEnabled
                                )
                                val formatted = TextInjector.formatDictationText(
                                    rawText = aliased,
                                    appendTrailingSpace = currentSettings.voiceAppendTrailingSpace,
                                    applyInlinePunctuation = currentSettings.voiceInlinePunctuation
                                )
                                if (formatted.isNotEmpty()) {
                                    TextInjector.injectText(formatted, transport, currentSettings.pasteDelayMs)
                                }
                            }
                        }
                    }
                    scope.launch {
                        delay(120L)
                        if (isManualLocalDictation && localVoiceMode == "dictation") {
                            isSilentManualRestart = true
                            val nextSid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
                            activeVoiceSessionId = nextSid
                            val langCode = if (SettingsRepository.settings.value.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                            voiceController.startListening(langCode, 5_000L)
                            if (voiceController.state.value == VoiceState.LISTENING) {
                                registerLocalBridgeSession(nextSid)
                            }
                        }
                    }
                    return@LaunchedEffect
                }
                if (isDeskMicArmed && isDeskMicSessionActive && lanConfigValid) {
                    val sid = activeVoiceSessionId
                    activeVoiceSessionId = ""
                    isDeskMicSessionActive = false
                    scope.launch {
                        DesktopLanBridgeClient.reportPhoneStatus(
                            host = currentSettings.desktopBridgeHost,
                            port = currentSettings.desktopBridgePort,
                            token = currentSettings.desktopBridgeToken,
                            state = "idle",
                            sessionId = sid
                        )
                    }
                }
            }
        }
    }

    LaunchedEffect(voiceTranscript) {
        if (voiceState == VoiceState.LISTENING && voiceTranscript.isNotBlank()) {
            feedbackText = voiceTranscript.take(36)
            feedbackTime = SystemMonotonicClock.elapsedRealtimeMs()
            feedbackNonce++
        }
    }

    fun dispatchAction(action: PocketAction, feedback: String = "", isContinuous: Boolean = false) {
        if (connectionState !is ConnectionState.Connected && transport?.isConnected != true) {
            triggerFeedback(PocketStrings.noHostConnectedPrompt(settings.language), isLightHaptic = true)
            return
        }
        if (feedback.isNotEmpty()) {
            triggerFeedback(feedback)
        }
        scope.launch {
            ActionDispatcher.dispatch(
                action = action,
                transport = transport,
                hostOs = settings.hostOs,
                zoomMode = settings.zoomMode,
                playFeedback = !isContinuous
            )
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(DarkBg)
            .padding(horizontal = 8.dp, vertical = 6.dp),
        verticalArrangement = Arrangement.SpaceBetween
    ) {
        // TOP CONTROL DECK: Segmented Mode Selector & Handedness Switcher
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(SurfaceContainerLowest)
                    .border(1.dp, DarkBorder, RoundedCornerShape(10.dp))
                    .padding(4.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                // Segmented Selector: [ WEB ] [ VIDEO ]
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .background(DarkSurfaceVariant)
                        .padding(2.dp),
                    horizontalArrangement = Arrangement.spacedBy(2.dp)
                ) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .background(if (subMode == OneHandSubMode.WEB) PrimaryContainer else Color.Transparent)
                            .pocketClickable(
                                onClickLabel = PocketStrings.a11ySwitchMode(lang, PocketStrings.oneHandWebMode(lang))
                            ) {
                                subMode = OneHandSubMode.WEB
                                triggerFeedback(PocketStrings.oneHandWebMode(settings.language))
                            }
                            .padding(horizontal = 14.dp, vertical = 6.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            Icon(
                                imageVector = Icons.Default.Language,
                                contentDescription = null,
                                tint = if (subMode == OneHandSubMode.WEB) OnPrimaryContainer else TextSecondary,
                                modifier = Modifier.size(15.dp)
                            )
                            Text(
                                text = "WEB",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = if (subMode == OneHandSubMode.WEB) OnPrimaryContainer else TextSecondary
                            )
                        }
                    }

                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .background(if (subMode == OneHandSubMode.VIDEO) PrimaryContainer else Color.Transparent)
                            .pocketClickable(
                                onClickLabel = PocketStrings.a11ySwitchMode(lang, PocketStrings.oneHandVideoMode(lang))
                            ) {
                                subMode = OneHandSubMode.VIDEO
                                triggerFeedback(PocketStrings.oneHandVideoMode(settings.language))
                            }
                            .padding(horizontal = 14.dp, vertical = 6.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            Icon(
                                imageVector = Icons.Default.Tv,
                                contentDescription = null,
                                tint = if (subMode == OneHandSubMode.VIDEO) OnPrimaryContainer else TextSecondary,
                                modifier = Modifier.size(15.dp)
                            )
                            Text(
                                text = "VIDEO",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = if (subMode == OneHandSubMode.VIDEO) OnPrimaryContainer else TextSecondary
                            )
                        }
                    }
                }

                // Quick Handedness Toggle (Left vs Right Hand)
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .background(SurfaceCard)
                        .pocketClickable(
                            onClickLabel = if (handedness.equals("Right", ignoreCase = true)) {
                                PocketStrings.oneHandLeftHand(lang)
                            } else {
                                PocketStrings.oneHandRightHand(lang)
                            }
                        ) {
                            val newHand = if (handedness.equals("Right", ignoreCase = true)) "Left" else "Right"
                            handedness = newHand
                            SettingsRepository.updateSettings(settings.copy(oneHandHandedness = newHand))
                            triggerFeedback(if (newHand == "Right") PocketStrings.oneHandRightHand(settings.language) else PocketStrings.oneHandLeftHand(settings.language))
                        }
                        .padding(horizontal = 10.dp, vertical = 6.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Icon(
                            imageVector = Icons.Default.PanTool,
                            contentDescription = null,
                            tint = PrimaryBlue,
                            modifier = Modifier.size(13.dp)
                        )
                        Text(
                            text = if (handedness.equals("Right", ignoreCase = true)) {
                                PocketStrings.oneHandRightHand(settings.language)
                            } else {
                                PocketStrings.oneHandLeftHand(settings.language)
                            },
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                    }
                }
            }

            // Hands-Free Desk Mic Card (Zero-Setup Bluetooth priority + optional LAN fallback)
            val isBtRemoteListening = isBtVoiceBridgeConnected &&
                (btRemoteVoiceState == "listening" || btRemoteVoiceState == "processing")
            val isLanDeskMicListening = !isBtVoiceBridgeConnected && isDeskMicArmed &&
                (voiceState == VoiceState.LISTENING || voiceState == VoiceState.PROCESSING)
            val isDeskMicListening = isBtRemoteListening || isLanDeskMicListening
            val isDeskMicActive = isBtVoiceBridgeConnected || isDeskMicArmed
            val deskMicActiveRed = AccentRed
            val deskMicAccentColor = when {
                isDeskMicListening -> deskMicActiveRed
                isBtVoiceBridgeConnected -> StatusConnected
                isDeskMicArmed && deskMicStatusError != null -> AccentAmber
                isDeskMicArmed -> StatusConnected
                deskMicSetupWarning -> AccentAmber
                else -> PrimaryBlue
            }
            val deskMicBgColor = when {
                isDeskMicListening -> deskMicActiveRed.copy(alpha = 0.16f)
                isBtVoiceBridgeConnected -> StatusConnected.copy(alpha = 0.16f)
                isDeskMicArmed && deskMicStatusError != null -> AccentAmber.copy(alpha = 0.12f)
                isDeskMicArmed -> StatusConnected.copy(alpha = 0.14f)
                else -> SurfaceContainerLowest
            }
            val deskMicStatusLine = when {
                isBtRemoteListening -> btRemotePartialText.ifBlank { PocketStrings.oneHandDeskMicListening(lang) }
                isBtVoiceBridgeConnected -> PocketStrings.oneHandBtDeskMicReady(lang)
                isLanDeskMicListening -> partialTranscript.ifBlank { PocketStrings.oneHandDeskMicListening(lang) }
                isDeskMicArmed && deskMicStatusError != null -> deskMicStatusError ?: PocketStrings.oneHandDeskMicArmed(lang)
                isDeskMicArmed -> PocketStrings.oneHandDeskMicArmed(lang)
                isLanBridgeReady -> PocketStrings.oneHandDeskMicTapToArm(lang)
                else -> PocketStrings.oneHandBtDeskMicWaiting(lang)
            }
            val deskMicBadgeText = when {
                isDeskMicListening -> "LIVE"
                isBtVoiceBridgeConnected -> "BT ON"
                isDeskMicArmed -> "LAN ON"
                else -> "WAIT"
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(deskMicBgColor)
                    .border(
                        width = if (isDeskMicActive) 1.5.dp else 1.dp,
                        color = if (isDeskMicActive || deskMicSetupWarning) deskMicAccentColor else DarkBorder,
                        shape = RoundedCornerShape(12.dp)
                    )
                    .padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Row(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(8.dp))
                        .pocketClickable(
                            onClickLabel = PocketStrings.oneHandDeskMicTitle(lang),
                            enforceMinTouchTarget = true
                        ) {
                            if (isBtVoiceBridgeConnected) {
                                if (!voicePlatform.checkAudioPermission()) {
                                    pendingBtMicPermissionOnly = true
                                    pendingArmDeskMicAfterPermission = false
                                    recordAudioLauncher.launch(Manifest.permission.RECORD_AUDIO)
                                } else {
                                    triggerFeedback(PocketStrings.oneHandBtDeskMicReady(lang))
                                }
                            } else if (isDeskMicArmed) {
                                isDeskMicArmed = false
                                if (isDeskMicSessionActive) {
                                    isDeskMicSessionActive = false
                                    voiceController.cancel()
                                }
                            } else if (!isLanBridgeReady) {
                                deskMicSetupWarning = true
                                triggerFeedback(PocketStrings.oneHandBtDeskMicWaiting(lang))
                            } else if (!voicePlatform.checkAudioPermission()) {
                                pendingArmDeskMicAfterPermission = true
                                recordAudioLauncher.launch(Manifest.permission.RECORD_AUDIO)
                            } else {
                                deskMicSetupWarning = false
                                isDeskMicArmed = true
                                triggerFeedback(PocketStrings.oneHandDeskMicArmed(lang))
                            }
                        }
                        .padding(horizontal = 4.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Row(
                        modifier = Modifier.weight(1f),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(34.dp)
                                .clip(CircleShape)
                                .background(deskMicAccentColor.copy(alpha = 0.2f)),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(
                                imageVector = if (isDeskMicListening) Icons.Default.KeyboardVoice else Icons.Default.Mic,
                                contentDescription = null,
                                tint = deskMicAccentColor,
                                modifier = Modifier.size(19.dp)
                            )
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = PocketStrings.oneHandDeskMicTitle(lang),
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = TextPrimary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                text = deskMicStatusLine,
                                fontSize = 11.sp,
                                color = if (isDeskMicActive || deskMicSetupWarning) deskMicAccentColor else TextSecondary,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }

                    Spacer(modifier = Modifier.width(6.dp))

                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .background(
                                if (isDeskMicActive) deskMicAccentColor.copy(alpha = 0.24f) else SurfaceCard
                            )
                            .border(
                                1.dp,
                                if (isDeskMicActive) deskMicAccentColor else DarkBorder,
                                RoundedCornerShape(8.dp)
                            )
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Text(
                            text = deskMicBadgeText,
                            fontSize = 10.sp,
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.Bold,
                            color = if (isDeskMicActive) deskMicAccentColor else TextMuted
                        )
                    }
                }

                if (onScanQrClick != null && !isBtVoiceBridgeConnected) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(10.dp))
                            .background(CyanAccent.copy(alpha = 0.14f))
                            .border(1.dp, CyanAccent.copy(alpha = 0.65f), RoundedCornerShape(10.dp))
                            .pocketClickable(
                                onClickLabel = PocketStrings.qrScanButton(lang),
                                enforceMinTouchTarget = true,
                                onClick = onScanQrClick
                            )
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Icon(
                                imageVector = Icons.Default.QrCodeScanner,
                                contentDescription = PocketStrings.qrScanButton(lang),
                                tint = CyanAccent,
                                modifier = Modifier.size(18.dp)
                            )
                            Text(
                                text = "QR",
                                fontSize = 9.sp,
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold,
                                color = CyanAccent
                            )
                        }
                    }
                }
            }

            // HUD Feedback Bar (Host is in TopCommandBar; collapses when idle to preserve vertical space)
            AnimatedVisibility(
                visible = isFeedbackVisible,
                enter = fadeIn(),
                exit = fadeOut()
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 4.dp, vertical = 2.dp),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .background(PrimaryContainer)
                            .padding(horizontal = 12.dp, vertical = 4.dp)
                    ) {
                        Text(
                            text = feedbackText,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            color = OnPrimaryContainer
                        )
                    }
                }
            }
        }

        // CENTER: ERGONOMIC THUMB INTERACTION SURFACE
        // Biased firmly toward the chosen thumb edge (Right vs Left handedness)
        val isRightHanded = handedness.equals("Right", ignoreCase = true)
        val surfacePaddingStart = if (isRightHanded) 24.dp else 4.dp
        val surfacePaddingEnd = if (isRightHanded) 4.dp else 24.dp
        val controlBarPaddingStart = if (isRightHanded) 16.dp else 0.dp
        val controlBarPaddingEnd = if (isRightHanded) 0.dp else 16.dp

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .padding(start = surfacePaddingStart, end = surfacePaddingEnd, top = 6.dp, bottom = 6.dp)
                .clip(RoundedCornerShape(20.dp))
                .background(
                    Brush.radialGradient(
                        colors = listOf(
                            SurfaceContainerHigh,
                            SurfaceContainerLowest
                        )
                    )
                )
                .border(1.5.dp, PrimaryBlue.copy(alpha = 0.4f), RoundedCornerShape(20.dp))
                .pointerInput(subMode, isRightHanded, settings) {
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        val startPos = down.position
                        val startTime = SystemMonotonicClock.elapsedRealtimeMs()
                        var currentPos = startPos
                        var totalDx = 0f
                        var totalDy = 0f
                        var gestureLocked = false
                        var isScrollMode = false
                        var isSwipeXMode = false
                        var isVolumeMode = false
                        var isSeekMode = false
                        var accumulatedWheel = 0f
                        var lastWheelTime = 0L

                        var holdJob: Job? = null

                        // Hold-to-repeat for Video mode
                        if (subMode == OneHandSubMode.VIDEO) {
                            holdJob = scope.launch {
                                delay(450L)
                                // If still holding without large drag, start repeated seek
                                val isLeftSide = startPos.x < (size.width / 2f)
                                while (true) {
                                    if (isLeftSide) {
                                        dispatchAction(PocketAction.VideoAction.SeekBackward, PocketStrings.oneHandSeekBack(settings.language), isContinuous = true)
                                    } else {
                                        dispatchAction(PocketAction.VideoAction.SeekForward, PocketStrings.oneHandSeekForward(settings.language), isContinuous = true)
                                    }
                                    delay(220L)
                                }
                            }
                        }

                        do {
                            val event = awaitPointerEvent()
                            val pointerChange = event.changes.firstOrNull { it.id == down.id } ?: break

                            if (pointerChange.positionChange() != androidx.compose.ui.geometry.Offset.Zero) {
                                val change = pointerChange.positionChange()
                                currentPos = pointerChange.position
                                totalDx += change.x
                                totalDy += change.y

                                val dist = kotlin.math.sqrt(totalDx * totalDx + totalDy * totalDy)

                                if (dist > 18f && !gestureLocked) {
                                    holdJob?.cancel()
                                    holdJob = null

                                    if (subMode == OneHandSubMode.WEB) {
                                        if (abs(totalDy) > abs(totalDx)) {
                                            isScrollMode = true
                                            gestureLocked = true
                                        } else {
                                            isSwipeXMode = true
                                            gestureLocked = true
                                        }
                                    } else {
                                        // VIDEO mode
                                        if (abs(totalDy) > abs(totalDx)) {
                                            isVolumeMode = true
                                            gestureLocked = true
                                        } else {
                                            isSeekMode = true
                                            gestureLocked = true
                                        }
                                    }
                                }

                                // Handle locked gesture movements
                                if (isScrollMode && subMode == OneHandSubMode.WEB) {
                                    pointerChange.consume()
                                    val now = SystemMonotonicClock.elapsedRealtimeMs()
                                    // Smooth real mouse wheel HID
                                    val scrollFactor = if (settings.naturalScroll) 1f else -1f
                                    accumulatedWheel += change.y * settings.oneHandScrollSensitivity * scrollFactor

                                    if (abs(accumulatedWheel) >= 16f && (now - lastWheelTime > 18L)) {
                                        val wheelStep = if (accumulatedWheel > 0) 1 else -1
                                        transport?.sendMouseMove(0, 0, HidConstants.MOUSE_BUTTON_NONE, wheelStep)
                                        accumulatedWheel = 0f
                                        lastWheelTime = now
                                        feedbackText = if (wheelStep < 0) PocketStrings.oneHandFeedbackScrollDown(settings.language) else PocketStrings.oneHandFeedbackScrollUp(settings.language)
                                        feedbackTime = now
                                        feedbackNonce++
                                    }
                                } else if (isSwipeXMode && subMode == OneHandSubMode.WEB) {
                                    if (abs(totalDx) > 55f) {
                                        pointerChange.consume()
                                        if (totalDx < 0) {
                                            dispatchAction(PocketAction.WebAction.Back, PocketStrings.oneHandFeedbackBack(settings.language))
                                        } else {
                                            dispatchAction(PocketAction.WebAction.Forward, PocketStrings.oneHandFeedbackForward(settings.language))
                                        }
                                        // Once emitted, lock out further emits for this swipe
                                        isSwipeXMode = false
                                    }
                                } else if (isVolumeMode && subMode == OneHandSubMode.VIDEO) {
                                    if (abs(totalDy) > 42f) {
                                        pointerChange.consume()
                                        if (totalDy < 0) {
                                            dispatchAction(PocketAction.VideoAction.VolumeUp, PocketStrings.oneHandFeedbackVolumeUp(settings.language), isContinuous = true)
                                        } else {
                                            dispatchAction(PocketAction.VideoAction.VolumeDown, PocketStrings.oneHandFeedbackVolumeDown(settings.language), isContinuous = true)
                                        }
                                        totalDy = 0f // Reset for stepped volume control
                                    }
                                } else if (isSeekMode && subMode == OneHandSubMode.VIDEO) {
                                    if (abs(totalDx) > 48f) {
                                        pointerChange.consume()
                                        if (totalDx < 0) {
                                            dispatchAction(PocketAction.VideoAction.SeekBackward, PocketStrings.oneHandSeekBack(settings.language), isContinuous = true)
                                        } else {
                                            dispatchAction(PocketAction.VideoAction.SeekForward, PocketStrings.oneHandSeekForward(settings.language), isContinuous = true)
                                        }
                                        totalDx = 0f // Reset for stepped seek control
                                    }
                                }
                            }
                        } while (event.changes.any { it.id == down.id && it.pressed })

                        holdJob?.cancel()

                        val duration = SystemMonotonicClock.elapsedRealtimeMs() - startTime
                        val totalDist = kotlin.math.sqrt(totalDx * totalDx + totalDy * totalDy)

                        // Tap classification (quick, non-drag)
                        if (!gestureLocked && duration < 280L && totalDist < 20f) {
                            if (subMode == OneHandSubMode.WEB) {
                                dispatchAction(PocketAction.PointerAction.LeftClick, PocketStrings.oneHandFeedbackLeftClick(settings.language))
                            } else {
                                dispatchAction(PocketAction.VideoAction.PlayPause, PocketStrings.oneHandFeedbackPlayPause(settings.language))
                            }
                        }
                    }
                }
        ) {
            // Visual guidance inside Thumb Surface
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(16.dp),
                verticalArrangement = Arrangement.SpaceBetween,
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                // Top Action Indicator
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Text(
                        text = if (subMode == OneHandSubMode.WEB) PocketStrings.oneHandSwipeUpScroll(settings.language) else PocketStrings.oneHandSwipeUpVolume(settings.language),
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Default,
                        color = TextMuted
                    )
                }

                // Middle Indicators (Left / Center / Right)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (subMode == OneHandSubMode.WEB) PocketStrings.oneHandBack(settings.language) else PocketStrings.oneHandSeekBack(settings.language),
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextMuted
                    )

                    // Center Touch Target Icon
                    Box(
                        modifier = Modifier
                            .size(64.dp)
                            .clip(CircleShape)
                            .background(SurfaceCard.copy(alpha = 0.6f))
                            .border(1.dp, PrimaryBlue.copy(alpha = 0.3f), CircleShape),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Icon(
                                imageVector = if (subMode == OneHandSubMode.WEB) Icons.Default.PanTool else Icons.Default.PlayArrow,
                                contentDescription = null,
                                tint = PrimaryBlue,
                                modifier = Modifier.size(24.dp)
                            )
                            Text(
                                text = if (subMode == OneHandSubMode.WEB) PocketStrings.oneHandTapClick(settings.language) else PocketStrings.oneHandTapPlay(settings.language),
                                fontSize = 9.sp,
                                fontFamily = FontFamily.Default,
                                fontWeight = FontWeight.Bold,
                                color = TextSecondary,
                                textAlign = TextAlign.Center,
                                lineHeight = 11.sp
                            )
                        }
                    }

                    Text(
                        text = if (subMode == OneHandSubMode.WEB) PocketStrings.oneHandForward(settings.language) else PocketStrings.oneHandSeekForward(settings.language),
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextMuted
                    )
                }

                // Bottom Action Indicator
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Text(
                        text = if (subMode == OneHandSubMode.WEB) PocketStrings.oneHandSwipeDownScroll(settings.language) else PocketStrings.oneHandSwipeDownVolume(settings.language),
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Default,
                        color = TextMuted
                    )
                }
            }
        }

        // BOTTOM: HYBRID VOICE ROW + QUICK ACTION CONTROLLER (Comfortably within thumb arc)
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            // Hybrid One-Hand Voice Bar (reachable in both WEB and VIDEO modes)
            val isLocalPhoneMicActive = voiceState == VoiceState.LISTENING || voiceState == VoiceState.PROCESSING
            val isServiceBtVoiceActive = isBtVoiceBridgeConnected &&
                (btRemoteVoiceState == "listening" || btRemoteVoiceState == "processing")
            val isAnyPhoneVoiceActive = isLocalPhoneMicActive || isServiceBtVoiceActive
            val isActiveModeAgent = (isServiceBtVoiceActive && btRemoteVoiceMode == "agent") ||
                (isLocalPhoneMicActive && localVoiceMode == "agent")
            val activeRed = AccentRed

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = controlBarPaddingStart, end = controlBarPaddingEnd)
                    .clip(RoundedCornerShape(14.dp))
                    .background(SurfaceContainerLowest)
                    .border(
                        1.dp,
                        if (isAnyPhoneVoiceActive) {
                            if (isActiveModeAgent) AccentAmber.copy(alpha = 0.85f) else StatusConnected.copy(alpha = 0.7f)
                        } else {
                            DarkBorder
                        },
                        RoundedCornerShape(14.dp)
                    )
                    .padding(6.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                if (isAnyPhoneVoiceActive) {
                    val finishColor = if (isActiveModeAgent) AccentAmber else StatusConnected
                    val finishLabel = if (isActiveModeAgent) {
                        PocketStrings.voiceBtnRunAgent(lang)
                    } else {
                        PocketStrings.voiceBtnFinishCommit(lang)
                    }
                    // Unmistakable Instant Finish & Commit / Run Command button
                    Row(
                        modifier = Modifier
                            .weight(1.6f)
                            .clip(RoundedCornerShape(10.dp))
                            .background(finishColor.copy(alpha = 0.22f))
                            .border(1.5.dp, finishColor, RoundedCornerShape(10.dp))
                            .pocketClickable(
                                onClickLabel = finishLabel
                            ) {
                                if (isServiceBtVoiceActive) {
                                    HidDeviceService.triggerVoiceFinish(context)
                                } else {
                                    isManualLocalDictation = false
                                    isSilentManualRestart = false
                                    voiceController.finishListening()
                                    scope.launch {
                                        delay(1_200L)
                                        if (voiceController.isFinishingForCommit) {
                                            voiceController.commitPendingPartialIfNeeded()
                                        }
                                    }
                                }
                            }
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.Center,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Icon(
                            imageVector = if (isActiveModeAgent) Icons.Default.Bolt else Icons.Default.Check,
                            contentDescription = null,
                            tint = finishColor,
                            modifier = Modifier.size(18.dp)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = finishLabel,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            color = finishColor,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }

                    // Separate Cancel button (discards without typing/firing)
                    Row(
                        modifier = Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(10.dp))
                            .background(activeRed.copy(alpha = 0.16f))
                            .border(1.dp, activeRed.copy(alpha = 0.75f), RoundedCornerShape(10.dp))
                            .pocketClickable(
                                onClickLabel = PocketStrings.voiceBtnCancel(lang)
                            ) {
                                if (isServiceBtVoiceActive) {
                                    HidDeviceService.triggerVoiceCancel(context)
                                } else {
                                    isManualLocalDictation = false
                                    isSilentManualRestart = false
                                    val sid = activeVoiceSessionId
                                    activeVoiceSessionId = ""
                                    localVoiceMode = "dictation"
                                    voiceController.cancel()
                                    if (sid.isNotBlank()) {
                                        if (BluetoothVoiceBridge.isConnected) {
                                            scope.launch { BluetoothVoiceBridge.sendStatus("canceled", sessionId = sid) }
                                        } else if (isLanBridgeReady) {
                                            scope.launch {
                                                DesktopLanBridgeClient.reportPhoneStatus(
                                                    host = settings.desktopBridgeHost,
                                                    port = settings.desktopBridgePort,
                                                    token = settings.desktopBridgeToken,
                                                    state = "canceled",
                                                    sessionId = sid
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                            .padding(horizontal = 10.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.Center,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Icon(
                            imageVector = Icons.Default.Close,
                            contentDescription = null,
                            tint = activeRed,
                            modifier = Modifier.size(18.dp)
                        )
                        Spacer(modifier = Modifier.width(4.dp))
                        Text(
                            text = PocketStrings.voiceBtnCancel(lang),
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            color = activeRed,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                } else {
                    // Thumb-ordered idle voice buttons: primary buttons (Mic ĐT / Lệnh AI) sit on the chosen thumb edge
                    val pcMicBtn: @Composable (Modifier) -> Unit = { btnMod ->
                        Row(
                            modifier = btnMod
                                .clip(RoundedCornerShape(10.dp))
                                .background(SurfaceCard)
                                .border(1.dp, PrimaryBlue.copy(alpha = 0.45f), RoundedCornerShape(10.dp))
                                .pocketClickable(
                                    onClickLabel = "${PocketStrings.a11yTriggerVoice(lang)}: ${PocketStrings.oneHandVoiceMic(lang)}"
                                ) {
                                    if (isBtConnected) {
                                        dispatchAction(
                                            PocketAction.SystemAction.DesktopVoiceToggle,
                                            PocketStrings.oneHandVoiceTriggered(lang)
                                        )
                                    } else if (settings.desktopBridgeEnabled) {
                                        scope.launch {
                                            when (val res = DesktopLanBridgeClient.toggleRecording(
                                                host = settings.desktopBridgeHost,
                                                port = settings.desktopBridgePort,
                                                token = settings.desktopBridgeToken
                                            )) {
                                                is BridgeResult.Success -> triggerFeedback(PocketStrings.oneHandVoiceTriggered(lang))
                                                is BridgeResult.Failure -> triggerFeedback(PocketStrings.oneHandVoiceLanFailed(lang, res.reason))
                                            }
                                        }
                                    } else {
                                        triggerFeedback(PocketStrings.noHostConnectedPrompt(lang))
                                    }
                                }
                                .padding(horizontal = 8.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.Center,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                imageVector = Icons.Default.Mic,
                                contentDescription = null,
                                tint = PrimaryBlue,
                                modifier = Modifier.size(16.dp)
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = PocketStrings.oneHandVoiceMic(lang),
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = TextPrimary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }

                    val phoneMicBtn: @Composable (Modifier) -> Unit = { btnMod ->
                        Row(
                            modifier = btnMod
                                .clip(RoundedCornerShape(10.dp))
                                .background(SurfaceCard)
                                .border(1.dp, StatusConnected.copy(alpha = 0.55f), RoundedCornerShape(10.dp))
                                .pocketClickable(
                                    onClickLabel = "${PocketStrings.a11yTriggerVoice(lang)}: ${PocketStrings.oneHandVoicePhone(lang)}"
                                ) {
                                    if (!voicePlatform.checkAudioPermission()) {
                                        pendingBtMicPermissionOnly = false
                                        pendingArmDeskMicAfterPermission = false
                                        pendingLocalAgentAfterPermission = false
                                        recordAudioLauncher.launch(Manifest.permission.RECORD_AUDIO)
                                    } else if (isBtVoiceBridgeConnected) {
                                        HidDeviceService.triggerVoiceStart(context)
                                    } else {
                                        startLocalDictation()
                                    }
                                }
                                .padding(horizontal = 8.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.Center,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                imageVector = Icons.Default.KeyboardVoice,
                                contentDescription = null,
                                tint = StatusConnected,
                                modifier = Modifier.size(16.dp)
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = PocketStrings.oneHandVoicePhone(lang),
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = TextPrimary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }

                    val agentBtn: @Composable (Modifier) -> Unit = { btnMod ->
                        Row(
                            modifier = btnMod
                                .clip(RoundedCornerShape(10.dp))
                                .background(AccentAmber.copy(alpha = 0.14f))
                                .border(1.dp, AccentAmber.copy(alpha = 0.75f), RoundedCornerShape(10.dp))
                                .pocketClickable(
                                    onClickLabel = "${PocketStrings.a11yTriggerVoice(lang)}: ${PocketStrings.oneHandAgentButton(lang)}"
                                ) {
                                    if (!voicePlatform.checkAudioPermission()) {
                                        pendingBtMicPermissionOnly = false
                                        pendingArmDeskMicAfterPermission = false
                                        pendingLocalAgentAfterPermission = true
                                        recordAudioLauncher.launch(Manifest.permission.RECORD_AUDIO)
                                    } else if (isBtVoiceBridgeConnected) {
                                        HidDeviceService.triggerAgentStart(context)
                                    } else {
                                        localVoiceMode = "agent"
                                        isManualLocalDictation = false
                                        isSilentManualRestart = false
                                        val sid = dev.aleian.pockethid.voice.VoiceSessionId.next("mob")
                                        activeVoiceSessionId = sid
                                        val langCode = if (settings.voiceLanguage == AppLanguage.VIETNAMESE) "vi-VN" else "en-US"
                                        voiceController.startListening(
                                            langCode,
                                            effectiveLocalSilenceTimeoutMs("agent", settings.voiceSilenceTimeoutMs)
                                        )
                                        if (voiceController.state.value == VoiceState.LISTENING) {
                                            registerLocalBridgeSession(sid)
                                        }
                                    }
                                }
                                .padding(horizontal = 8.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.Center,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                imageVector = Icons.Default.Bolt,
                                contentDescription = null,
                                tint = AccentAmber,
                                modifier = Modifier.size(16.dp)
                            )
                            Spacer(modifier = Modifier.width(3.dp))
                            Text(
                                text = PocketStrings.oneHandAgentButton(lang),
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = AccentAmber,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }

                    if (isRightHanded) {
                        pcMicBtn(Modifier.weight(1f))
                        phoneMicBtn(Modifier.weight(1f))
                        agentBtn(Modifier.weight(1f))
                    } else {
                        agentBtn(Modifier.weight(1f))
                        phoneMicBtn(Modifier.weight(1f))
                        pcMicBtn(Modifier.weight(1f))
                    }
                }
            }

            // QUICK ACTION CONTROLLER (biased toward chosen thumb edge)
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = controlBarPaddingStart, end = controlBarPaddingEnd)
                    .clip(RoundedCornerShape(14.dp))
                    .background(SurfaceContainerLowest)
                    .border(1.dp, DarkBorder, RoundedCornerShape(14.dp))
                    .padding(6.dp)
            ) {
                if (subMode == OneHandSubMode.WEB) {
                    // WEB QUICK ACTIONS
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        OneHandQuickButton(
                            icon = Icons.AutoMirrored.Filled.ArrowBack,
                            label = PocketStrings.oneHandBack(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.WebAction.Back, PocketStrings.oneHandFeedbackBack(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.AutoMirrored.Filled.ArrowForward,
                            label = PocketStrings.oneHandForward(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.WebAction.Forward, PocketStrings.oneHandFeedbackForward(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.Home,
                            label = PocketStrings.oneHandWebHome(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.WebAction.Home, PocketStrings.oneHandWebHome(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.Refresh,
                            label = PocketStrings.oneHandWebReload(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.WebAction.Refresh, PocketStrings.oneHandWebReload(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.Add,
                            label = "+ Tab",
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.WebAction.NewTab, "New Tab") }
                        )
                    }
                } else {
                    // VIDEO QUICK ACTIONS
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        OneHandQuickButton(
                            icon = Icons.Default.SkipPrevious,
                            label = PocketStrings.oneHandVideoPrev(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.PrevTrack, PocketStrings.oneHandVideoPrev(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.FastRewind,
                            label = "-10s",
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.SeekBackward, PocketStrings.oneHandSeekBack(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.PlayArrow,
                            label = PocketStrings.oneHandVideoPlayPause(settings.language),
                            isAccent = true,
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.PlayPause, PocketStrings.oneHandFeedbackPlayPause(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.FastForward,
                            label = "+10s",
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.SeekForward, PocketStrings.oneHandSeekForward(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.Default.SkipNext,
                            label = PocketStrings.oneHandVideoNext(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.NextTrack, PocketStrings.oneHandVideoNext(settings.language)) }
                        )
                        OneHandQuickButton(
                            icon = Icons.AutoMirrored.Filled.VolumeMute,
                            label = PocketStrings.oneHandVideoMute(settings.language),
                            modifier = Modifier.weight(1f),
                            onClick = { dispatchAction(PocketAction.VideoAction.Mute, PocketStrings.oneHandVideoMute(settings.language)) }
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun OneHandQuickButton(
    icon: ImageVector,
    label: String,
    isAccent: Boolean = false,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(8.dp))
            .background(if (isAccent) PrimaryContainer else SurfaceCard)
            .pocketClickable(onClickLabel = label, onClick = onClick)
            .padding(horizontal = 4.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(2.dp)
        ) {
            Icon(
                imageVector = icon,
                contentDescription = label,
                tint = if (isAccent) OnPrimaryContainer else TextPrimary,
                modifier = Modifier.size(18.dp)
            )
            Text(
                text = label,
                fontSize = 9.sp,
                fontWeight = if (isAccent) FontWeight.Bold else FontWeight.Medium,
                color = if (isAccent) OnPrimaryContainer else TextSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}
