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
import android.media.AudioManager
import android.os.Binder
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.speech.SpeechRecognizer
import android.util.Log
import androidx.annotation.RequiresApi
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import dev.aleian.pockethid.MainActivity
import dev.aleian.pockethid.R
import dev.aleian.pockethid.audio.AudioEvent
import dev.aleian.pockethid.audio.AudioFeedbackManager
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.BtBridgeState
import dev.aleian.pockethid.bridge.BtVoiceCommand
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.haptic.HapticEvent
import dev.aleian.pockethid.haptic.HapticFeedbackManager
import dev.aleian.pockethid.mapping.TextInjector
import dev.aleian.pockethid.mapping.VoiceAgentHidFallback
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.FocusLockController
import dev.aleian.pockethid.model.GlossarySyncHelper
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.stats.DeviceTelemetryTracker
import dev.aleian.pockethid.stats.UsageStatsStore
import dev.aleian.pockethid.time.SystemMonotonicClock
import dev.aleian.pockethid.transport.BtHidTransport
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.voice.AndroidVoicePlatform
import dev.aleian.pockethid.voice.LockScreenAudioStreamer
import dev.aleian.pockethid.voice.MicBusyPolicy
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
import kotlinx.coroutines.flow.drop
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
        private const val PARTIAL_STREAM_THROTTLE_MS = 150L
        private const val WATCHDOG_INTERVAL_MS = 150L
        private const val CONTINUOUS_RESTART_DELAY_MS = 120L
        private const val MANUAL_STT_SILENCE_HINT_MS = 5_000L
        private const val AGENT_MAX_SILENCE_TIMEOUT_MS = 1_100L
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
    private val mainHandler = Handler(Looper.getMainLooper())
    lateinit var transport: BtHidTransport
        private set

    private var wakeLock: PowerManager.WakeLock? = null
    private lateinit var voicePlatform: AndroidVoicePlatform
    private lateinit var voiceController: VoiceInputController
    private lateinit var lockScreenStreamer: LockScreenAudioStreamer

    private var isTier1SessionActive: Boolean = false
    private var isTier2StreamActive: Boolean = false
    @Volatile
    private var activeSessionId: String = ""
    @Volatile
    private var tier2SessionId: String = ""
    private var activeVoiceMode: String = "dictation"
    private var activeVoiceLocale: String = "vi-VN"
    private var effectiveSilenceTimeoutMs: Long = MANUAL_STT_SILENCE_HINT_MS
    private var voiceSessionStartMs: Long = 0L
    private var finishRescueJob: Job? = null
    private var lastPartialSentMs: Long = 0L
    private var lastPartialSentText: String = ""
    private var lastObservedPartialText: String = ""
    private var lastPartialChangedMs: Long = 0L
    private var continuousSessionActive: Boolean = false
    private var isManualDictationActive: Boolean = false
    private var isAutoContinuingClause: Boolean = false
    private var lastContinuousActivityMs: Long = 0L
    private var lastAppliedIncomingGlossaryTs: Long = -1L
    private var silenceWatchdogRunnable: Runnable? = null
    private var continuousRestartRunnable: Runnable? = null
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
        observeGlossarySync()
        observeRejectedBluetoothAcks()
        observeTier1VoiceLifecycle()
        startTelemetryAndStatsLoop()
    }

    private fun observeRejectedBluetoothAcks() {
        scope.launch {
            BluetoothVoiceBridge.rejectedAcks.collect { ack ->
                val isVi = SettingsRepository.settings.value.language == AppLanguage.VIETNAMESE
                val detail = ack.reason.ifBlank { ack.action.ifBlank { "rejected" } }
                val msg = if (isVi) "PC không áp dụng ($detail)" else "PC ignored ($detail)"
                Log.w(TAG, "Bluetooth ack rejected: action=${ack.action} reason=${ack.reason}")
                _voiceFeedback.tryEmit(msg)
            }
        }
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

    private fun detectMicBusyReason(): String? {
        val am = getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return null
        return runCatching {
            MicBusyPolicy.detectCallOrMuteReason(am.mode, am.isMicrophoneMute)
        }.getOrNull()
    }

    private suspend fun reportMicBusy(reason: String, appLang: AppLanguage) {
        val sid = activeSessionId
        activeVoiceMode = "dictation"
        BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
        BluetoothVoiceBridge.sendStatus(state = "mic_busy", error = reason, sessionId = sid)
        val msg = if (appLang == AppLanguage.VIETNAMESE) {
            "Mic ĐT đang bận — chuyển sang Mic PC"
        } else {
            "Phone mic busy — falling back to PC mic"
        }
        _voiceFeedback.tryEmit(msg)
        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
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
                        if (isTier1SessionActive || isTier2StreamActive || continuousSessionActive) {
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

    private fun observeGlossarySync() {
        // Push phone glossary on each BT RFCOMM connect so both sides reconcile Last-Write-Wins
        scope.launch(Dispatchers.IO) {
            var prevState = BtBridgeState.DISCONNECTED
            BluetoothVoiceBridge.bridgeState.collect { state ->
                if (state == BtBridgeState.CONNECTED && prevState != BtBridgeState.CONNECTED) {
                    val localPayload = GlossarySyncHelper.fromSettings(SettingsRepository.settings.value)
                    BluetoothVoiceBridge.sendGlossarySync(localPayload)
                }
                prevState = state
            }
        }

        // Apply incoming PC glossary payloads via Last-Write-Wins (reply if phone is newer)
        scope.launch(Dispatchers.IO) {
            BluetoothVoiceBridge.incomingGlossarySync.collect { incoming ->
                val local = GlossarySyncHelper.fromSettings(SettingsRepository.settings.value)
                when {
                    incoming.updatedAt > local.updatedAt ||
                        (incoming.updatedAt == local.updatedAt && incoming.migrationVersion > local.migrationVersion) -> {
                        lastAppliedIncomingGlossaryTs = incoming.updatedAt
                        SettingsRepository.applyGlossarySync(incoming)
                    }
                    local.updatedAt > incoming.updatedAt ||
                        (local.updatedAt == incoming.updatedAt && local.migrationVersion > incoming.migrationVersion) -> {
                        BluetoothVoiceBridge.sendGlossarySync(local)
                    }
                }
            }
        }

        // Push local user glossary edits to BT (or LAN fallback if BT disconnected)
        scope.launch(Dispatchers.IO) {
            SettingsRepository.settings
                .map { it.glossaryUpdatedAtSec }
                .distinctUntilChanged()
                .drop(1)
                .collect { updatedAtSec ->
                    if (updatedAtSec <= 0L || updatedAtSec == lastAppliedIncomingGlossaryTs) {
                        return@collect
                    }
                    val current = SettingsRepository.settings.value
                    val payload = GlossarySyncHelper.fromSettings(current)
                    if (BluetoothVoiceBridge.isConnected) {
                        BluetoothVoiceBridge.sendGlossarySync(payload)
                    } else if (current.desktopBridgeEnabled &&
                        DesktopLanBridgeClient.validateConfig(
                            current.desktopBridgeHost,
                            current.desktopBridgePort,
                            current.desktopBridgeToken
                        ) == null
                    ) {
                        val merged = DesktopLanBridgeClient.syncGlossary(
                            host = current.desktopBridgeHost,
                            port = current.desktopBridgePort,
                            token = current.desktopBridgeToken,
                            payload = payload
                        )
                        if (merged != null && (merged.updatedAt > payload.updatedAt || merged.migrationVersion > payload.migrationVersion)) {
                            lastAppliedIncomingGlossaryTs = merged.updatedAt
                            SettingsRepository.applyGlossarySync(merged)
                        }
                    }
                }
        }
    }

    private fun resolveEffectiveSilenceTimeoutMs(mode: String): Long {
        val configuredMs = SettingsRepository.clampVoiceSilenceTimeoutMs(
            SettingsRepository.settings.value.voiceSilenceTimeoutMs
        )
        return when {
            mode.equals("agent", ignoreCase = true) -> {
                if (configuredMs == SettingsRepository.VOICE_SILENCE_MANUAL_MS) {
                    AGENT_MAX_SILENCE_TIMEOUT_MS
                } else {
                    minOf(configuredMs.toLong(), AGENT_MAX_SILENCE_TIMEOUT_MS)
                }
            }
            configuredMs == SettingsRepository.VOICE_SILENCE_MANUAL_MS -> MANUAL_STT_SILENCE_HINT_MS
            else -> configuredMs.toLong()
        }
    }

    private fun stopSilenceWatchdog() {
        silenceWatchdogRunnable?.let { mainHandler.removeCallbacks(it) }
        silenceWatchdogRunnable = null
    }

    private fun cancelContinuousRestart() {
        continuousRestartRunnable?.let { mainHandler.removeCallbacks(it) }
        continuousRestartRunnable = null
    }

    private fun startSilenceWatchdog() {
        stopSilenceWatchdog()
        if (isManualDictationActive) return
        val runnable = object : Runnable {
            override fun run() {
                if (isManualDictationActive || !isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING) {
                    silenceWatchdogRunnable = null
                    return
                }
                val now = SystemMonotonicClock.elapsedRealtimeMs()
                val currentPartial = voiceController.partialTranscript.value.trim()
                if (currentPartial.isNotBlank()) {
                    if (currentPartial != lastObservedPartialText) {
                        lastObservedPartialText = currentPartial
                        lastPartialChangedMs = now
                        lastContinuousActivityMs = now
                    } else if (lastPartialChangedMs > 0L && (now - lastPartialChangedMs) >= effectiveSilenceTimeoutMs) {
                        Log.d(TAG, "Active silence watchdog auto-committing after ${now - lastPartialChangedMs}ms")
                        stopSilenceWatchdog()
                        triggerWatchdogFinishCommit()
                        return
                    }
                }
                mainHandler.postDelayed(this, WATCHDOG_INTERVAL_MS)
            }
        }
        silenceWatchdogRunnable = runnable
        mainHandler.postDelayed(runnable, WATCHDOG_INTERVAL_MS)
    }

    private fun triggerWatchdogFinishCommit() {
        if (!isTier1SessionActive) return
        voiceController.finishListening()
        armFinishRescueJob()
    }

    private fun armFinishRescueJob() {
        finishRescueJob?.cancel()
        finishRescueJob = scope.launch {
            delay(FINISH_RESCUE_TIMEOUT_MS)
            if (isTier1SessionActive && voiceController.isFinishingForCommit) {
                val rescued = voiceController.commitPendingPartialIfNeeded()
                if (!rescued) {
                    val sid = activeSessionId
                    activeSessionId = ""
                    continuousSessionActive = false
                    isManualDictationActive = false
                    isAutoContinuingClause = false
                    stopSilenceWatchdog()
                    cancelContinuousRestart()
                    isTier1SessionActive = false
                    voiceController.cancel()
                    BluetoothVoiceBridge.sendStatus("canceled", sessionId = sid)
                    updateNotification(
                        lastStatusNotificationText.ifBlank {
                            PocketStrings.notifReady(SettingsRepository.settings.value.language)
                        }
                    )
                }
            }
        }
    }

    private suspend fun stopContinuousSessionCleanly() {
        val appLang = SettingsRepository.settings.value.language
        continuousSessionActive = false
        isManualDictationActive = false
        isAutoContinuingClause = false
        stopSilenceWatchdog()
        cancelContinuousRestart()
        finishRescueJob?.cancel()
        finishRescueJob = null
        val sid = activeSessionId
        activeSessionId = ""
        if (isTier1SessionActive) {
            isTier1SessionActive = false
            withContext(Dispatchers.Main.immediate) {
                voiceController.cancel()
            }
        }
        activeVoiceMode = "dictation"
        BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
        BluetoothVoiceBridge.sendStatus("canceled", sessionId = sid)
        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
    }

    private fun scheduleContinuousTier1Restart() {
        cancelContinuousRestart()
        if (!continuousSessionActive) return
        val runnable = Runnable {
            continuousRestartRunnable = null
            if (!continuousSessionActive) return@Runnable
            if (!hasMicPermission() || isScreenLocked()) {
                scope.launch { stopContinuousSessionCleanly() }
                return@Runnable
            }
            val currentSettings = SettingsRepository.settings.value
            val manualMode = SettingsRepository.clampVoiceSilenceTimeoutMs(
                currentSettings.voiceSilenceTimeoutMs
            ) == SettingsRepository.VOICE_SILENCE_MANUAL_MS
            if (!manualMode && !currentSettings.voiceContinuousDictation) {
                scope.launch { stopContinuousSessionCleanly() }
                return@Runnable
            }
            activeVoiceMode = "dictation"
            isManualDictationActive = manualMode
            effectiveSilenceTimeoutMs = resolveEffectiveSilenceTimeoutMs("dictation")
            val nextSid = dev.aleian.pockethid.voice.VoiceSessionId.next("bt")
            activeSessionId = nextSid
            isTier1SessionActive = true
            isAutoContinuingClause = true
            voiceSessionStartMs = SystemMonotonicClock.elapsedRealtimeMs()
            lastPartialSentText = ""
            lastObservedPartialText = ""
            lastPartialChangedMs = 0L

            voiceController.startListening(activeVoiceLocale, effectiveSilenceTimeoutMs)
            if (voiceController.state.value == VoiceState.LISTENING) {
                if (!isManualDictationActive) {
                    startSilenceWatchdog()
                }
                scope.launch {
                    BluetoothVoiceBridge.sendStatus("listening", partialText = "", sessionId = nextSid)
                }
            } else {
                isTier1SessionActive = false
                scope.launch { stopContinuousSessionCleanly() }
            }
        }
        continuousRestartRunnable = runnable
        mainHandler.postDelayed(runnable, CONTINUOUS_RESTART_DELAY_MS)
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
        continuousSessionActive = false
        isManualDictationActive = false
        isAutoContinuingClause = false
        stopSilenceWatchdog()
        cancelContinuousRestart()
        finishRescueJob?.cancel()
        finishRescueJob = null

        if (isTier2StreamActive) {
            isTier2StreamActive = false
            tier2SessionId = ""
            lockScreenStreamer.stop(commit = false)
        }
        if (isTier1SessionActive) {
            isTier1SessionActive = false
            activeSessionId = ""
            withContext(Dispatchers.Main.immediate) { voiceController.cancel() }
        }

        activeVoiceMode = resolvedMode
        BluetoothVoiceBridge.setRemoteVoiceMode(resolvedMode)
        val sessionId = dev.aleian.pockethid.voice.VoiceSessionId.next("bt")
        activeSessionId = sessionId

        val normalizedLang = when (requestedLang.lowercase(Locale.ROOT)) {
            "vi", "vi-vn" -> "vi"
            "en", "en-us" -> "en"
            else -> if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi" else "en"
        }
        val locale = if (normalizedLang == "vi") "vi-VN" else "en-US"
        activeVoiceLocale = locale

        // Pre-flight check: if phone is on a call or muted, notify PC immediately for fallback
        // without starting SpeechRecognizer or playing a misleading start chime.
        val busyReason = detectMicBusyReason()
        if (busyReason != null) {
            Log.w(TAG, "Phone mic busy ($busyReason); notifying PC without starting capture")
            reportMicBusy(busyReason, appLang)
            return
        }

        AudioFeedbackManager.play(AudioEvent.VOICE_LISTENING_STARTED)
        if (currentSettings.hapticsEnabled) {
            HapticFeedbackManager.play(HapticEvent.ACTION_ACCEPTED)
        }

        // Tier-2 Lock-Screen AudioRecord -> IMA-ADPCM -> PC STT when screen is locked/off
        if (isScreenLocked() && BluetoothVoiceBridge.isConnected) {
            startTier2LockScreenStream(normalizedLang, appLang, resolvedMode, sessionId)
            return
        }

        // Tier-1 Unlocked Android SpeechRecognizer
        val configuredSilenceMs = SettingsRepository.clampVoiceSilenceTimeoutMs(
            currentSettings.voiceSilenceTimeoutMs
        )
        isManualDictationActive = (resolvedMode == "dictation" &&
            configuredSilenceMs == SettingsRepository.VOICE_SILENCE_MANUAL_MS)
        effectiveSilenceTimeoutMs = resolveEffectiveSilenceTimeoutMs(resolvedMode)
        continuousSessionActive = (resolvedMode == "dictation" &&
            (isManualDictationActive || currentSettings.voiceContinuousDictation))
        isAutoContinuingClause = false
        val nowMs = SystemMonotonicClock.elapsedRealtimeMs()
        voiceSessionStartMs = nowMs
        lastContinuousActivityMs = nowMs
        lastPartialSentText = ""
        lastObservedPartialText = ""
        lastPartialChangedMs = 0L
        isTier1SessionActive = true

        val started = withContext(Dispatchers.Main.immediate) {
            voiceController.startListening(locale, effectiveSilenceTimeoutMs)
            voiceController.state.value == VoiceState.LISTENING
        }
        if (started) {
            if (!isManualDictationActive) {
                startSilenceWatchdog()
            }
            BluetoothVoiceBridge.sendStatus("listening", sessionId = sessionId)
            val notifMsg = if (resolvedMode == "agent") {
                PocketStrings.notifAgentListening(appLang, lockScreenStream = false)
            } else {
                PocketStrings.notifVoiceListening(appLang, lockScreenStream = false)
            }
            updateNotification(notifMsg)
        } else {
            isTier1SessionActive = false
            continuousSessionActive = false
            isManualDictationActive = false
            stopSilenceWatchdog()
            // Fallback seamlessly to Tier-2 if BT RFCOMM bridge is connected
            if (BluetoothVoiceBridge.isConnected) {
                startTier2LockScreenStream(normalizedLang, appLang, resolvedMode, sessionId)
            } else {
                val errMsg = "Speech recognizer unavailable"
                BluetoothVoiceBridge.sendStatus("error", error = errMsg, sessionId = sessionId)
                activeSessionId = ""
                _voiceFeedback.tryEmit(errMsg)
            }
        }
    }

    private suspend fun startTier2LockScreenStream(
        language: String,
        appLang: AppLanguage,
        mode: String = "dictation",
        sessionId: String = ""
    ) {
        val sid = sessionId.trim().ifBlank { dev.aleian.pockethid.voice.VoiceSessionId.next("aud") }
        tier2SessionId = sid
        activeSessionId = sid
        var reportedMicBusy = false
        val started = lockScreenStreamer.start(
            language = language,
            mode = mode,
            sessionId = sid,
            onAutoStopped = { autoDurSec ->
                isTier2StreamActive = false
                if (tier2SessionId == sid) tier2SessionId = ""
                UsageStatsStore.recordVoiceStreamDuration(autoDurSec, committed = true)
                BluetoothVoiceBridge.sendStatus("processing", sessionId = sid)
                updateNotification(PocketStrings.notifVoiceProcessing(appLang))
            },
            onMicBusy = { reason ->
                reportedMicBusy = true
                isTier2StreamActive = false
                if (tier2SessionId == sid) tier2SessionId = ""
                reportMicBusy(reason, appLang)
            }
        )
        if (started) {
            isTier2StreamActive = true
            voiceSessionStartMs = SystemMonotonicClock.elapsedRealtimeMs()
            // Keep partialText empty during Tier-2 lock-screen raw audio stream so PC
            // In-Place Live-Type never injects a status banner into the user's cursor
            // (PC already shows "⏹ ĐT đang nghe (khóa)..." upon receiving audio_start).
            BluetoothVoiceBridge.sendStatus("listening", partialText = "", sessionId = sid)
            val notifMsg = if (mode == "agent") {
                PocketStrings.notifAgentListening(appLang, lockScreenStream = true)
            } else {
                PocketStrings.notifVoiceListening(appLang, lockScreenStream = true)
            }
            updateNotification(notifMsg)
        } else if (!reportedMicBusy) {
            isTier2StreamActive = false
            if (tier2SessionId == sid) tier2SessionId = ""
            if (activeSessionId == sid) activeSessionId = ""
            val errMsg = if (appLang == AppLanguage.VIETNAMESE) {
                "Không thể mở micro khi khóa màn hình"
            } else {
                "Unable to capture lock-screen audio"
            }
            BluetoothVoiceBridge.sendStatus("error", error = errMsg, sessionId = sid)
            _voiceFeedback.tryEmit(errMsg)
        }
    }

    private suspend fun handleFinishVoice() {
        val appLang = SettingsRepository.settings.value.language
        // Explicit user Stop/Finish ends continuous & manual dictation cleanly
        continuousSessionActive = false
        isManualDictationActive = false
        isAutoContinuingClause = false
        stopSilenceWatchdog()
        cancelContinuousRestart()

        if (isTier2StreamActive) {
            val sid = tier2SessionId
            isTier2StreamActive = false
            tier2SessionId = ""
            if (activeSessionId == sid) activeSessionId = ""
            val durSec = lockScreenStreamer.stop(commit = true)
            UsageStatsStore.recordVoiceStreamDuration(durSec, committed = true)
            BluetoothVoiceBridge.sendStatus("processing", sessionId = sid)
            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
            delay(800L)
            if (!isTier1SessionActive && !isTier2StreamActive && !continuousSessionActive) {
                updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
            }
            return
        }

        if (isTier1SessionActive) {
            val sid = activeSessionId
            BluetoothVoiceBridge.sendStatus("processing", sessionId = sid)
            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
            withContext(Dispatchers.Main.immediate) {
                voiceController.finishListening()
            }
            armFinishRescueJob()
            return
        }

        val sid = activeSessionId
        activeSessionId = ""
        BluetoothVoiceBridge.sendStatus("idle", sessionId = sid)
        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
    }

    private suspend fun handleCancelVoice() {
        val appLang = SettingsRepository.settings.value.language
        continuousSessionActive = false
        isManualDictationActive = false
        isAutoContinuingClause = false
        stopSilenceWatchdog()
        cancelContinuousRestart()
        finishRescueJob?.cancel()
        finishRescueJob = null

        val cancelSid = if (isTier2StreamActive) tier2SessionId else activeSessionId
        if (isTier2StreamActive) {
            isTier2StreamActive = false
            tier2SessionId = ""
            lockScreenStreamer.stop(commit = false)
        }
        if (isTier1SessionActive) {
            isTier1SessionActive = false
            withContext(Dispatchers.Main.immediate) {
                voiceController.cancel()
            }
        }
        activeSessionId = ""
        activeVoiceMode = "dictation"
        BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
        BluetoothVoiceBridge.sendStatus("canceled", sessionId = cancelSid)
        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
    }

    private suspend fun commitDictationTranscript(
        transcript: String,
        durSec: Long,
        currentSettings: dev.aleian.pockethid.model.AppSettings,
        appLang: AppLanguage,
        notifyIdle: Boolean,
        sessionId: String = ""
    ) {
        if (transcript.isBlank()) {
            if (notifyIdle) {
                BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
            }
            return
        }
        UsageStatsStore.recordVoiceUtterance(
            text = transcript,
            durationSeconds = durSec,
            isCommand = false
        )
        val sentViaBtRfcomm = BluetoothVoiceBridge.sendUnicodeText(
            text = transcript,
            autoCommands = true,
            sessionId = sessionId
        )
        if (sentViaBtRfcomm) {
            if (notifyIdle) {
                BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
            }
            _voiceFeedback.tryEmit(PocketStrings.oneHandVoiceLanSent(appLang))
        } else if (transport.isConnected) {
            val aliased = GlossarySyncHelper.applyAliases(
                text = transcript,
                aliases = GlossarySyncHelper.parseAliases(currentSettings.glossaryAliases),
                enabled = currentSettings.glossaryEnabled
            )
            val formatted = TextInjector.formatDictationText(
                rawText = aliased,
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
            if (notifyIdle) {
                BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
            }
        } else if (notifyIdle) {
            BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
        }
    }

    private fun observeTier1VoiceLifecycle() {
        // Immediate monotonic clock tracker for Active Silence Watchdog (zero delay)
        scope.launch {
            voiceController.partialTranscript.collect { partial ->
                if (!isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING) {
                    return@collect
                }
                val trimmed = partial.trim()
                if (trimmed.isNotBlank() && trimmed != lastObservedPartialText) {
                    val now = SystemMonotonicClock.elapsedRealtimeMs()
                    lastObservedPartialText = trimmed
                    lastPartialChangedMs = now
                    lastContinuousActivityMs = now
                }
            }
        }

        // Stream throttled live partial transcripts (~150ms)
        scope.launch {
            voiceController.partialTranscript.collect { partial ->
                if (!isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING || partial.isBlank()) {
                    return@collect
                }
                val trimmed = partial.trim()
                if (trimmed.isEmpty() || trimmed == lastPartialSentText) return@collect
                val now = SystemMonotonicClock.elapsedRealtimeMs()
                val elapsed = now - lastPartialSentMs
                if (elapsed < PARTIAL_STREAM_THROTTLE_MS) {
                    delay(PARTIAL_STREAM_THROTTLE_MS - elapsed)
                }
                val latestSid = activeSessionId
                if (!isTier1SessionActive || voiceController.state.value != VoiceState.LISTENING || latestSid.isBlank()) return@collect
                val latest = voiceController.partialTranscript.value.trim()
                if (latest.isBlank() || latest == lastPartialSentText) return@collect
                lastPartialSentMs = SystemMonotonicClock.elapsedRealtimeMs()
                lastPartialSentText = latest
                BluetoothVoiceBridge.sendStatus("listening", partialText = latest, sessionId = latestSid)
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
                            stopSilenceWatchdog()
                            BluetoothVoiceBridge.sendStatus("processing", sessionId = activeSessionId)
                            updateNotification(PocketStrings.notifVoiceProcessing(appLang))
                        }
                    }
                    VoiceState.RESULT -> {
                        stopSilenceWatchdog()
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
                        val sessionId = activeSessionId
                        activeSessionId = ""
                        val completedMode = activeVoiceMode
                        val wasManual = isManualDictationActive
                        val shouldContinue = continuousSessionActive &&
                            completedMode == "dictation" &&
                            !isScreenLocked() &&
                            (wasManual || (currentSettings.voiceContinuousDictation && transcript.isNotBlank()))

                        isTier1SessionActive = false
                        voiceController.cancel()

                        if (shouldContinue) {
                            lastContinuousActivityMs = SystemMonotonicClock.elapsedRealtimeMs()
                            isAutoContinuingClause = true
                            updateNotification(PocketStrings.notifVoiceListening(appLang, lockScreenStream = false))
                        } else {
                            continuousSessionActive = false
                            isManualDictationActive = false
                            isAutoContinuingClause = false
                            activeVoiceMode = "dictation"
                            BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
                            updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                        }

                        if (transcript.isNotBlank()) {
                            if (completedMode == "agent") {
                                UsageStatsStore.recordVoiceUtterance(
                                    text = transcript,
                                    durationSeconds = durSec,
                                    isCommand = true
                                )
                                val sentAgent = BluetoothVoiceBridge.sendAgentCommand(transcript, sessionId = sessionId)
                                if (sentAgent) {
                                    BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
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
                                        BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
                                    }
                                } else if (wasSessionActive) {
                                    BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
                                }
                            } else {
                                commitDictationTranscript(
                                    transcript = transcript,
                                    durSec = durSec,
                                    currentSettings = currentSettings,
                                    appLang = appLang,
                                    notifyIdle = wasSessionActive && !shouldContinue,
                                    sessionId = sessionId
                                )

                                if (shouldContinue && continuousSessionActive) {
                                    lastContinuousActivityMs = SystemMonotonicClock.elapsedRealtimeMs()
                                    scheduleContinuousTier1Restart()
                                }
                            }
                        } else if (shouldContinue && continuousSessionActive) {
                            lastContinuousActivityMs = SystemMonotonicClock.elapsedRealtimeMs()
                            scheduleContinuousTier1Restart()
                        } else if (wasSessionActive) {
                            BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
                        }
                    }
                    VoiceState.ERROR -> {
                        stopSilenceWatchdog()
                        cancelContinuousRestart()
                        finishRescueJob?.cancel()
                        finishRescueJob = null
                        val lastErrCode = voiceController.lastErrorCode
                        val pendingText = voiceController.partialTranscript.value.trim()
                            .ifBlank { voiceController.transcript.value.trim() }
                        val durSec = if (voiceSessionStartMs > 0L) {
                            ((SystemMonotonicClock.elapsedRealtimeMs() - voiceSessionStartMs) / 1000L).coerceAtLeast(1L)
                        } else {
                            1L
                        }
                        val wasSessionActive = isTier1SessionActive
                        val sessionId = activeSessionId
                        activeSessionId = ""
                        val wasContinuous = continuousSessionActive
                        val wasManual = isManualDictationActive
                        val isBenignNoSpeech = lastErrCode == SpeechRecognizer.ERROR_NO_MATCH ||
                            lastErrCode == SpeechRecognizer.ERROR_SPEECH_TIMEOUT

                        if (wasManual && activeVoiceMode == "dictation" && isBenignNoSpeech && !isScreenLocked()) {
                            isTier1SessionActive = false
                            voiceController.cancel()
                            if (pendingText.isNotBlank()) {
                                commitDictationTranscript(
                                    transcript = pendingText,
                                    durSec = durSec,
                                    currentSettings = currentSettings,
                                    appLang = appLang,
                                    notifyIdle = false,
                                    sessionId = sessionId
                                )
                            }
                            lastContinuousActivityMs = SystemMonotonicClock.elapsedRealtimeMs()
                            isAutoContinuingClause = true
                            scheduleContinuousTier1Restart()
                            return@collect
                        }

                        continuousSessionActive = false
                        isManualDictationActive = false
                        isAutoContinuingClause = false
                        isTier1SessionActive = false
                        voiceController.cancel()

                        // Continuous dictation no-speech / timeout terminates cleanly to IDLE
                        if (wasContinuous && isBenignNoSpeech) {
                            activeVoiceMode = "dictation"
                            BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
                            updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                            BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
                            return@collect
                        }

                        // If screen got locked while starting Tier-1, escalate seamlessly to Tier-2!
                        if (wasSessionActive && isScreenLocked() && BluetoothVoiceBridge.isConnected) {
                            val langCode = if (currentSettings.voiceLanguage == AppLanguage.VIETNAMESE) "vi" else "en"
                            startTier2LockScreenStream(langCode, appLang, activeVoiceMode, sessionId)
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
                            BluetoothVoiceBridge.sendStatus("error", error = errMsg, sessionId = sessionId)
                            _voiceFeedback.tryEmit(errMsg)
                        }
                    }
                    VoiceState.UNAVAILABLE -> {
                        stopSilenceWatchdog()
                        cancelContinuousRestart()
                        finishRescueJob?.cancel()
                        finishRescueJob = null
                        val wasSessionActive = isTier1SessionActive
                        val sessionId = activeSessionId
                        activeSessionId = ""
                        continuousSessionActive = false
                        isManualDictationActive = false
                        isAutoContinuingClause = false
                        isTier1SessionActive = false
                        updateNotification(lastStatusNotificationText.ifBlank { PocketStrings.notifReady(appLang) })
                        if (wasSessionActive) {
                            BluetoothVoiceBridge.sendStatus("error", error = "Voice unavailable", sessionId = sessionId)
                            _voiceFeedback.tryEmit(if (isVi) "Giọng nói không khả dụng" else "Voice unavailable")
                        }
                    }
                    VoiceState.IDLE -> {
                        if (isTier1SessionActive) {
                            stopSilenceWatchdog()
                            cancelContinuousRestart()
                            finishRescueJob?.cancel()
                            finishRescueJob = null
                            val sessionId = activeSessionId
                            activeSessionId = ""
                            val lastErrCode = voiceController.lastErrorCode
                            val pendingText = voiceController.partialTranscript.value.trim()
                                .ifBlank { voiceController.transcript.value.trim() }
                            val isBenignNoSpeech = lastErrCode == SpeechRecognizer.ERROR_NO_MATCH ||
                                lastErrCode == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
                            if (isManualDictationActive && activeVoiceMode == "dictation" && isBenignNoSpeech && !isScreenLocked()) {
                                val durSec = if (voiceSessionStartMs > 0L) {
                                    ((SystemMonotonicClock.elapsedRealtimeMs() - voiceSessionStartMs) / 1000L).coerceAtLeast(1L)
                                } else {
                                    1L
                                }
                                isTier1SessionActive = false
                                voiceController.cancel()
                                if (pendingText.isNotBlank()) {
                                    commitDictationTranscript(
                                        transcript = pendingText,
                                        durSec = durSec,
                                        currentSettings = currentSettings,
                                        appLang = appLang,
                                        notifyIdle = false,
                                        sessionId = sessionId
                                    )
                                }
                                lastContinuousActivityMs = SystemMonotonicClock.elapsedRealtimeMs()
                                isAutoContinuingClause = true
                                scheduleContinuousTier1Restart()
                                return@collect
                            }
                            continuousSessionActive = false
                            isManualDictationActive = false
                            isAutoContinuingClause = false
                            isTier1SessionActive = false
                            activeVoiceMode = "dictation"
                            BluetoothVoiceBridge.setRemoteVoiceMode("dictation")
                            BluetoothVoiceBridge.sendStatus("idle", sessionId = sessionId)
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

        val isVoiceActive = isTier1SessionActive || isTier2StreamActive || continuousSessionActive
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
        continuousSessionActive = false
        isManualDictationActive = false
        isAutoContinuingClause = false
        stopSilenceWatchdog()
        cancelContinuousRestart()
        finishRescueJob?.cancel()
        runCatching { voiceController.cleanup() }
        BluetoothVoiceBridge.disconnect()
        scope.cancel()
        releaseWakeLock()
        transport.unregister()
    }
}
