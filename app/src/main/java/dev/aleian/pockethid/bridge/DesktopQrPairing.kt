package dev.aleian.pockethid.bridge

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import java.net.URLDecoder
import java.util.Locale

data class DesktopPairingPayload(
    val version: Int,
    val pcName: String,
    val bluetoothMac: String?,
    val lanHost: String?,
    val lanPort: Int,
    val lanToken: String?
)

sealed class QrPairingParseResult {
    data class Valid(val payload: DesktopPairingPayload) : QrPairingParseResult()
    data class Invalid(val reason: String) : QrPairingParseResult()
}

/**
 * Pure JVM parser & validator for PocketHID v1 offline QR pairing payloads.
 *
 * Shared protocol (`v=1`, matching Windows Desktop Companion 100%):
 * `pockethid://pair?v=1&name=<URL_ENCODED_PC_NAME>&bt=<MAC_UPPER_COLON>&ip=<LAN_IPV4>&port=<LAN_PORT>&token=<LAN_TOKEN>`
 *
 * Also supports compact JSON fallback:
 * `{"v":1,"name":"...","bt":"...","ip":"...","port":8765,"token":"..."}`
 *
 * Enforces strict SSRF / local-LAN host validation via [DesktopLanBridgeClient.normalizeAllowedHost]
 * and [DesktopLanBridgeClient.isAllowedLocalHost]. Never uses `android.net.Uri` so JVM unit tests
 * execute cleanly without Robolectric.
 */
object DesktopQrPairing {

    const val SCHEME: String = "pockethid"
    const val HOST: String = "pair"
    const val PROTOCOL_VERSION: Int = 1
    const val DEFAULT_PC_NAME: String = "PocketHID PC"
    const val MIN_TOKEN_LENGTH: Int = 8
    const val MAX_TOKEN_LENGTH: Int = 256
    private const val MAX_RAW_LENGTH: Int = 2_048
    private const val MAX_PC_NAME_LENGTH: Int = 64

    private val MAC_REGEX = Regex("^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

    fun parse(raw: String): QrPairingParseResult {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) {
            return QrPairingParseResult.Invalid("Empty QR payload")
        }
        if (trimmed.length > MAX_RAW_LENGTH) {
            return QrPairingParseResult.Invalid("QR payload too large")
        }
        return if (trimmed.startsWith("{")) {
            parseJsonPayload(trimmed)
        } else {
            parseUriPayload(trimmed)
        }
    }

    @SuppressLint("MissingPermission")
    fun findMatchingBondedDevice(
        payload: DesktopPairingPayload,
        bondedDevices: List<BluetoothDevice>
    ): BluetoothDevice? {
        if (bondedDevices.isEmpty()) return null
        val candidates = bondedDevices.map { device ->
            val address = runCatching { device.address }.getOrNull()
            val name = runCatching { device.name }.getOrNull()
            address to name
        }
        val matchedIndex = findMatchingDeviceIndex(payload, candidates) ?: return null
        return bondedDevices.getOrNull(matchedIndex)
    }

    internal fun findMatchingDeviceIndex(
        payload: DesktopPairingPayload,
        candidates: List<Pair<String?, String?>>
    ): Int? {
        val targetMac = payload.bluetoothMac?.trim()?.takeIf { it.isNotEmpty() }
        if (targetMac != null) {
            val macIndex = candidates.indexOfFirst { (address, _) ->
                address != null && address.trim().equals(targetMac, ignoreCase = true)
            }
            if (macIndex >= 0) return macIndex
        }

        val targetName = payload.pcName.trim()
        if (targetName.isNotEmpty()) {
            val nameIndex = candidates.indexOfFirst { (_, name) ->
                name != null && name.trim().equals(targetName, ignoreCase = true)
            }
            if (nameIndex >= 0) return nameIndex
        }
        return null
    }

    private fun parseUriPayload(raw: String): QrPairingParseResult {
        val schemeSep = raw.indexOf("://")
        if (schemeSep <= 0) {
            return QrPairingParseResult.Invalid("Unsupported QR format (expected pockethid://pair)")
        }

        val scheme = raw.substring(0, schemeSep).lowercase(Locale.ROOT)
        if (scheme != SCHEME) {
            return QrPairingParseResult.Invalid("Unsupported QR scheme: $scheme")
        }

        val afterScheme = raw.substring(schemeSep + 3)
        val hashIndex = afterScheme.indexOf('#')
        val withoutFragment = if (hashIndex >= 0) afterScheme.substring(0, hashIndex) else afterScheme

        val queryIndex = withoutFragment.indexOf('?')
        if (queryIndex < 0) {
            return QrPairingParseResult.Invalid("Missing pairing query parameters")
        }

        val authorityAndPath = withoutFragment.substring(0, queryIndex)
        if (authorityAndPath.any { it == '@' || it == ':' || it.isWhitespace() }) {
            return QrPairingParseResult.Invalid("Invalid pairing URI authority")
        }

        val host = authorityAndPath.substringBefore('/').lowercase(Locale.ROOT)
        val extraPath = if ('/' in authorityAndPath) authorityAndPath.substringAfter('/') else ""
        if (host != HOST) {
            return QrPairingParseResult.Invalid("Unsupported pairing host: $host")
        }
        if (extraPath.isNotEmpty()) {
            return QrPairingParseResult.Invalid("Unexpected pairing path: /$extraPath")
        }

        val query = withoutFragment.substring(queryIndex + 1)
        if (query.isBlank()) {
            return QrPairingParseResult.Invalid("Missing pairing query parameters")
        }

        val params = LinkedHashMap<String, String>()
        for (segment in query.split('&')) {
            if (segment.isEmpty()) continue
            val eqIndex = segment.indexOf('=')
            val rawKey = if (eqIndex >= 0) segment.substring(0, eqIndex) else segment
            val rawVal = if (eqIndex >= 0) segment.substring(eqIndex + 1) else ""
            val key = decodeQueryComponent(rawKey)?.trim()?.lowercase(Locale.ROOT)
                ?: return QrPairingParseResult.Invalid("Malformed URL encoding in query key")
            val value = decodeQueryComponent(rawVal)
                ?: return QrPairingParseResult.Invalid("Malformed URL encoding in parameter '$key'")
            if (key.isNotEmpty()) {
                params[key] = value
            }
        }

        val rawVersion = params["v"]?.trim()
        if (rawVersion.isNullOrEmpty()) {
            return QrPairingParseResult.Invalid("Missing protocol version")
        }
        val version = rawVersion.toIntOrNull()
        if (version != PROTOCOL_VERSION) {
            return QrPairingParseResult.Invalid("Unsupported protocol version: $rawVersion")
        }

        val rawPort = params["port"]
        val parsedPort = parsePortString(rawPort)
            ?: return QrPairingParseResult.Invalid("Invalid LAN port: $rawPort")

        return validateFields(
            version = version,
            rawName = params["name"],
            rawMac = params["bt"],
            rawHost = params["ip"],
            port = parsedPort,
            rawToken = params["token"]
        )
    }

    private fun parseJsonPayload(raw: String): QrPairingParseResult {
        val fields = DesktopLanBridgeClient.parseFlatJsonObject(raw)
            ?: return QrPairingParseResult.Invalid("Malformed JSON pairing payload")

        val versionValue = fields["v"]
            ?: return QrPairingParseResult.Invalid("Missing protocol version")
        val version = when (versionValue) {
            is Long -> if (versionValue == PROTOCOL_VERSION.toLong()) PROTOCOL_VERSION else null
            is String -> versionValue.trim().toIntOrNull()?.takeIf { it == PROTOCOL_VERSION }
            else -> null
        } ?: return QrPairingParseResult.Invalid("Unsupported protocol version: $versionValue")

        val rawName = when (val v = fields["name"]) {
            null -> null
            is String -> v
            else -> return QrPairingParseResult.Invalid("Invalid PC name field")
        }
        val rawMac = when (val v = fields["bt"]) {
            null -> null
            is String -> v
            else -> return QrPairingParseResult.Invalid("Invalid Bluetooth MAC field")
        }
        val rawHost = when (val v = fields["ip"]) {
            null -> null
            is String -> v
            else -> return QrPairingParseResult.Invalid("Invalid LAN IP field")
        }
        val port = when (val v = fields["port"]) {
            null -> DesktopLanBridgeClient.DEFAULT_PORT
            is Long -> {
                if (v < DesktopLanBridgeClient.MIN_PORT || v > DesktopLanBridgeClient.MAX_PORT) {
                    return QrPairingParseResult.Invalid("Invalid LAN port: $v")
                }
                v.toInt()
            }
            is String -> parsePortString(v)
                ?: return QrPairingParseResult.Invalid("Invalid LAN port: $v")
            else -> return QrPairingParseResult.Invalid("Invalid LAN port field")
        }
        val rawToken = when (val v = fields["token"]) {
            null -> null
            is String -> v
            else -> return QrPairingParseResult.Invalid("Invalid LAN token field")
        }

        return validateFields(
            version = version,
            rawName = rawName,
            rawMac = rawMac,
            rawHost = rawHost,
            port = port,
            rawToken = rawToken
        )
    }

    private fun validateFields(
        version: Int,
        rawName: String?,
        rawMac: String?,
        rawHost: String?,
        port: Int,
        rawToken: String?
    ): QrPairingParseResult {
        val pcName = rawName
            ?.trim()
            ?.filter { it.code >= 0x20 && it.code != 0x7F }
            ?.take(MAX_PC_NAME_LENGTH)
            ?.ifBlank { DEFAULT_PC_NAME }
            ?: DEFAULT_PC_NAME

        val normalizedMac: String? = if (rawMac.isNullOrEmpty()) {
            null
        } else {
            val candidate = rawMac.trim()
            if (!MAC_REGEX.matches(candidate)) {
                return QrPairingParseResult.Invalid("Invalid Bluetooth MAC address")
            }
            candidate.uppercase(Locale.ROOT)
        }

        val normalizedHost: String? = if (rawHost.isNullOrEmpty()) {
            null
        } else {
            val normalized = DesktopLanBridgeClient.normalizeAllowedHost(rawHost)
            if (normalized == null || !DesktopLanBridgeClient.isAllowedLocalHost(normalized)) {
                return QrPairingParseResult.Invalid("Rejected non-local LAN host: $rawHost")
            }
            normalized
        }

        val normalizedToken: String? = if (rawToken.isNullOrEmpty()) {
            null
        } else {
            val trimmedToken = rawToken.trim()
            if (trimmedToken.length !in MIN_TOKEN_LENGTH..MAX_TOKEN_LENGTH) {
                return QrPairingParseResult.Invalid(
                    "LAN token must be $MIN_TOKEN_LENGTH..$MAX_TOKEN_LENGTH characters"
                )
            }
            if (trimmedToken.any { it.isWhitespace() || it.code < 0x20 || it.code == 0x7F }) {
                return QrPairingParseResult.Invalid("LAN token contains invalid whitespace or control characters")
            }
            trimmedToken
        }

        val hasValidBt = normalizedMac != null
        val hasValidLan = normalizedHost != null && normalizedToken != null
        if (!hasValidBt && !hasValidLan) {
            return QrPairingParseResult.Invalid(
                "Pairing QR must include a Bluetooth MAC or both LAN IP and token"
            )
        }

        return QrPairingParseResult.Valid(
            DesktopPairingPayload(
                version = version,
                pcName = pcName,
                bluetoothMac = normalizedMac,
                lanHost = normalizedHost,
                lanPort = port,
                lanToken = normalizedToken
            )
        )
    }

    private fun parsePortString(rawPort: String?): Int? {
        if (rawPort.isNullOrEmpty()) {
            return DesktopLanBridgeClient.DEFAULT_PORT
        }
        val trimmed = rawPort.trim()
        if (trimmed.isEmpty() || !trimmed.all { it in '0'..'9' }) {
            return null
        }
        val parsed = trimmed.toIntOrNull() ?: return null
        return if (parsed in DesktopLanBridgeClient.MIN_PORT..DesktopLanBridgeClient.MAX_PORT) {
            parsed
        } else {
            null
        }
    }

    private fun decodeQueryComponent(raw: String): String? {
        return try {
            URLDecoder.decode(raw, Charsets.UTF_8.name())
        } catch (_: IllegalArgumentException) {
            null
        }
    }
}
