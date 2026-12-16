package dev.aleian.pockethid.bridge

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URL
import java.util.Locale

sealed class BridgeResult {
    data class Success(val message: String = "OK") : BridgeResult()
    data class Failure(val reason: String) : BridgeResult()
}

/**
 * Strict local-LAN-only HTTP/JSON client for the optional PocketHID Desktop Voice Companion.
 * Uses only standard [HttpURLConnection] on [Dispatchers.IO] with zero extra dependencies
 * and blocks all non-local / public hosts to preserve PocketHID's offline privacy boundary.
 */
object DesktopLanBridgeClient {

    const val DEFAULT_PORT: Int = 8765
    const val MIN_PORT: Int = 1024
    const val MAX_PORT: Int = 65535
    const val TOKEN_HEADER: String = "X-PocketHID-Token"

    private const val CONNECT_TIMEOUT_MS: Int = 2_000
    private const val READ_TIMEOUT_MS: Int = 2_000
    private const val MAX_RESPONSE_BYTES: Int = 4_096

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
    fun buildJsonTextPayload(text: String, autoCommands: Boolean = true): String {
        val sb = StringBuilder(text.length + 40)
        sb.append("{\"text\":\"")
        for (ch in text) {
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
        sb.append("\",\"auto_commands\":")
        sb.append(autoCommands)
        sb.append('}')
        return sb.toString()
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

    suspend fun sendUnicodeText(
        host: String,
        port: Int,
        token: String,
        text: String,
        autoCommands: Boolean = true
    ): BridgeResult {
        if (text.isEmpty()) {
            return BridgeResult.Failure("Text is empty")
        }
        val payload = buildJsonTextPayload(text = text, autoCommands = autoCommands)
        return executeRequest(
            host = host,
            port = port,
            token = token,
            method = "POST",
            path = "/inject/text",
            jsonBody = payload
        )
    }

    private suspend fun executeRequest(
        host: String,
        port: Int,
        token: String,
        method: String,
        path: String,
        jsonBody: String?
    ): BridgeResult = withContext(Dispatchers.IO) {
        val configError = validateConfig(host, port, token)
        if (configError != null) {
            return@withContext BridgeResult.Failure(configError)
        }

        val normalizedHost = normalizeAllowedHost(host)
            ?: return@withContext BridgeResult.Failure("Host is not an allowed local LAN address")
        val urlHost = if (normalizedHost.contains(':')) "[$normalizedHost]" else normalizedHost

        var connection: HttpURLConnection? = null
        try {
            val url = URL("http://$urlHost:$port$path")
            connection = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = CONNECT_TIMEOUT_MS
                readTimeout = READ_TIMEOUT_MS
                instanceFollowRedirects = false
                useCaches = false
                setRequestProperty("Connection", "close")
                setRequestProperty(TOKEN_HEADER, token.trim())
                setRequestProperty("Accept", "application/json")
            }

            if (jsonBody != null) {
                val payloadBytes = jsonBody.toByteArray(Charsets.UTF_8)
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.setRequestProperty("Content-Length", payloadBytes.size.toString())
                connection.outputStream.use { out ->
                    out.write(payloadBytes)
                    out.flush()
                }
            }

            val statusCode = connection.responseCode
            val responseStream = if (statusCode in 200..299) {
                connection.inputStream
            } else {
                connection.errorStream
            }
            val responseText = readBoundedUtf8(responseStream).trim()

            if (statusCode in 200..299) {
                BridgeResult.Success(responseText.ifBlank { "OK" })
            } else {
                val reason = if (responseText.isNotBlank()) {
                    "HTTP $statusCode: $responseText"
                } else {
                    "HTTP $statusCode"
                }
                BridgeResult.Failure(reason)
            }
        } catch (_: SocketTimeoutException) {
            BridgeResult.Failure("Connection timed out")
        } catch (_: ConnectException) {
            BridgeResult.Failure("Connection refused")
        } catch (e: Exception) {
            BridgeResult.Failure(e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName)
        } finally {
            connection?.disconnect()
        }
    }

    private fun readBoundedUtf8(stream: InputStream?): String {
        if (stream == null) return ""
        return stream.use { input ->
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(1024)
            var remaining = MAX_RESPONSE_BYTES
            while (remaining > 0) {
                val read = input.read(buffer, 0, minOf(buffer.size, remaining))
                if (read <= 0) break
                out.write(buffer, 0, read)
                remaining -= read
            }
            out.toString(Charsets.UTF_8.name())
        }
    }

    private fun normalizeAllowedHost(rawHost: String): String? {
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
