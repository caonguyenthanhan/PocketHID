package dev.aleian.pockethid.bridge

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothSocket
import android.os.Build
import android.util.Log
import dev.aleian.pockethid.model.GlossarySyncHelper
import dev.aleian.pockethid.model.GlossarySyncPayload
import dev.aleian.pockethid.stats.PhoneTelemetrySnapshot
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.io.OutputStream
import java.util.Locale
import java.util.UUID

sealed class BtVoiceCommand {
    data class StartVoice(val language: String, val mode: String = "dictation") : BtVoiceCommand()
    data object FinishVoice : BtVoiceCommand()
    data object CancelVoice : BtVoiceCommand()
    data object StopVoice : BtVoiceCommand()
}

data class PcTelemetrySnapshot(
    val batteryPct: Int = -1,
    val charging: Boolean = false,
    val appRamMb: Float = 0f,
    val sysRamUsedPct: Float = 0f,
    val tinyAiMode: String = "off"
)

enum class BtBridgeState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED
}

/**
 * Zero-setup Bluetooth Classic RFCOMM voice bridge to PocketHID Desktop Companion.
 *
 * Uses the already-paired Bluetooth HID host device (requiring zero LAN IP, firewall,
 * or pairing token configuration) and exchanges line-delimited UTF-8 JSON frames
 * over a dedicated RFCOMM SDP service channel.
 */
object BluetoothVoiceBridge {

    private const val TAG = "BluetoothVoiceBridge"
    const val VOICE_SERVICE_UUID_STR: String = "a55a1001-e234-4b56-8a78-9abcdef01234"
    private const val INITIAL_CONNECT_DELAY_MS: Long = 350L
    private const val RECONNECT_BACKOFF_MS: Long = 5_000L

    private val voiceServiceUuid: UUID by lazy { UUID.fromString(VOICE_SERVICE_UUID_STR) }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val stateLock = Any()
    private val writeMutex = Mutex()

    private var targetAddress: String? = null
    private var connectionJob: Job? = null

    @Volatile
    private var activeSocket: BluetoothSocket? = null

    @Volatile
    private var activeOutput: OutputStream? = null

    private val _bridgeState = MutableStateFlow(BtBridgeState.DISCONNECTED)
    val bridgeState: StateFlow<BtBridgeState> = _bridgeState.asStateFlow()

    val isConnected: Boolean
        get() = _bridgeState.value == BtBridgeState.CONNECTED

    private val _incomingCommands = MutableSharedFlow<BtVoiceCommand>(extraBufferCapacity = 8)
    val incomingCommands: SharedFlow<BtVoiceCommand> = _incomingCommands.asSharedFlow()

    private val _incomingGlossarySync = MutableSharedFlow<GlossarySyncPayload>(extraBufferCapacity = 4)
    val incomingGlossarySync: SharedFlow<GlossarySyncPayload> = _incomingGlossarySync.asSharedFlow()

    data class BtAckResult(
        val ok: Boolean,
        val action: String,
        val reason: String
    )

    private val _rejectedAcks = MutableSharedFlow<BtAckResult>(extraBufferCapacity = 8)
    val rejectedAcks: SharedFlow<BtAckResult> = _rejectedAcks.asSharedFlow()

    private val _remoteVoiceState = MutableStateFlow("idle")
    val remoteVoiceState: StateFlow<String> = _remoteVoiceState.asStateFlow()

    private val _remoteVoiceMode = MutableStateFlow("dictation")
    val remoteVoiceMode: StateFlow<String> = _remoteVoiceMode.asStateFlow()

    private val _remotePartialText = MutableStateFlow("")
    val remotePartialText: StateFlow<String> = _remotePartialText.asStateFlow()

    private val _pcTelemetry = MutableStateFlow<PcTelemetrySnapshot?>(null)
    val pcTelemetry: StateFlow<PcTelemetrySnapshot?> = _pcTelemetry.asStateFlow()

    /**
     * Builds a line-delimited (`\n`-terminated) hello handshake JSON frame.
     */
    fun buildHelloFrame(deviceName: String): String {
        val sb = StringBuilder(deviceName.length + 36)
        sb.append("{\"cmd\":\"hello\",\"device_name\":")
        appendJsonString(sb, deviceName)
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds a line-delimited (`\n`-terminated) phone voice status JSON frame.
     */
    fun buildStatusFrame(
        state: String,
        partialText: String = "",
        error: String = "",
        sessionId: String = ""
    ): String {
        val sb = StringBuilder(state.length + partialText.length + error.length + sessionId.length + 88)
        sb.append("{\"cmd\":\"phone_status\",\"state\":")
        appendJsonString(sb, state)
        sb.append(",\"partial_text\":")
        appendJsonString(sb, partialText)
        sb.append(",\"error\":")
        appendJsonString(sb, error)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds a line-delimited (`\n`-terminated) Unicode text injection JSON frame.
     */
    fun buildInjectTextFrame(
        text: String,
        autoCommands: Boolean = true,
        sessionId: String = ""
    ): String {
        val sb = StringBuilder(text.length + sessionId.length + 80)
        sb.append("{\"cmd\":\"inject_text\",\"text\":")
        appendJsonString(sb, text)
        sb.append(",\"auto_commands\":")
        sb.append(autoCommands)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds an `inject_agent` frame routing spoken control commands to PC's 2-tier Agent Engine.
     */
    fun buildInjectAgentFrame(text: String, sessionId: String = ""): String {
        val sb = StringBuilder(text.length + sessionId.length + 60)
        sb.append("{\"cmd\":\"inject_agent\",\"text\":")
        appendJsonString(sb, text)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds a line-delimited (`\n`-terminated) keepalive ping JSON frame.
     */
    fun buildPingFrame(): String = "{\"cmd\":\"ping\"}\n"

    /**
     * Builds a line-delimited (`\n`-terminated) `sync_glossary` frame matching Desktop schema 1:1.
     */
    fun buildGlossarySyncFrame(payload: GlossarySyncPayload): String =
        GlossarySyncHelper.buildSyncFrame(payload)

    /**
     * Parses a `sync_glossary` JSON frame from Desktop Companion, or returns `null`.
     */
    fun parseGlossarySyncFrame(line: String): GlossarySyncPayload? =
        GlossarySyncHelper.parseSyncFrame(line, requireCmd = true)

    /**
     * Builds an `audio_start` frame initiating a lock-screen IMA-ADPCM 4:1 audio stream to PC STT.
     */
    fun buildAudioStartFrame(
        sampleRate: Int = 16000,
        language: String = "vi",
        mode: String = "dictation",
        sessionId: String = ""
    ): String {
        val sb = StringBuilder(136 + sessionId.length)
        sb.append("{\"cmd\":\"audio_start\",\"codec\":\"ima_adpcm\",\"sample_rate\":")
        sb.append(sampleRate)
        sb.append(",\"language\":")
        appendJsonString(sb, language)
        if (mode.equals("agent", ignoreCase = true)) {
            sb.append(",\"mode\":\"agent\"")
        }
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds an `audio_chunk` frame carrying one base64-encoded IMA-ADPCM block.
     */
    fun buildAudioChunkFrame(
        seq: Int,
        dataBase64: String,
        predictor: Int,
        stepIndex: Int,
        samples: Int
    ): String {
        val sb = StringBuilder(dataBase64.length + 112)
        sb.append("{\"cmd\":\"audio_chunk\",\"seq\":")
        sb.append(seq)
        sb.append(",\"data\":")
        appendJsonString(sb, dataBase64)
        sb.append(",\"predictor\":")
        sb.append(predictor)
        sb.append(",\"step_index\":")
        sb.append(stepIndex)
        sb.append(",\"samples\":")
        sb.append(samples)
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds an `audio_end` frame completing or cancelling the active lock-screen audio stream.
     */
    fun buildAudioEndFrame(commit: Boolean, sessionId: String = ""): String {
        if (sessionId.isBlank()) {
            return "{\"cmd\":\"audio_end\",\"commit\":$commit}\n"
        }
        val sb = StringBuilder(48 + sessionId.length)
        sb.append("{\"cmd\":\"audio_end\",\"commit\":")
        sb.append(commit)
        sb.append(",\"session_id\":")
        appendJsonString(sb, sessionId.trim())
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Builds a `phone_telemetry` frame carrying real Android RAM, battery, and lock-screen stats.
     */
    fun buildPhoneTelemetryFrame(snapshot: PhoneTelemetrySnapshot): String {
        val sb = StringBuilder(220)
        sb.append("{\"cmd\":\"phone_telemetry\",\"battery_pct\":")
        sb.append(snapshot.batteryPct)
        sb.append(",\"charging\":")
        sb.append(snapshot.charging)
        sb.append(",\"battery_temp_c\":")
        sb.append(String.format(Locale.ROOT, "%.1f", snapshot.batteryTempC))
        sb.append(",\"battery_drain_per_hr\":")
        if (snapshot.batteryDrainPerHr != null) {
            sb.append(String.format(Locale.ROOT, "%.2f", snapshot.batteryDrainPerHr))
        } else {
            sb.append("null")
        }
        sb.append(",\"app_ram_mb\":")
        sb.append(String.format(Locale.ROOT, "%.1f", snapshot.appRamMb))
        sb.append(",\"sys_ram_used_gb\":")
        sb.append(String.format(Locale.ROOT, "%.2f", snapshot.sysRamUsedGb))
        sb.append(",\"sys_ram_total_gb\":")
        sb.append(String.format(Locale.ROOT, "%.2f", snapshot.sysRamTotalGb))
        sb.append(",\"sys_ram_used_pct\":")
        sb.append(String.format(Locale.ROOT, "%.1f", snapshot.sysRamUsedPct))
        sb.append(",\"screen_locked\":")
        sb.append(snapshot.screenLocked)
        sb.append("}\n")
        return sb.toString()
    }

    /**
     * Parses a `pc_telemetry` JSON frame from PocketHID Desktop Companion, or returns `null`.
     */
    fun parsePcTelemetryFrame(line: String): PcTelemetrySnapshot? {
        val trimmed = line.trim()
        if (trimmed.isEmpty()) return null
        val fields = parseFlatJsonObject(trimmed) ?: return null
        val cmd = (fields["cmd"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: return null
        if (cmd != "pc_telemetry") return null

        val batteryPct = (fields["battery_pct"] as? Number)?.toInt() ?: -1
        val charging = (fields["charging"] as? Boolean) ?: false
        val appRamMb = (fields["app_ram_mb"] as? Number)?.toFloat() ?: 0f
        val sysRamUsedPct = (fields["sys_ram_used_pct"] as? Number)?.toFloat() ?: 0f
        val tinyAiMode = (fields["tiny_ai_mode"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: "off"
        return PcTelemetrySnapshot(
            batteryPct = batteryPct,
            charging = charging,
            appRamMb = appRamMb,
            sysRamUsedPct = sysRamUsedPct,
            tinyAiMode = tinyAiMode
        )
    }

    fun parseAckFrame(line: String): BtAckResult? {
        val trimmed = line.trim()
        if (trimmed.isEmpty()) return null
        val fields = parseFlatJsonObject(trimmed) ?: return null
        val cmd = (fields["cmd"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: return null
        if (cmd != "ack") return null
        val ok = fields["ok"] as? Boolean ?: true
        val action = (fields["action"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: ""
        val reason = (fields["message"] as? String)?.takeIf { it.isNotBlank() }
            ?: (fields["reason"] as? String)?.takeIf { it.isNotBlank() }
            ?: (fields["error"] as? String)?.takeIf { it.isNotBlank() }
            ?: action
        return BtAckResult(ok = ok, action = action, reason = reason)
    }

    /**
     * Parses a single JSON line from the PC Desktop Companion into a [BtVoiceCommand],
     * or returns `null` for non-action frames (`welcome`, `pong`, `ack`, `pc_telemetry`) and malformed input.
     */
    fun parseIncomingFrame(line: String): BtVoiceCommand? {
        val trimmed = line.trim()
        if (trimmed.isEmpty()) return null

        val fields = parseFlatJsonObject(trimmed) ?: return null
        val cmd = (fields["cmd"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: return null

        return when (cmd) {
            "start_voice" -> {
                val language = (fields["language"] as? String)
                    ?.trim()
                    ?.lowercase(Locale.ROOT)
                    ?.ifBlank { "auto" }
                    ?: "auto"
                val rawMode = (fields["mode"] as? String)?.trim()?.lowercase(Locale.ROOT)
                val mode = if (rawMode == "agent") "agent" else "dictation"
                BtVoiceCommand.StartVoice(language, mode)
            }
            "finish_voice" -> BtVoiceCommand.FinishVoice
            "cancel_voice" -> BtVoiceCommand.CancelVoice
            "stop_voice" -> BtVoiceCommand.StopVoice
            else -> null
        }
    }

    /**
     * Synchronizes the background Bluetooth RFCOMM bridge with the active HID host [device].
     * Passing `null` cleanly closes any open RFCOMM connection.
     */
    @SuppressLint("MissingPermission")
    fun syncWithHostDevice(device: BluetoothDevice?) {
        if (device == null) {
            disconnect()
            return
        }

        val address = runCatching { device.address }.getOrNull()
        val oldSocket: BluetoothSocket?
        val oldJob: Job?

        synchronized(stateLock) {
            if (address != null && address == targetAddress && connectionJob?.isActive == true) {
                return
            }
            oldJob = connectionJob
            oldSocket = activeSocket
            connectionJob = null
            activeSocket = null
            activeOutput = null
            targetAddress = address
            _bridgeState.value = BtBridgeState.DISCONNECTED
            _remoteVoiceState.value = "idle"
            _remotePartialText.value = ""
            connectionJob = scope.launch {
                runConnectionLoop(device, address)
            }
        }

        oldJob?.cancel()
        if (oldSocket != null) {
            runCatching { oldSocket.close() }
        }
    }

    /**
     * Sends a `phone_status` frame over the active Bluetooth RFCOMM socket.
     */
    suspend fun sendStatus(
        state: String,
        partialText: String = "",
        error: String = "",
        sessionId: String = ""
    ): Boolean {
        _remoteVoiceState.value = state
        _remotePartialText.value = if (state == "listening") partialText else ""
        return sendFrame(
            buildStatusFrame(
                state = state,
                partialText = partialText,
                error = error,
                sessionId = sessionId
            )
        )
    }

    /**
     * Sends an `inject_text` frame over the active Bluetooth RFCOMM socket for direct Unicode injection on PC.
     */
    suspend fun sendUnicodeText(
        text: String,
        autoCommands: Boolean = true,
        sessionId: String = ""
    ): Boolean {
        if (text.isEmpty()) return false
        return sendFrame(
            buildInjectTextFrame(
                text = text,
                autoCommands = autoCommands,
                sessionId = sessionId
            )
        )
    }

    fun setRemoteVoiceMode(mode: String) {
        _remoteVoiceMode.value = if (mode.equals("agent", ignoreCase = true)) "agent" else "dictation"
    }

    /**
     * Sends an `inject_agent` frame over the active Bluetooth RFCOMM socket for PC AI Control / Agent.
     */
    suspend fun sendAgentCommand(text: String, sessionId: String = ""): Boolean {
        if (text.isBlank()) return false
        return sendFrame(buildInjectAgentFrame(text = text, sessionId = sessionId))
    }

    /**
     * Sends a `ping` frame over the active Bluetooth RFCOMM socket.
     */
    suspend fun sendPing(): Boolean {
        return sendFrame(buildPingFrame())
    }

    suspend fun sendAudioStart(
        sampleRate: Int = 16000,
        language: String = "vi",
        mode: String = "dictation",
        sessionId: String = ""
    ): Boolean {
        return sendFrame(
            buildAudioStartFrame(
                sampleRate = sampleRate,
                language = language,
                mode = mode,
                sessionId = sessionId
            )
        )
    }

    suspend fun sendAudioChunk(
        seq: Int,
        dataBase64: String,
        predictor: Int,
        stepIndex: Int,
        samples: Int
    ): Boolean {
        return sendFrame(
            buildAudioChunkFrame(
                seq = seq,
                dataBase64 = dataBase64,
                predictor = predictor,
                stepIndex = stepIndex,
                samples = samples
            )
        )
    }

    suspend fun sendAudioEnd(commit: Boolean, sessionId: String = ""): Boolean {
        return sendFrame(buildAudioEndFrame(commit = commit, sessionId = sessionId))
    }

    suspend fun sendPhoneTelemetry(snapshot: PhoneTelemetrySnapshot): Boolean {
        return sendFrame(buildPhoneTelemetryFrame(snapshot))
    }

    /**
     * Sends a `sync_glossary` payload over the active Bluetooth RFCOMM socket.
     */
    suspend fun sendGlossarySync(payload: GlossarySyncPayload): Boolean {
        return sendFrame(buildGlossarySyncFrame(payload))
    }

    /**
     * Cleanly closes any open Bluetooth RFCOMM socket and cancels the reconnect loop.
     */
    fun disconnect() {
        val socketToClose: BluetoothSocket?
        val jobToCancel: Job?

        synchronized(stateLock) {
            targetAddress = null
            jobToCancel = connectionJob
            connectionJob = null
            socketToClose = activeSocket
            activeSocket = null
            activeOutput = null
        }

        jobToCancel?.cancel()
        if (socketToClose != null) {
            runCatching { socketToClose.close() }
        }
        _bridgeState.value = BtBridgeState.DISCONNECTED
        _remoteVoiceState.value = "idle"
        _remoteVoiceMode.value = "dictation"
        _remotePartialText.value = ""
        _pcTelemetry.value = null
    }

    @SuppressLint("MissingPermission")
    private suspend fun runConnectionLoop(device: BluetoothDevice, expectedAddress: String?) {
        delay(INITIAL_CONNECT_DELAY_MS)

        while (currentCoroutineContext().isActive) {
            val stillTarget = synchronized(stateLock) { targetAddress == expectedAddress }
            if (!stillTarget) break

            var socket: BluetoothSocket? = null
            try {
                _bridgeState.value = BtBridgeState.CONNECTING
                val rfcommSocket = device.createRfcommSocketToServiceRecord(voiceServiceUuid)
                val accepted = synchronized(stateLock) {
                    if (targetAddress != expectedAddress) {
                        false
                    } else {
                        activeSocket = rfcommSocket
                        true
                    }
                }
                if (!accepted) {
                    runCatching { rfcommSocket.close() }
                    break
                }
                socket = rfcommSocket

                rfcommSocket.connect()

                if (!currentCoroutineContext().isActive ||
                    synchronized(stateLock) { targetAddress != expectedAddress }
                ) {
                    break
                }

                val outStream = rfcommSocket.outputStream
                val inStream = rfcommSocket.inputStream
                synchronized(stateLock) {
                    if (activeSocket === rfcommSocket) {
                        activeOutput = outStream
                    }
                }

                val modelName = runCatching { Build.MODEL }
                    .getOrNull()
                    ?.trim()
                    ?.ifBlank { "Android" }
                    ?: "Android"
                val helloFrame = buildHelloFrame(modelName)
                writeMutex.withLock {
                    outStream.write(helloFrame.toByteArray(Charsets.UTF_8))
                    outStream.flush()
                }

                _bridgeState.value = BtBridgeState.CONNECTED
                logDebug("Connected RFCOMM voice bridge to ${expectedAddress ?: "host"}")

                val reader = BufferedReader(InputStreamReader(inStream, Charsets.UTF_8))
                while (currentCoroutineContext().isActive) {
                    val line = reader.readLine() ?: break
                    val pcTelem = parsePcTelemetryFrame(line)
                    if (pcTelem != null) {
                        _pcTelemetry.value = pcTelem
                        continue
                    }
                    val glossarySync = parseGlossarySyncFrame(line)
                    if (glossarySync != null) {
                        _incomingGlossarySync.tryEmit(glossarySync)
                        continue
                    }
                    val ack = parseAckFrame(line)
                    if (ack != null) {
                        val rejected = !ack.ok || ack.action in setOf(
                            "stale_ignored",
                            "command_skipped",
                            "agent_skipped",
                            "deferred_recording_active"
                        )
                        if (rejected) {
                            _rejectedAcks.tryEmit(ack)
                        }
                        continue
                    }
                    val cmd = parseIncomingFrame(line)
                    if (cmd != null) {
                        _incomingCommands.tryEmit(cmd)
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: SecurityException) {
                logDebug("Bluetooth RFCOMM connect skipped due to missing permission: ${e.message}")
            } catch (e: IOException) {
                logDebug("Bluetooth RFCOMM voice bridge unavailable (will retry): ${e.message}")
            } catch (e: Exception) {
                logDebug("Bluetooth RFCOMM voice bridge error (will retry): ${e.message}")
            } finally {
                if (socket != null) {
                    synchronized(stateLock) {
                        if (activeSocket === socket) {
                            activeSocket = null
                            activeOutput = null
                        }
                    }
                    runCatching { socket.close() }
                }
                val isStillCurrent = synchronized(stateLock) { targetAddress == expectedAddress }
                if (isStillCurrent) {
                    _bridgeState.value = BtBridgeState.DISCONNECTED
                    _remoteVoiceState.value = "idle"
                    _remotePartialText.value = ""
                    _pcTelemetry.value = null
                }
            }

            if (!currentCoroutineContext().isActive) break
            val shouldRetry = synchronized(stateLock) { targetAddress == expectedAddress }
            if (!shouldRetry) break
            delay(RECONNECT_BACKOFF_MS)
        }
    }

    private suspend fun sendFrame(frame: String): Boolean = withContext(Dispatchers.IO) {
        if (_bridgeState.value != BtBridgeState.CONNECTED) return@withContext false
        if (activeOutput == null) return@withContext false

        writeMutex.withLock {
            val out = activeOutput ?: return@withLock false
            if (_bridgeState.value != BtBridgeState.CONNECTED) return@withLock false
            try {
                out.write(frame.toByteArray(Charsets.UTF_8))
                out.flush()
                true
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                closeActiveSocketQuietly()
                false
            }
        }
    }

    private fun closeActiveSocketQuietly() {
        val socketToClose: BluetoothSocket? = synchronized(stateLock) {
            val current = activeSocket
            activeSocket = null
            activeOutput = null
            current
        }
        if (socketToClose != null) {
            runCatching { socketToClose.close() }
        }
        _bridgeState.value = BtBridgeState.DISCONNECTED
        _remoteVoiceState.value = "idle"
        _remoteVoiceMode.value = "dictation"
        _remotePartialText.value = ""
        _pcTelemetry.value = null
    }

    private fun logDebug(message: String) {
        runCatching { Log.d(TAG, message) }
    }

    private fun appendJsonString(sb: StringBuilder, value: String) {
        sb.append('"')
        for (ch in value) {
            when (ch) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\b' -> sb.append("\\b")
                '\u000C' -> sb.append("\\f")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> {
                    if (ch.code < 0x20) {
                        sb.append(String.format(Locale.ROOT, "\\u%04x", ch.code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
        }
        sb.append('"')
    }

    private fun parseFlatJsonObject(json: String): Map<String, Any?>? {
        val n = json.length
        var i = 0

        fun skipWs() {
            while (i < n && json[i] <= ' ') i++
        }

        fun parseString(): String? {
            if (i >= n || json[i] != '"') return null
            i++
            val sb = StringBuilder()
            while (i < n) {
                val ch = json[i++]
                when {
                    ch == '"' -> return sb.toString()
                    ch == '\\' -> {
                        if (i >= n) return null
                        when (val esc = json[i++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (i + 4 > n) return null
                                val hex = json.substring(i, i + 4)
                                val codePoint = hex.toIntOrNull(16) ?: return null
                                sb.append(codePoint.toChar())
                                i += 4
                            }
                            else -> return null
                        }
                    }
                    ch.code < 0x20 -> return null
                    else -> sb.append(ch)
                }
            }
            return null
        }

        fun skipNested(openChar: Char, closeChar: Char): Boolean {
            if (i >= n || json[i] != openChar) return false
            var depth = 0
            while (i < n) {
                when (json[i]) {
                    '"' -> if (parseString() == null) return false
                    openChar -> {
                        depth++
                        i++
                    }
                    closeChar -> {
                        depth--
                        i++
                        if (depth == 0) return true
                    }
                    else -> i++
                }
            }
            return false
        }

        skipWs()
        if (i >= n || json[i] != '{') return null
        i++
        skipWs()

        val result = LinkedHashMap<String, Any?>()
        if (i < n && json[i] == '}') {
            i++
            skipWs()
            return if (i == n) result else null
        }

        while (i < n) {
            skipWs()
            val key = parseString() ?: return null
            skipWs()
            if (i >= n || json[i] != ':') return null
            i++
            skipWs()
            if (i >= n) return null

            val value: Any? = when (json[i]) {
                '"' -> parseString() ?: return null
                '{' -> {
                    if (!skipNested('{', '}')) return null
                    null
                }
                '[' -> {
                    if (!skipNested('[', ']')) return null
                    null
                }
                't' -> {
                    if (!json.startsWith("true", i)) return null
                    i += 4
                    true
                }
                'f' -> {
                    if (!json.startsWith("false", i)) return null
                    i += 5
                    false
                }
                'n' -> {
                    if (!json.startsWith("null", i)) return null
                    i += 4
                    null
                }
                '-', in '0'..'9' -> {
                    val start = i
                    if (json[i] == '-') i++
                    while (i < n && json[i] in '0'..'9') i++
                    var isFloat = false
                    if (i < n && json[i] == '.') {
                        isFloat = true
                        i++
                        while (i < n && json[i] in '0'..'9') i++
                    }
                    if (i < n && (json[i] == 'e' || json[i] == 'E')) {
                        isFloat = true
                        i++
                        if (i < n && (json[i] == '+' || json[i] == '-')) i++
                        while (i < n && json[i] in '0'..'9') i++
                    }
                    val numStr = json.substring(start, i)
                    if (isFloat) {
                        numStr.toDoubleOrNull() ?: return null
                    } else {
                        numStr.toLongOrNull() ?: return null
                    }
                }
                else -> return null
            }

            result[key] = value
            skipWs()
            if (i >= n) return null
            when (json[i]) {
                ',' -> i++
                '}' -> {
                    i++
                    skipWs()
                    return if (i == n) result else null
                }
                else -> return null
            }
        }
        return null
    }
}
