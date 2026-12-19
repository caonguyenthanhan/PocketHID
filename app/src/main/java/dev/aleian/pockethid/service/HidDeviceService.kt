package dev.aleian.pockethid.service

import android.Manifest
import android.annotation.SuppressLint
import android.app.ForegroundServiceStartNotAllowedException
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Binder
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.annotation.RequiresApi
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import dev.aleian.pockethid.MainActivity
import dev.aleian.pockethid.R
import dev.aleian.pockethid.audio.AudioEvent
import dev.aleian.pockethid.audio.AudioFeedbackManager
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.BtVoiceCommand
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.haptic.HapticEvent
import dev.aleian.pockethid.haptic.HapticFeedbackManager
import dev.aleian.pockethid.mapping.TextInjector
import dev.aleian.pockethid.mapping.VoiceAgentHidFallback
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.FocusLockController
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.stats.DeviceTelemetryTracker
import dev.aleian.pockethid.stats.UsageStatsStore
import dev.aleian.pockethid.time.SystemMonotonicClock
import dev.aleian.pockethid.transport.BtHidTransport
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.voice.AndroidVoicePlatform
import dev.aleian.pockethid.voice.LockScreenAudioStreamer
import dev.aleian.pockethid.voice.VoiceInputController
import dev.aleian.pockethid.voice.VoiceState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale

class HidDeviceService : Service() {

    companion object {
        private const val TAG = "HidDeviceService"
        const val CHANNEL_ID = "pockethid_service_channel"
        const val NOTIFICATION_ID = 101

        const val ACTION_START = "dev.aleian.pockethid.action.START"
        const val ACTION_STOP = "dev.aleian.pockethid.action.STOP"
        const val ACTION_VOICE_START = "dev.aleian.pockethid.action.VOICE_START"
        const val ACTION_AGENT_START = "dev.aleian.pockethid.action.AGENT_START"
        const val ACTION_VOICE_FINISH = "dev.aleian.pockethid.action.VOICE_FINISH"
        const val ACTION_VOICE_CANCEL = "dev.aleian.pockethid.action.VOICE_CANCEL"
        const val ACTION_REFRESH_FGS_TYPE = "dev.aleian.pockethid.action.REFRESH_FGS_TYPE"

        private const val FINISH_RESCUE_TIMEOUT_MS = 1_200L
        private const val TELEMETRY_INTERVAL_MS = 30_000L

        private val _voiceFeedback = MutableSharedFlow<String>(extraBufferCapacity = 8)
        val voiceFeedback: SharedFlow<String> = _voiceFeedback.asSharedFlow()

        /**
         * Pure testable helper resolving the safe Android 14+ foreground service type mask.
         * Only includes [ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE] when `RECORD_AUDIO`
         * is already granted so starting the service never throws `SecurityException`.
         */
        fun resolveForegroundServiceType(hasMicPermission: Boolean): Int {
            return if (hasMicPermission && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE or
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            } else {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
            }
        }

        fun startService(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_START
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stopService(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_STOP
            }
            context.startService(intent)
        }

        fun triggerVoiceStart(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_VOICE_START
            }
            context.startService(intent)
        }

        fun triggerAgentStart(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_AGENT_START
            }
            context.startService(intent)
        }

        fun triggerVoiceFinish(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_VOICE_FINISH
            }
            context.startService(intent)
        }

        fun triggerVoiceCancel(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_VOICE_CANCEL
            }
            context.startService(intent)
        }

        fun refreshForegroundServiceType(context: Context) {
            val intent = Intent(context, HidDeviceService::class.java).apply {
                action = ACTION_REFRESH_FGS_TYPE
            }
            runCatching { context.startService(intent) }
        }
    }

    inner class LocalBinder : Binder() {
        val service: HidDeviceService
            get() = this@HidDeviceService
        val transport: InputTransport
            get() = this@HidDeviceService.transport
    }

    private val binder = LocalBinder()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    lateinit var transport: BtHidTransport
        private set

    private var wakeLock: PowerManager.WakeLock? = null
    private lateinit var voicePlatform: AndroidVoicePlatform
    private lateinit var voiceController: VoiceInputController
    private lateinit var lockScreenStreamer: LockScreenAudioStreamer

    private var isTier1SessionActive: Boolean = false
    private var isTier2StreamActive: Boolean = false
    private var activeVoiceMode: String = "dictation"
    private var voiceSessionStartMs: Long = 0L
    private var finishRescueJob: Job? = null
    private var lastPartialSentMs: Long = 0L
    private var lastPartialSentText: String = ""
    private var lastStatusNotificationText: String = ""
    private var lastKnownConnected: Boolean = false

    override fun onCreate() {
        super.onCreate()
        Log.d(TAG, "HidDeviceService onCreate")
        UsageStatsStore.init(applicationContext)
        createNotificationChannel()

        val powerManager = getSystemService(Context.POWER_SERVICE) as? PowerManager
        wakeLock = powerManager?.newWakeLock(
            PowerManager.PARTIAL_WAKE_LOCK,
            "PocketHID::ServiceWakeLock"
        )

        transport = BtHidTransport(applicationContext)
        transport.register()

        voicePlatform = AndroidVoicePlatform(applicationContext)
        voiceController = VoiceInputController(voicePlatform)
        lockScreenStreamer = LockScreenAudioStreamer(applicationContext, scope)

        observeConnectionState()
        observeBluetoothVoiceCommands()
        observeTier1VoiceLifecycle()
        startTelemetryAndStatsLoop()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_VOICE_START -> {
                scope.launch {
                    val lang = if (SettingsRepository.settings.value.voiceLanguage == AppLanguage.VIETNAMESE) {
                        "vi"
                    } else {
                        "en"
                    }
                    handleStartVoice(lang, mode = "dictation")
                }
                return START_NOT_STICKY
            }
            ACTION_AGENT_START -> {
                scope.launch {
                    val lang = if (SettingsRepository.settings.value.voiceLanguage == AppLanguage.VIETNAMESE) {
                        "vi"
                    } else {
                        "en"
                    }
                    handleStartVoice(lang, mode = "agent")
                }
                return START_NOT_STICKY
            }
            ACTION_VOICE_FINISH -> {
                scope.launch { handleFinishVoice() }
                return START_NOT_STICKY
            }
            ACTION_VOICE_CANCEL -> {
                scope.launch { handleCancelVoice() }
                return START_NOT_STICKY
            }
            ACTION_REFRESH_FGS_TYPE -> {
                refreshForegroundNotificationSafe()
                return START_NOT_STICKY
            }
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val hasBtConnect = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.BLUETOOTH_CONNECT
            ) == PackageManager.PERMISSION_GRANTED
            if (!hasBtConnect) {
                Log.w(TAG, "BLUETOOTH_CONNECT permission missing; stopping HidDeviceService safely")
                stopSelf()
                return START_NOT_STICKY
            }
        }

        val initialText = PocketStrings.notifInitializing(SettingsRepository.settings.value.language)
        lastStatusNotificationText = initialText
        try {
            startInForeground(buildNotification(initialText))
        } catch (e: SecurityException) {
            Log.e(TAG, "SecurityException starting foreground service; stopping safely", e)
            stopSelf()
            return START_NOT_STICKY
        } catch (e: IllegalStateException) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && isForegroundStartNotAllowed(e)) {
                Log.e(TAG, "ForegroundServiceStartNotAllowedException; stopping safely", e)
            } else {
                Log.e(TAG, "IllegalStateException starting foreground service; stopping safely", e)
            }
            stopSelf()
            return START_NOT_STICKY
        }

        return START_NOT_STICKY
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private fun isForegroundStartNotAllowed(e: Throwable): Boolean {
        return e is ForegroundServiceStartNotAllowedException
    }

    private fun hasMicPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    private fun isScreenLocked(): Boolean {
        val km = getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager
        val pm = getSystemService(Context.POWER_SERVICE) as? PowerManager
        return (km?.isKeyguardLocked == true) || (pm?.isInteractive == false)
    }

    private fun startInForeground(notification: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val fgsType = resolveForegroundServiceType(hasMicPermission())
            startForeground(NOTIFICATION_ID, notification, fgsType)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun refreshForegroundNotificationSafe() {
        val status = lastStatusNotificationText.ifBlank {
            PocketStrings.notifReady(SettingsRepository.settings.value.language)
        }
        runCatching {
            startInForeground(buildNotification(status))
        }.onFailure { err ->
            Log.w(TAG, "Unable to refresh foreground service type: ${err.message}")
        }
    }

    private fun observeConnectionState() {
        scope.launch {
            combine(
                transport.connectionState,
                SettingsRepository.settings.map { it.language }.distinctUntilChanged()
            ) { state, lang ->
                state to lang
            }.collectLatest { (state, lang) ->
                when (state) {
                    is ConnectionState.Connected -> {
                        lastKnownConnected = true
                        @SuppressLint("MissingPermission")
                        val deviceName = state.device.name ?: state.device.address
                        lastStatusNotificationText = PocketStrings.notifConnected(lang, deviceName)
                        updateNotification(lastStatusNotificationText)
                        acquireWakeLock()
                        // Service owns BluetoothVoiceBridge lifecycle so locking screen never drops RFCOMM
                        BluetoothVoiceBridge.syncWithHostDevice(state.device)
                    }
                    is ConnectionState.Connecting -> {
                        lastKnownConnected = false
                        @SuppressLint("MissingPermission")
                        val target = state.device?.name
                            ?: if (lang == AppLanguage.VIETNAMESE) "máy tính" else "host"
                        lastStatusNotificationText = PocketStrings.notifConnecting(lang, target)
                        updateNotification(lastStatusNotificationText)
                        acquireWakeLock()
                    }
                    is ConnectionState.Disconnected -> {
                        lastKnownConnected = false
                        lastStatusNotificationText = PocketStrings.notifReady(lang)
                        updateNotification(lastStatusNotificationText)
                        releaseWakeLock()
                        FocusLockController.reset()
                        BluetoothVoiceBridge.syncWithHostDevice(null)
                        if (isTier1SessionActive || isTier2StreamActive) {
                            handleCancelVoice()
                        }
                    }
                    is ConnectionState.Disconnecting -> {
                        lastKnownConnected = false
                        lastStatusNotificationText = PocketStrings.notifDisconnecting(lang)
                        updateNotification(lastStatusNotificationText)
                        releaseWakeLock()
                    }
                    is ConnectionState.Error -> {
                        lastKnownConnected = false
                        lastStatusNotificationText = PocketStrings.notifError(lang, state.message)
                        updateNotification(lastStatusNotificationText)
                        releaseWakeLock()
                        FocusLockController.reset()
                        BluetoothVoiceBridge.syncWithHostDevice(null)
                    }
                }
            }
        }
    }

    private fun observeBluetoothVoiceCommands() {
        scope.launch {
            BluetoothVoiceBridge.incomingCommands.collect { command ->
                when (command) {
                    is BtVoiceCommand.StartVoice -> handleStartVoice(command.language, mode = command.mode)
                    BtVoiceCommand.FinishVoice -> handleFinishVoice()
                    BtVoiceCommand.CancelVoice, BtVoiceCommand.StopVoice -> handleCancelVoice()
                }
            }
        }
    }

    private suspend fun handleStartVoice(requestedLang: String, mode: String = "dictation") {
        val currentSettings = SettingsRepository.settings.value
        val appLang = currentSettings.language
        val resolvedMode = if (mode.equals("agent", ignoreCase = true)) "agent" else "dictation"

        if (!hasMicPermission()) {
            val errMsg = if (appLang == AppLanguage.VIETNAMESE) {
                "Cần cấp quyền Micro trên ĐT"
            } else {
                "Mic permission required on phone"
            }
            BluetoothVoiceBridge.sendStatus("error", error = errMsg)
            _voiceFeedback.tryEmit(errMsg)
            return
        }

        // Ensure Android 14+ foreground service includes MICROPHONE type now that RECORD_AUDIO is granted
        refreshForegroundNotificationSafe()

        // Clean any prior active session
        if (isTier2StreamActive) {
            isTier2StreamActive = false
            lockScreenStreamer.stop(commit = false)
        }
        if (isTier1SessionActive) {
            finishRescueJob?.cancel()
            isTier1SessionActive = false
            withContext(Dispatchers.Main.immediate) { voiceController.cancel() }
        }

        activeVoiceMode = resolvedMode
        BluetoothVoiceBridge.setRemoteVoiceMode(resolvedMode)

        val normalizedLang = when (requestedLang.lowercase(Locale.ROOT)) {
            "vi", "vi-vn" -> "vi"
            "en", "en-us" -> "en"
            else -> if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi" else "en"
        }
        val locale = if (normalizedLang == "vi") "vi-VN" else "en-US"

        AudioFeedbackManager.play(AudioEvent.VOICE_LISTENING_STARTED)
        if (currentSettings.hapticsEnabled) {
            HapticFeedbackManager.play(HapticEvent.ACTION_ACCEPTED)
        }

        // Tier-2 Lock-Screen AudioRecord -> IMA-ADPCM -> PC STT when screen is locked/off
        if (isScreenLocked() && BluetoothVoiceBridge.isConnected) {
            startTier2LockScreenStream(normalizedLang, appLang, resolvedMode)
            return
        }

        // Tier-1 Unlocked Android SpeechRecognizer
        isTier1SessionActive = true
        voiceSessionStartMs = SystemMonotonicClock.elapsedRealtimeMs()
        lastPartialSentText = ""

        val started = withContext(Dispatchers.Main.immediate) {
            voiceController.startListening(locale)
            voiceController.state.value == VoiceState.LISTENING
        }
        if (started) {
            BluetoothVoiceBridge.sendStatus("listening")
            val notifMsg = if (resolvedMode == "agent") {
                PocketStrings.notifAgentListening(appLang, lockScreenStream = false)
            } else {
                PocketStrings.notifVoiceListening(appLang, lockScreenStream = false)
            }
            updateNotification(notifMsg)
        } else {
            isTier1SessionActive = false
            // Fallback seamlessly to Tier-2 if BT RFCOMM bridge is connected
            if (BluetoothVoiceBridge.isConnected) {
                startTier2LockScreenStream(normalizedLang, appLang, resolvedMode)
            } else {
                val errMsg = "Speech recognizer unavailable"
                BluetoothVoiceBridge.sendStatus("error", error = errMsg)
                _voiceFeedback.tryEmit(errMsg)
            }
        }
    }

    private suspend fun startTier2LockScreenStream(
        language: String,
        appLang: AppLanguage,
        mode: String = "dictation"
    ) {
        val started = lockScreenStreamer.start(language = language, mode = mode) { autoDurSec ->
            isTier2StreamActive = false
            UsageStatsStore.recordVoiceStreamDuration(autoDurSec, committed = true)
            BluetoothVoiceBridge.sendStatus("processing")
            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
        }
        if (started) {
            isTier2StreamActive = true
            voiceSessionStartMs = SystemMonotonicClock.elapsedRealtimeMs()
            val statusMsg = if (mode == "agent") {
                if (appLang == AppLanguage.VIETNAMESE) {
                    "🔒⚡ Đang thu lệnh Agent (khóa)..."
                } else {
                    "🔒⚡ Streaming Agent (locked)..."
                }
            } else {
                if (appLang == AppLanguage.VIETNAMESE) {
                    "🔒 Đang thu âm (khóa màn hình)..."
                } else {
                    "🔒 Streaming mic (lock screen)..."
                }
            }
            BluetoothVoiceBridge.sendStatus("listening", partialText = statusMsg)
            val notifMsg = if (mode == "agent") {
                PocketStrings.notifAgentListening(appLang, lockScreenStream = true)
            } else {
                PocketStrings.notifVoiceListening(appLang, lockScreenStream = true)
            }
            updateNotification(notifMsg)
        } else {
            isTier2StreamActive = false
            val errMsg = if (appLang == AppLanguage.VIETNAMESE) {
                "Không thể mở micro khi khóa màn hình"
            } else {
                "Unable to capture lock-screen audio"
            }
            BluetoothVoiceBridge.sendStatus("error", error = errMsg)
            _voiceFeedback.tryEmit(errMsg)
        }
    }

    private suspend fun handleFinishVoice() {
        val appLang = SettingsRepository.settings.value.language
        if (isTier2StreamActive) {
            isTier2StreamActive = false
            val durSec = lockScreenStreamer.stop(commit = true)
            UsageStatsStore.recordVoiceStreamDuration(durSec, committed = true)
            BluetoothVoiceBridge.sendStatus("processing")
            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
            delay(800L)
            if (!isTier1SessionActive && !isTier2StreamActive) {
                updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
            }
            return
        }

        if (isTier1SessionActive) {
            BluetoothVoiceBridge.sendStatus("processing")
            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
            withContext(Dispatchers.Main.immediate) {
                voiceController.finishListening()
            }
            finishRescueJob?.cancel()
            finishRescueJob = scope.launch {
                delay(FINISH_RESCUE_TIMEOUT_MS)
                if (isTier1SessionActive && voiceController.isFinishingForCommit) {
                    val rescued = voiceController.commitPendingPartialIfNeeded()
                    if (!rescued) {
                        isTier1SessionActive = false
                        voiceController.cancel()
                        BluetoothVoiceBridge.sendStatus("idle")
                        updateNotification(
                            lastStatusNotificationText.ifBlank {
                                PocketStrings.notifReady(SettingsRepository.settings.value.language)
                            }
                        )
                    }
                }
            }
            return
        }

        BluetoothVoiceBridge.sendStatus("idle")
    }

    private suspend fun handleCancelVoice() {
        val appLang = SettingsRepository.settings.value.language
        finishRescueJob?.cancel()
        finishRescueJob = null

        if (isTier2StreamActive) {
            isTier2StreamActive = false
            lockScreenStreamer.stop(commit = false)
        }
        if (isTier1SessionActive) {
            isTier1SessionActive = false
            withContext(Dispatchers.Main.immediate) {
                voiceController.cancel()
            }
        }
        activeVoiceMode = "dictation"
        BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
        BluetoothVoiceBridge.sendStatus("idle")
        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
    }

    private fun observeTier1VoiceLifecycle() {
        // Stream throttled live partial transcripts (~250ms)
        scope.launch {
            voiceController.partialTranscript.collect { partial ->
                if (!isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING || partial.isBlank()) {
                    return@collect
                }
                if (partial == lastPartialSentText) return@collect
                val now = SystemMonotonicClock.elapsedRealtimeMs()
                val elapsed = now - lastPartialSentMs
                if (elapsed < 250L) {
                    delay(250L - elapsed)
                }
                if (!isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING) return@collect
                lastPartialSentMs = SystemMonotonicClock.elapsedRealtimeMs()
                lastPartialSentText = partial
                BluetoothVoiceBridge.sendStatus("listening", partialText = partial)
            }
        }

        // Handle Tier-1 VoiceState transitions
        scope.launch {
            voiceController.state.collect { voiceState ->
                if (!isTier1SessionActive && voiceState == VoiceState.IDLE) return@collect
                val currentSettings = SettingsRepository.settings.value
                val appLang = currentSettings.language
                val isVi = appLang == AppLanguage.VIETNAMESE

                when (voiceState) {
                    VoiceState.LISTENING -> Unit
                    VoiceState.PROCESSING -> {
                        if (isTier1SessionActive) {
                            BluetoothVoiceBridge.sendStatus("processing")
                            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
                        }
                    }
                    VoiceState.RESULT -> {
                        finishRescueJob?.cancel()
                        finishRescueJob = null
                        AudioFeedbackManager.play(AudioEvent.VOICE_RESULT)

                        val transcript = voiceController.transcript.value.trim()
                        val durSec = if (voiceSessionStartMs > 0L) {
                            ((SystemMonotonicClock.elapsedRealtimeMs() - voiceSessionStartMs) / 1000L).coerceAtLeast(1L)
                        } else {
                            1L
                        }
                        val wasSessionActive = isTier1SessionActive
                        val completedMode = activeVoiceMode
                        isTier1SessionActive = false
                        activeVoiceMode = "dictation"
                        BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
                        voiceController.cancel()
                        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })

                        if (transcript.isNotBlank()) {
                            if (completedMode == "agent") {
                                UsageStatsStore.recordVoiceUtterance(
                                    text = transcript,
                                    durationSeconds = durSec,
                                    isCommand = true
                                )
                                val sentAgent = BluetoothVoiceBridge.sendAgentCommand(transcript)
                                if (sentAgent) {
                                    BluetoothVoiceBridge.sendStatus("idle")
                                    _voiceFeedback.tryEmit(PocketStrings.agentCommandSent(appLang))
                                } else if (transport.isConnected) {
                                    val summary = VoiceAgentHidFallback.execute(transcript, transport)
                                    _voiceFeedback.tryEmit(
                                        if (summary != null) {
                                            PocketStrings.agentHidExecuted(appLang, summary)
                                        } else {
                                            PocketStrings.agentUnmatched(appLang)
                                        }
                                    )
                                    if (wasSessionActive) {
                                        BluetoothVoiceBridge.sendStatus("idle")
                                    }
                                } else if (wasSessionActive) {
                                    BluetoothVoiceBridge.sendStatus("idle")
                                }
                            } else {
                                UsageStatsStore.recordVoiceUtterance(
                                    text = transcript,
                                    durationSeconds = durSec,
                                    isCommand = false
                                )
                                val sentViaBtRfcomm = BluetoothVoiceBridge.sendUnicodeText(
                                    text = transcript,
                                    autoCommands = true
                                )
                                if (sentViaBtRfcomm) {
                                    BluetoothVoiceBridge.sendStatus("idle")
                                    _voiceFeedback.tryEmit(PocketStrings.oneHandVoiceLanSent(appLang))
                                } else if (transport.isConnected) {
                                    val formatted = TextInjector.formatDictationText(
                                        rawText = transcript,
                                        appendTrailingSpace = currentSettings.voiceAppendTrailingSpace,
                                        applyInlinePunctuation = currentSettings.voiceInlinePunctuation
                                    )
                                    if (formatted.isNotEmpty()) {
                                        TextInjector.injectText(
                                            text = formatted,
                                            transport = transport,
                                            pasteDelayMs = currentSettings.pasteDelayMs
                                        )
                                    }
                                    _voiceFeedback.tryEmit(formatted.take(36))
                                    if (wasSessionActive) {
                                        BluetoothVoiceBridge.sendStatus("idle")
                                    }
                                } else if (wasSessionActive) {
                                    BluetoothVoiceBridge.sendStatus("idle")
                                }
                            }
                        } else if (wasSessionActive) {
                            BluetoothVoiceBridge.sendStatus("idle")
                        }
                    }
                    VoiceState.ERROR -> {
                        finishRescueJob?.cancel()
                        finishRescueJob = null
                        val wasSessionActive = isTier1SessionActive
                        isTier1SessionActive = false
                        voiceController.cancel()

                        // If screen got locked while starting Tier-1, escalate seamlessly to Tier-2!
                        if (wasSessionActive && isScreenLocked() && BluetoothVoiceBridge.isConnected) {
                            val langCode = if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi" else "en"
                            startTier2LockScreenStream(langCode, appLang, activeVoiceMode)
                            return@collect
                        }

                        AudioFeedbackManager.play(AudioEvent.VOICE_ERROR)
                        HapticFeedbackManager.play(HapticEvent.ERROR)
                        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                        val errMsg = if (!hasMicPermission()) {
                            if (isVi) "Cần cấp quyền Micro trên ĐT" else "Mic permission denied"
                        } else {
                            if (isVi) "Không nghe rõ (Thử lại)" else "No speech detected"
                        }
                        if (wasSessionActive) {
                            BluetoothVoiceBridge.sendStatus("error", error = errMsg)
                            _voiceFeedback.tryEmit(errMsg)
                        }
                    }
                    VoiceState.UNAVAILABLE -> {
                        finishRescueJob?.cancel()
                        finishRescueJob = null
                        val wasSessionActive = isTier1SessionActive
                        isTier1SessionActive = false
                        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                        if (wasSessionActive) {
                            BluetoothVoiceBridge.sendStatus("error", error = "Voice unavailable")
                            _voiceFeedback.tryEmit(if (isVi) "Giọng nói không khả dụng" else "Voice unavailable")
                        }
                    }
                    VoiceState.IDLE -> {
                        if (isTier1SessionActive) {
                            finishRescueJob?.cancel()
                            finishRescueJob = null
                            isTier1SessionActive = false
                            BluetoothVoiceBridge.sendStatus("idle")
                            updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                        }
                    }
                }
            }
        }
    }

    private fun startTelemetryAndStatsLoop() {
        scope.launch(Dispatchers.IO) {
            var lastTickMs = SystemMonotonicClock.elapsedRealtimeMs()
            // Sample immediately on service start so Settings UI has real data right away
            val initialSnap = runCatching { DeviceTelemetryTracker.sample(applicationContext) }.getOrNull()
            if (initialSnap != null && BluetoothVoiceBridge.isConnected) {
                BluetoothVoiceBridge.sendPhoneTelemetry(initialSnap)
            }

            while (isActive) {
                delay(TELEMETRY_INTERVAL_MS)
                val nowMs = SystemMonotonicClock.elapsedRealtimeMs()
                val deltaSec = ((nowMs - lastTickMs) / 1000L).coerceIn(1L, 120L)
                lastTickMs = nowMs

                val connected = lastKnownConnected || BluetoothVoiceBridge.isConnected
                UsageStatsStore.recordHeartbeat(deltaSec, isConnected = connected)

                val snap = runCatching { DeviceTelemetryTracker.sample(applicationContext) }.getOrNull()
                    ?: continue

                if (BluetoothVoiceBridge.isConnected) {
                    BluetoothVoiceBridge.sendPhoneTelemetry(snap)
                } else {
                    val s = SettingsRepository.settings.value
                    if (s.desktopBridgeEnabled &&
                        DesktopLanBridgeClient.validateConfig(
                            s.desktopBridgeHost,
                            s.desktopBridgePort,
                            s.desktopBridgeToken
                        ) == null
                    ) {
                        DesktopLanBridgeClient.reportPhoneTelemetry(
                            host = s.desktopBridgeHost,
                            port = s.desktopBridgePort,
                            token = s.desktopBridgeToken,
                            snapshot = snap
                        )
                    }
                }
            }
        }
    }

    private fun acquireWakeLock() {
        try {
            if (wakeLock?.isHeld == false) {
                wakeLock?.acquire()
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error acquiring wake lock", e)
        }
    }

    private fun releaseWakeLock() {
        try {
            if (wakeLock?.isHeld == true) {
                wakeLock?.release()
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error releasing wake lock", e)
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                getString(R.string.notification_channel_name),
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = getString(R.string.notification_channel_desc)
                setShowBadge(false)
                lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            }
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(channel)
        }
    }

    private fun buildServiceActionPendingIntent(action: String, requestCode: Int): PendingIntent {
        val intent = Intent(this, HidDeviceService::class.java).apply {
            this.action = action
        }
        return PendingIntent.getService(
            this,
            requestCode,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    private fun buildNotification(statusText: String): Notification {
        val lang = SettingsRepository.settings.value.language
        val launchIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("PocketHID")
            .setContentText(statusText)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setOngoing(true)
            .setContentIntent(pendingIntent)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)

        val isVoiceActive = isTier1SessionActive || isTier2StreamActive
        if (isVoiceActive) {
            builder.addAction(
                android.R.drawable.ic_media_pause,
                if (activeVoiceMode == "agent") {
                    PocketStrings.voiceBtnRunAgent(lang)
                } else {
                    PocketStrings.notifActionFinishCommit(lang)
                },
                buildServiceActionPendingIntent(ACTION_VOICE_FINISH, 201)
            )
            builder.addAction(
                android.R.drawable.ic_menu_close_clear_cancel,
                PocketStrings.notifActionCancel(lang),
                buildServiceActionPendingIntent(ACTION_VOICE_CANCEL, 202)
            )
        } else if (lastKnownConnected || BluetoothVoiceBridge.isConnected) {
            builder.addAction(
                android.R.drawable.ic_btn_speak_now,
                PocketStrings.notifActionRecord(lang),
                buildServiceActionPendingIntent(ACTION_VOICE_START, 200)
            )
            builder.addAction(
                android.R.drawable.ic_menu_manage,
                PocketStrings.notifActionAgent(lang),
                buildServiceActionPendingIntent(ACTION_AGENT_START, 203)
            )
        }

        return builder.build()
    }

    private fun updateNotification(statusText: String) {
        try {
            val manager = getSystemService(NotificationManager::class.java)
            manager?.notify(NOTIFICATION_ID, buildNotification(statusText))
        } catch (e: SecurityException) {
            Log.w(TAG, "Unable to update notification (permission denied)", e)
        }
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        super.onDestroy()
        Log.d(TAG, "HidDeviceService onDestroy")
        finishRescueJob?.cancel()
        runCatching { voiceController.cleanup() }
        BluetoothVoiceBridge.disconnect()
        scope.cancel()
        releaseWakeLock()
        transport.unregister()
    }
}
