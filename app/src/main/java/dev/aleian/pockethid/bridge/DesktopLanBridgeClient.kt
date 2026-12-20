package dev.aleian.pockethid.bridge

import dev.aleian.pockethid.model.GlossarySyncHelper
import dev.aleian.pockethid.model.GlossarySyncPayload
import dev.aleian.pockethid.stats.PhoneTelemetrySnapshot
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.net.ConnectException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import java.net.URL
import java.util.Locale

sealed class BridgeResult {
    data class Success(val message: String = "OK") : BridgeResult()
    data class Failure(
        val reason: String,
        val isRejected: Boolean = false,
        val transportSent: Boolean = false,
        val action: String = ""
    ) : BridgeResult() {
        /**
         * Only allow fallback to direct HID when Desktop was genuinely unreachable
         * before sending the request. Never bypass Desktop rejections or retry
         * ambiguous post-send timeouts/failures.
         */
        val canFallbackToHid: Boolean
            get() = !isRejected && !transportSent
    }
}

sealed class PhonePollCommand {
    data class StartVoice(val language: String, val mode: String = "dictation") : PhonePollCommand()
    data object FinishVoice : PhonePollCommand()
    data object CancelVoice : PhonePollCommand()
    data object StopVoice : PhonePollCommand()
    data object Noop : PhonePollCommand()
    data class Error(val reason: String) : PhonePollCommand()
}

data class DiscoveredDesktop(
    val host: String,
    val port: Int,
    val name: String
)

/**
 * Strict local-LAN-only HTTP/JSON client for the optional PocketHID Desktop Voice Companion.
 * Uses only standard [HttpURLConnection] on [Dispatchers.IO] with zero extra dependencies
 * and blocks all non-local / public hosts to preserve PocketHID's offline privacy boundary.
 */
object DesktopLanBridgeClient {

    const val DEFAULT_PORT: Int = 8765
    const val DEFAULT_DISCOVERY_PORT: Int = 8766
    const val MIN_PORT: Int = 1024
    const val MAX_PORT: Int = 65535
    const val TOKEN_HEADER: String = "X-PocketHID-Token"
    const val DISCOVERY_PROBE_MESSAGE: String = "POCKETHID_DISCOVER_V1"
    private const val DISCOVERY_EXPECTED_APP: String = "PocketHID-Desktop"

    private const val CONNECT_TIMEOUT_MS: Int = 2_000
    private const val READ_TIMEOUT_MS: Int = 2_000
    private const val MAX_RESPONSE_BYTES: Int = 4_096
    private const val MAX_GLOSSARY_RESPONSE_BYTES: Int = 65_536

    /**
     * Returns true ONLY if [rawHost] is a strictly valid local/private LAN host:
     * - `localhost`, `::1`, `127.0.0.0/8`
     * - RFC1918 private IPv4: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`
     * - Link-local IPv4: `169.254.0.0/16`
     * - Single-label local mDNS hostname ending in `.local` (alphanumeric + hyphens only)
     */
    fun isAllowedLocalHost(rawHost: String): Boolean {
        return normalizeAllowedHost(rawHost) != null
    }

    /**
     * Validates bridge configuration. Returns an error reason string if invalid, or `null` if valid.
     */
    fun validateConfig(host: String, port: Int, token: String): String? {
        if (!isAllowedLocalHost(host)) {
            return "Host must be a local/private LAN address (RFC1918, localhost, or .local)"
        }
        if (port !in MIN_PORT..MAX_PORT) {
            return "Port must be between $MIN_PORT and $MAX_PORT"
        }
        if (token.isBlank()) {
            return "Pairing token is required"
        }
        if (token.any { it == '\r' || it == '\n' }) {
            return "Pairing token contains invalid characters"
        }
        return null
    }

    /**
     * Builds a properly escaped UTF-8 JSON payload for `POST /inject/text` without external JSON libs.
     */
    fun buildJsonTextPayload(
        text: String,
        autoCommands: Boolean = true,
        sessionId: String = ""
    ): String {
        val sb = StringBuilder(text.length + sessionId.length + 64)
        sb.append("{\"text\":")
        appendJsonString(sb, text)
        sb.append(",\"auto_commands\":")
        sb.append(autoCommands)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append('}')
        return sb.toString()
    }

    /**
     * Builds a properly escaped UTF-8 JSON payload for `POST /phone/register`.
     */
    fun buildRegisterPayload(deviceName: String): String {
        val sb = StringBuilder(deviceName.length + 24)
        sb.append("{\"device_name\":")
        appendJsonString(sb, deviceName)
        sb.append('}')
        return sb.toString()
    }

    /**
     * Builds a properly escaped UTF-8 JSON payload for `POST /phone/status`.
     */
    fun buildPhoneStatusPayload(
        state: String,
        partialText: String = "",
        error: String = "",
        sessionId: String = ""
    ): String {
        val sb = StringBuilder(state.length + partialText.length + error.length + sessionId.length + 72)
        sb.append("{\"state\":")
        appendJsonString(sb, state)
        sb.append(",\"partial_text\":")
        appendJsonString(sb, partialText)
        sb.append(",\"error\":")
        appendJsonString(sb, error)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append('}')
        return sb.toString()
    }

    /**
     * Parses a JSON response from `GET /phone/poll` using pure stdlib (no external JSON dependency).
     */
    fun parsePollCommandResponse(json: String): PhonePollCommand {
        val fields = parseFlatJsonObject(json)
            ?: return PhonePollCommand.Error("Invalid poll response")

        val okFlag = fields["ok"] as? Boolean
        if (okFlag == false) {
            val errMsg = (fields["error"] as? String)?.trim()?.takeIf { it.isNotEmpty() }
                ?: "Desktop rejected poll"
            return PhonePollCommand.Error(errMsg)
        }

        val command = (fields["command"] as? String)?.trim()?.lowercase(Locale.ROOT)
            ?: return PhonePollCommand.Error("Missing command in poll response")

        return when (command) {
            "start_voice" -> {
                val language = (fields["language"] as? String)
                    ?.trim()
                    ?.lowercase(Locale.ROOT)
                    ?.ifBlank { "auto" }
                    ?: "auto"
                val rawMode = (fields["mode"] as? String)?.trim()?.lowercase(Locale.ROOT)
                val mode = if (rawMode == "agent") "agent" else "dictation"
                PhonePollCommand.StartVoice(language, mode)
            }
            "finish_voice" -> PhonePollCommand.FinishVoice
            "cancel_voice" -> PhonePollCommand.CancelVoice
            "stop_voice" -> PhonePollCommand.StopVoice
            "noop" -> PhonePollCommand.Noop
            else -> PhonePollCommand.Error("Unsupported command: $command")
        }
    }

    /**
     * Parses and validates a UDP discovery response from a Desktop Companion on the local LAN.
     * Strictly rejects non-local/public [senderHost], non-matching app tags, or out-of-range ports.
     */
    fun parseDiscoveryResponse(json: String, senderHost: String): DiscoveredDesktop? {
        if (!isAllowedLocalHost(senderHost)) return null
        val normalizedHost = normalizeAllowedHost(senderHost) ?: return null
        val fields = parseFlatJsonObject(json) ?: return null

        val app = fields["app"] as? String ?: return null
        if (app != DISCOVERY_EXPECTED_APP) return null

        val portLong = fields["port"] as? Long ?: return null
        if (portLong < MIN_PORT || portLong > MAX_PORT) return null
        val port = portLong.toInt()

        val rawName = (fields["name"] as? String)?.trim().orEmpty()
        val sanitizedName = rawName
            .filter { it.code >= 0x20 && it.code != 0x7F }
            .take(64)
            .ifBlank { normalizedHost }

        return DiscoveredDesktop(
            host = normalizedHost,
            port = port,
            name = sanitizedName
        )
    }

    suspend fun checkHealth(host: String, port: Int, token: String): BridgeResult {
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "GET",
            path = "/health",
            jsonBody = null
        )
    }

    suspend fun toggleRecording(host: String, port: Int, token: String): BridgeResult {
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/trigger/toggle",
            jsonBody = "{}"
        )
    }

    suspend fun toggleAgentRecording(host: String, port: Int, token: String): BridgeResult {
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/trigger/agent",
            jsonBody = "{}"
        )
    }

    internal fun interpretBridgeActionResult(res: BridgeResult): BridgeResult {
        if (res !is BridgeResult.Success) return res
        val fields = parseFlatJsonObject(res.message) ?: return res
        val okFlag = fields["ok"] as? Boolean
        val action = (fields["action"] as? String)?.trim()?.lowercase(Locale.ROOT) ?: ""
        val rejectedAction = action in setOf(
            "stale_ignored",
            "command_skipped",
            "agent_skipped",
            "deferred_recording_active",
            "agent_blocked",
            "agent_confirm_rejected",
            "agent_confirm_mismatch"
        )
        if (okFlag == false || rejectedAction) {
            val detail = (fields["message"] as? String)?.takeIf { it.isNotBlank() }
                ?: (fields["reason"] as? String)?.takeIf { it.isNotBlank() }
                ?: (fields["error"] as? String)?.takeIf { it.isNotBlank() }
                ?: action.ifBlank { "rejected" }
            return BridgeResult.Failure(
                reason = detail,
                isRejected = true,
                transportSent = true,
                action = action
            )
        }
        return res
    }

    suspend fun sendAgentCommand(
        host: String,
        port: Int,
        token: String,
        text: String,
        sessionId: String = ""
    ): BridgeResult {
        if (text.isBlank()) {
            return BridgeResult.Failure("Text is empty")
        }
        val sb = StringBuilder(text.length + sessionId.length + 48)
        sb.append("{\"text\":")
        appendJsonString(sb, text)
        if (sessionId.isNotBlank()) {
            sb.append(",\"session_id\":")
            appendJsonString(sb, sessionId.trim())
        }
        sb.append('}')
        return interpretBridgeActionResult(
            executeRequest(
                host = host,
                port = port,
                token = token,
                method = "POST",
                path = "/agent/execute",
                jsonBody = sb.toString()
            )
        )
    }

    suspend fun sendUnicodeText(
        host: String,
        port: Int,
        token: String,
        text: String,
        autoCommands: Boolean = true,
        sessionId: String = ""
    ): BridgeResult {
        if (text.isEmpty()) {
            return BridgeResult.Failure("Text is empty")
        }
        val payload = buildJsonTextPayload(
            text = text,
            autoCommands = autoCommands,
            sessionId = sessionId
        )
        return interpretBridgeActionResult(
            executeRequest(
                host = host,
                port = port,
                token = token,
                method = "POST",
                path = "/inject/text",
                jsonBody = payload
            )
        )
    }

    suspend fun registerPhoneMic(
        host: String,
        port: Int,
        token: String,
        deviceName: String
    ): BridgeResult {
        val normalizedName = deviceName.trim().ifBlank { "Android" }
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/phone/register",
            jsonBody = buildRegisterPayload(normalizedName)
        )
    }

    suspend fun unregisterPhoneMic(
        host: String,
        port: Int,
        token: String
    ): BridgeResult {
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/phone/unregister",
            jsonBody = "{}"
        )
    }

    suspend fun reportPhoneStatus(
        host: String,
        port: Int,
        token: String,
        state: String,
        partialText: String = "",
        error: String = "",
        sessionId: String = ""
    ): BridgeResult {
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/phone/status",
            jsonBody = buildPhoneStatusPayload(
                state = state,
                partialText = partialText,
                error = error,
                sessionId = sessionId
            )
        )
    }

    suspend fun reportPhoneTelemetry(
        host: String,
        port: Int,
        token: String,
        snapshot: PhoneTelemetrySnapshot
    ): BridgeResult {
        val sb = StringBuilder(200)
        sb.append("{\"battery_pct\":").append(snapshot.batteryPct)
        sb.append(",\"charging\":").append(snapshot.charging)
        sb.append(",\"battery_temp_c\":").append(String.format(Locale.ROOT, "%.1f", snapshot.batteryTempC))
        sb.append(",\"battery_drain_per_hr\":")
        if (snapshot.batteryDrainPerHr != null) {
            sb.append(String.format(Locale.ROOT, "%.2f", snapshot.batteryDrainPerHr))
        } else {
            sb.append("null")
        }
        sb.append(",\"app_ram_mb\":").append(String.format(Locale.ROOT, "%.1f", snapshot.appRamMb))
        sb.append(",\"sys_ram_used_gb\":").append(String.format(Locale.ROOT, "%.2f", snapshot.sysRamUsedGb))
        sb.append(",\"sys_ram_total_gb\":").append(String.format(Locale.ROOT, "%.2f", snapshot.sysRamTotalGb))
        sb.append(",\"sys_ram_used_pct\":").append(String.format(Locale.ROOT, "%.1f", snapshot.sysRamUsedPct))
        sb.append(",\"screen_locked\":").append(snapshot.screenLocked)
        sb.append('}')
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/phone/telemetry",
            jsonBody = sb.toString()
        )
    }

    suspend fun pollPhoneCommand(
        host: String,
        port: Int,
        token: String,
        timeoutSec: Int = 20
    ): PhonePollCommand {
        val safeTimeoutSec = timeoutSec.coerceIn(1, 25)
        val readTimeoutMs = (safeTimeoutSec + 5) * 1_000
        return when (
            val result = executeRequest(
                host = host,
                port = port,
                token = token,
                method = "GET",
                path = "/phone/poll?timeout=$safeTimeoutSec",
                jsonBody = null,
                readTimeoutMs = readTimeoutMs
            )
        ) {
            is BridgeResult.Success -> parsePollCommandResponse(result.message)
            is BridgeResult.Failure -> PhonePollCommand.Error(result.reason)
        }
    }

    /**
     * Fetches the PC Desktop Companion's current glossary & context (`GET /glossary`).
     */
    suspend fun fetchGlossary(
        host: String,
        port: Int,
        token: String
    ): GlossarySyncPayload? {
        return when (
            val result = executeRequest(
                host = host,
                port = port,
                token = token,
                method = "GET",
                path = "/glossary",
                jsonBody = null,
                maxResponseBytes = MAX_GLOSSARY_RESPONSE_BYTES
            )
        ) {
            is BridgeResult.Success -> GlossarySyncHelper.parseSyncFrame(result.message, requireCmd = false)
            is BridgeResult.Failure -> null
        }
    }

    /**
     * Sends the phone's glossary payload to PC (`POST /glossary`) for Last-Write-Wins merge.
     * Returns the authoritative merged payload from PC, or `null` on failure.
     */
    suspend fun syncGlossary(
        host: String,
        port: Int,
        token: String,
        payload: GlossarySyncPayload
    ): GlossarySyncPayload? {
        return when (
            val result = executeRequest(
                host = host,
                port = port,
                token = token,
                method = "POST",
                path = "/glossary",
                jsonBody = GlossarySyncHelper.buildJsonPayload(payload),
                maxResponseBytes = MAX_GLOSSARY_RESPONSE_BYTES
            )
        ) {
            is BridgeResult.Success -> GlossarySyncHelper.parseSyncFrame(result.message, requireCmd = false)
            is BridgeResult.Failure -> null
        }
    }

    /**
     * Broadcasts a local-LAN UDP discovery probe on [discoveryPort] and collects valid
     * PocketHID Desktop Companion replies for up to [timeoutMs].
     * Strictly filters sender IPs through [isAllowedLocalHost] and deduplicates by `host:port`.
     */
    suspend fun discoverLocalDesktops(
        discoveryPort: Int = DEFAULT_DISCOVERY_PORT,
        timeoutMs: Int = 1_500
    ): List<DiscoveredDesktop> = withContext(Dispatchers.IO) {
        if (discoveryPort !in MIN_PORT..MAX_PORT) {
            return@withContext emptyList()
        }
        val safeTimeoutMs = timeoutMs.coerceIn(200, 5_000)
        val discovered = LinkedHashMap<String, DiscoveredDesktop>()
        var socket: DatagramSocket? = null
        var cancelHandle: kotlinx.coroutines.DisposableHandle? = null

        try {
            val udpSocket = DatagramSocket().apply {
                broadcast = true
            }
            socket = udpSocket

            val job = currentCoroutineContext()[Job]
            cancelHandle = job?.invokeOnCompletion { cause ->
                if (cause != null) {
                    CoroutineScope(Dispatchers.IO).launch {
                        runCatching { udpSocket.close() }
                    }
                }
            }

            val probeBytes = DISCOVERY_PROBE_MESSAGE.toByteArray(Charsets.UTF_8)
            val targets = LinkedHashSet<InetAddress>()
            runCatching { targets.add(InetAddress.getByName("255.255.255.255")) }
            runCatching {
                val interfaces = NetworkInterface.getNetworkInterfaces()
                while (interfaces != null && interfaces.hasMoreElements()) {
                    val nif = interfaces.nextElement()
                    if (!nif.isUp || nif.isLoopback) continue
                    for (ifaceAddr in nif.interfaceAddresses) {
                        val bcast = ifaceAddr.broadcast
                        if (bcast is Inet4Address) {
                            targets.add(bcast)
                        }
                    }
                }
            }

            for (target in targets) {
                runCatching {
                    val packet = DatagramPacket(probeBytes, probeBytes.size, target, discoveryPort)
                    udpSocket.send(packet)
                }
            }

            val deadlineNanos = System.nanoTime() + safeTimeoutMs * 1_000_000L
            val recvBuf = ByteArray(1024)
            while (currentCoroutineContext().isActive) {
                val remainingMs = ((deadlineNanos - System.nanoTime()) / 1_000_000L).toInt()
                if (remainingMs <= 0) break
                udpSocket.soTimeout = remainingMs.coerceAtLeast(1)
                val reply = DatagramPacket(recvBuf, recvBuf.size)
                try {
                    udpSocket.receive(reply)
                } catch (_: SocketTimeoutException) {
                    break
                }

                val senderHost = reply.address?.hostAddress ?: continue
                if (!isAllowedLocalHost(senderHost)) continue
                val payload = String(reply.data, reply.offset, reply.length, Charsets.UTF_8).trim()
                val desktop = parseDiscoveryResponse(payload, senderHost) ?: continue
                discovered.putIfAbsent("${desktop.host}:${desktop.port}", desktop)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Return any desktops discovered prior to socket error
        } finally {
            cancelHandle?.dispose()
            runCatching { socket?.close() }
        }

        discovered.values.toList()
    }

    private suspend fun executeRequest(
        host: String,
        port: Int,
        token: String,
        method: String,
        path: String,
        jsonBody: String?,
        readTimeoutMs: Int = READ_TIMEOUT_MS,
        maxResponseBytes: Int = MAX_RESPONSE_BYTES
    ): BridgeResult = withContext(Dispatchers.IO) {
        val configError = validateConfig(host, port, token)
        if (configError != null) {
            return@withContext BridgeResult.Failure(configError)
        }

        val normalizedHost = normalizeAllowedHost(host)
            ?: return@withContext BridgeResult.Failure("Host is not an allowed local LAN address")
        val urlHost = if (normalizedHost.contains(':')) "[$normalizedHost]" else normalizedHost

        var connection: HttpURLConnection? = null
        var cancelHandle: kotlinx.coroutines.DisposableHandle? = null
        var requestSent = false
        try {
            val url = URL("http://$urlHost:$port$path")
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = CONNECT_TIMEOUT_MS
                readTimeout = readTimeoutMs
                instanceFollowRedirects = false
                useCaches = false
                setRequestProperty("Connection", "close")
                setRequestProperty(TOKEN_HEADER, token.trim())
                setRequestProperty("Accept", "application/json")
            }
            connection = conn

            val job = currentCoroutineContext()[Job]
            cancelHandle = job?.invokeOnCompletion { cause ->
                if (cause != null) {
                    CoroutineScope(Dispatchers.IO).launch {
                        runCatching { conn.disconnect() }
                    }
                }
            }

            if (jsonBody != null) {
                val payloadBytes = jsonBody.toByteArray(Charsets.UTF_8)
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.setRequestProperty("Content-Length", payloadBytes.size.toString())
                writeRequestBody(conn.outputStream, payloadBytes) {
                    requestSent = true
                }
            } else {
                conn.connect()
                requestSent = true
            }

            val statusCode = conn.responseCode
            val responseStream = if (statusCode in 200..299) {
                conn.inputStream
            } else {
                conn.errorStream
            }
            val responseText = readBoundedUtf8(responseStream, maxResponseBytes).trim()

            if (statusCode in 200..299) {
                BridgeResult.Success(responseText.ifBlank { "OK" })
            } else {
                val parsedErr = parseFlatJsonObject(responseText)
                val errAction = (parsedErr?.get("action") as? String)?.trim()?.lowercase(Locale.ROOT) ?: ""
                val reason = if (responseText.isNotBlank()) {
                    "HTTP $statusCode: $responseText"
                } else {
                    "HTTP $statusCode"
                }
                BridgeResult.Failure(
                    reason = reason,
                    isRejected = statusCode in 400..499,
                    transportSent = true,
                    action = errAction.ifBlank { "http_$statusCode" }
                )
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: SocketTimeoutException) {
            currentCoroutineContext().ensureActive()
            BridgeResult.Failure("Connection timed out", transportSent = requestSent)
        } catch (_: ConnectException) {
            currentCoroutineContext().ensureActive()
            BridgeResult.Failure("Connection refused", transportSent = requestSent)
        } catch (e: Exception) {
            currentCoroutineContext().ensureActive()
            BridgeResult.Failure(
                reason = e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName,
                transportSent = requestSent
            )
        } finally {
            cancelHandle?.dispose()
            connection?.disconnect()
        }
    }

    internal fun writeRequestBody(
        outputStream: java.io.OutputStream,
        payloadBytes: ByteArray,
        onBeforeWrite: () -> Unit
    ) {
        outputStream.use { out ->
            // Mark request as potentially transmitted before any byte is written so
            // mid-write or mid-flush failures never falsely trigger HID fallback.
            onBeforeWrite()
            out.write(payloadBytes)
            out.flush()
        }
    }

    internal fun executePostWithCustomWriterForTest(
        openStream: () -> java.io.OutputStream,
        payloadBytes: ByteArray
    ): BridgeResult {
        var requestSent = false
        return try {
            writeRequestBody(openStream(), payloadBytes) {
                requestSent = true
            }
            BridgeResult.Success("OK")
        } catch (_: SocketTimeoutException) {
            BridgeResult.Failure("Connection timed out", transportSent = requestSent)
        } catch (_: ConnectException) {
            BridgeResult.Failure("Connection refused", transportSent = requestSent)
        } catch (e: Exception) {
            BridgeResult.Failure(
                reason = e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName,
                transportSent = requestSent
            )
        }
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

    internal fun parseFlatJsonObject(json: String): Map<String, Any?>? {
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

    private fun readBoundedUtf8(stream: InputStream?, maxBytes: Int = MAX_RESPONSE_BYTES): String {
        if (stream == null) return ""
        return stream.use { input ->
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(1024)
            var remaining = maxBytes
            while (remaining > 0) {
                val read = input.read(buffer, 0, minOf(buffer.size, remaining))
                if (read <= 0) break
                out.write(buffer, 0, read)
                remaining -= read
            }
            out.toString(Charsets.UTF_8.name())
        }
    }

    fun normalizeAllowedHost(rawHost: String): String? {
        val trimmed = rawHost.trim()
        if (trimmed.isEmpty()) return null

        if (trimmed.any {
                it.isWhitespace() ||
                    it == '/' ||
                    it == '\\' ||
                    it == '@' ||
                    it == '?' ||
                    it == '#' ||
                    it.code < 0x20 ||
                    it.code == 0x7F
            }
        ) {
            return null
        }

        // Optional IPv6 bracket handling: allow ONLY [::1] when bracketed
        if (trimmed.startsWith('[') || trimmed.endsWith(']')) {
            if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
                val inner = trimmed.substring(1, trimmed.length - 1)
                return if (inner == "::1") "::1" else null
            }
            return null
        }
        if (trimmed.contains('[') || trimmed.contains(']')) {
            return null
        }

        if (trimmed.equals("localhost", ignoreCase = true)) {
            return "localhost"
        }
        if (trimmed == "::1") {
            return "::1"
        }
        if (trimmed.contains(':')) {
            return null
        }

        val ipv4 = parseStrictIpv4(trimmed)
        if (ipv4 != null) {
            val a = ipv4[0]
            val b = ipv4[1]
            val isAllowedIpv4 = when {
                a == 127 -> true
                a == 10 -> true
                a == 172 && b in 16..31 -> true
                a == 192 && b == 168 -> true
                a == 169 && b == 254 -> true
                else -> false
            }
            return if (isAllowedIpv4) trimmed else null
        }

        val lower = trimmed.lowercase(Locale.ROOT)
        if (lower.endsWith(".local")) {
            val label = lower.removeSuffix(".local")
            if (label.length in 1..63 &&
                !label.startsWith('-') &&
                !label.endsWith('-') &&
                label.all { it in 'a'..'z' || it in '0'..'9' || it == '-' }
            ) {
                return lower
            }
        }

        return null
    }

    private fun parseStrictIpv4(host: String): IntArray? {
        val parts = host.split('.')
        if (parts.size != 4) return null
        val octets = IntArray(4)
        for (i in 0 until 4) {
            val part = parts[i]
            if (part.isEmpty() || part.length > 3) return null
            if (part.length > 1 && part[0] == '0') return null
            if (!part.all { it in '0'..'9' }) return null
            val value = part.toIntOrNull() ?: return null
            if (value !in 0..255) return null
            octets[i] = value
        }
        return octets
    }
}
