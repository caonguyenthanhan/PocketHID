package dev.aleian.pockethid.update

import java.io.File
import java.net.URI
import java.net.URL
import java.security.MessageDigest
import java.util.Locale

data class SemVer(
    val major: Int,
    val minor: Int,
    val patch: Int,
    val preRelease: String? = null
) : Comparable<SemVer> {
    override fun compareTo(other: SemVer): Int {
        if (major != other.major) return major.compareTo(other.major)
        if (minor != other.minor) return minor.compareTo(other.minor)
        if (patch != other.patch) return patch.compareTo(other.patch)

        val a = preRelease?.takeIf { it.isNotEmpty() }
        val b = other.preRelease?.takeIf { it.isNotEmpty() }
        if (a == b) return 0
        if (a == null) return 1   // Stable release > pre-release (2.4.3 > 2.4.3-rc1)
        if (b == null) return -1  // Pre-release < stable release (2.4.3-rc1 < 2.4.3)
        return comparePreRelease(a, b)
    }

    override fun toString(): String =
        if (preRelease.isNullOrEmpty()) "$major.$minor.$patch" else "$major.$minor.$patch-$preRelease"

    companion object {
        private val TOKEN_REGEX = Regex("[A-Za-z]+|\\d+")

        private fun comparePreRelease(a: String, b: String): Int {
            val partsA = a.split('.').flatMap { TOKEN_REGEX.findAll(it).map { m -> m.value }.toList() }
            val partsB = b.split('.').flatMap { TOKEN_REGEX.findAll(it).map { m -> m.value }.toList() }
            val limit = minOf(partsA.size, partsB.size)
            for (i in 0 until limit) {
                val pa = partsA[i]
                val pb = partsB[i]
                if (pa == pb) continue
                val na = pa.toIntOrNull()
                val nb = pb.toIntOrNull()
                return when {
                    na != null && nb != null -> na.compareTo(nb)
                    na != null -> -1 // Numeric identifiers have lower precedence than alpha
                    nb != null -> 1
                    else -> pa.lowercase(Locale.ROOT).compareTo(pb.lowercase(Locale.ROOT))
                }
            }
            return partsA.size.compareTo(partsB.size)
        }
    }
}

data class ReleaseInfo(
    val tagName: String,
    val version: SemVer,
    val title: String,
    val releaseNotes: String,
    val htmlUrl: String,
    val apkAssetName: String,
    val apkDownloadUrl: String,
    val apkSizeBytes: Long,
    val sha256AssetName: String,
    val sha256DownloadUrl: String
)

sealed class PackageVerificationResult {
    data object Valid : PackageVerificationResult()
    data class Invalid(val reason: String) : PackageVerificationResult()
}

/**
 * Pure-Kotlin security contract and parsers for PocketHID's 3-layer verified GitHub Auto-Update:
 * - Layer 1: Strict HTTPS GitHub host allowlist & manual redirect validation.
 * - Layer 2: Constant-time SHA-256 verification against the release `.sha256` asset.
 * - Layer 3: Package ID, anti-downgrade versionCode, and pinned signing certificate verification.
 */
object AppUpdateContract {

    const val GITHUB_OWNER = "caonguyenthanhan"
    const val GITHUB_REPO = "PocketHID"
    const val LATEST_RELEASE_API_URL =
        "https://api.github.com/repos/caonguyenthanhan/PocketHID/releases/latest"
    const val RELEASES_LIST_API_URL =
        "https://api.github.com/repos/caonguyenthanhan/PocketHID/releases?per_page=15"
    const val EXPECTED_APPLICATION_ID = "dev.aleian.pockethid"
    const val TRUSTED_RELEASE_CERT_SHA256 =
        "21b4dd3c2919b844a5eb5c5de8c0d2a39ae9bec5b6042cabaf722e82d32961a9"
    const val MAX_REDIRECT_HOPS = 5
    const val MAX_APK_BYTES: Long = 150L * 1024L * 1024L
    const val MAX_CHECKSUM_BYTES: Long = 4L * 1024L
    const val MAX_API_JSON_BYTES: Long = 512L * 1024L

    val ALLOWED_UPDATE_HOSTS: Set<String> = setOf(
        "api.github.com",
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com"
    )

    private const val MAX_JSON_DEPTH = 64
    private val SEMVER_REGEX = Regex("^(0|[1-9]\\d*)\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)$")
    private val INSTALLED_SEMVER_REGEX = Regex(
        "^(0|[1-9]\\d*)\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)(?:-([0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?$"
    )

    private object JsonParseError

    /**
     * Parses a strict stable SemVer string (e.g. `"1.3.0"` or `"v1.3.0"`).
     * Rejects pre-release suffixes (`-rc.1`, `-beta`), build metadata (`+1`), and malformed versions.
     */
    fun parseSemVer(raw: String): SemVer? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        val normalized = if (trimmed[0] == 'v' || trimmed[0] == 'V') {
            trimmed.substring(1)
        } else {
            trimmed
        }
        val match = SEMVER_REGEX.matchEntire(normalized) ?: return null
        val major = match.groupValues[1].toIntOrNull() ?: return null
        val minor = match.groupValues[2].toIntOrNull() ?: return null
        val patch = match.groupValues[3].toIntOrNull() ?: return null
        return SemVer(major = major, minor = minor, patch = patch)
    }

    /**
     * Parses an installed app version string, supporting optional pre-release suffixes such as
     * `"2.4.3-rc1"` or `"v2.4.3-rc.2"` while keeping remote release parsing strict.
     */
    fun parseInstalledSemVer(raw: String): SemVer? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        val normalized = if (trimmed[0] == 'v' || trimmed[0] == 'V') {
            trimmed.substring(1)
        } else {
            trimmed
        }
        val match = INSTALLED_SEMVER_REGEX.matchEntire(normalized) ?: return null
        val major = match.groupValues[1].toIntOrNull() ?: return null
        val minor = match.groupValues[2].toIntOrNull() ?: return null
        val patch = match.groupValues[3].toIntOrNull() ?: return null
        val preRelease = match.groupValues[4].takeIf { it.isNotEmpty() }
        return SemVer(major = major, minor = minor, patch = patch, preRelease = preRelease)
    }

    /**
     * Layer 1 — Validates that [rawUrl] is a strict HTTPS URL pointing ONLY to [ALLOWED_UPDATE_HOSTS],
     * with no userinfo (`@`), no whitespace/control/backslash characters, and only default or `:443` port.
     */
    fun isAllowedUpdateUrl(rawUrl: String): Boolean {
        if (rawUrl.isEmpty()) return false
        if (rawUrl.any { it.isWhitespace() || it.code < 0x20 || it.code == 0x7F || it == '\\' }) {
            return false
        }

        val uri = runCatching { URI(rawUrl) }.getOrNull() ?: return false
        val scheme = uri.scheme?.lowercase(Locale.ROOT) ?: return false
        if (scheme != "https") return false

        if (uri.rawUserInfo != null || uri.userInfo != null) return false
        val rawAuthority = uri.rawAuthority ?: return false
        if (rawAuthority.isEmpty() || rawAuthority.contains('@')) return false

        val host = uri.host?.lowercase(Locale.ROOT) ?: return false
        if (host !in ALLOWED_UPDATE_HOSTS) return false

        val port = uri.port
        if (port != -1 && port != 443) return false

        val expectedAuthority = if (port == 443) "$host:443" else host
        if (!rawAuthority.equals(expectedAuthority, ignoreCase = true)) return false

        // Defense-in-depth against URI/URL parser differentials
        val url = runCatching { URL(rawUrl) }.getOrNull() ?: return false
        if (!url.protocol.equals("https", ignoreCase = true)) return false
        if (url.userInfo != null) return false
        if (!url.host.equals(host, ignoreCase = true)) return false
        if (url.port != -1 && url.port != 443) return false

        return true
    }

    /**
     * Layer 1 — Resolves a relative or absolute HTTP `Location` redirect against [currentUrl]
     * and returns the resolved URL ONLY if both [currentUrl] and the destination pass [isAllowedUpdateUrl].
     */
    fun resolveAndValidateRedirect(currentUrl: String, locationHeader: String?): String? {
        if (!isAllowedUpdateUrl(currentUrl)) return null
        if (locationHeader.isNullOrEmpty()) return null
        if (locationHeader.any { it.isWhitespace() || it.code < 0x20 || it.code == 0x7F || it == '\\' }) {
            return null
        }

        val baseUri = runCatching { URI(currentUrl) }.getOrNull() ?: return null
        val resolved = runCatching {
            val locationUri = URI(locationHeader)
            if (locationUri.isAbsolute) {
                locationUri.toASCIIString()
            } else {
                baseUri.resolve(locationUri).toASCIIString()
            }
        }.getOrNull() ?: return null

        return if (isAllowedUpdateUrl(resolved)) resolved else null
    }

    /**
     * Parses a GitHub `/releases/latest` JSON payload using the pure-Kotlin JSON parser.
     * Fails closed (returns `null`) for drafts, prereleases, non-SemVer tags, missing `.apk` or
     * matching `.sha256` assets, oversized assets, or untrusted download URLs.
     */
    fun parseLatestReleaseJson(json: String): ReleaseInfo? {
        val root = parseJsonValue(json) as? Map<*, *> ?: return null
        return parseReleaseObject(root)
    }

    /**
     * Fallback parser for `/releases?per_page=15` when `/releases/latest` points to a
     * Desktop-only release (no `.apk` asset). Returns the highest valid stable Android release.
     */
    fun parseLatestAndroidReleaseFromListJson(json: String): ReleaseInfo? {
        val list = parseJsonValue(json) as? List<*> ?: return null
        var best: ReleaseInfo? = null
        for (item in list) {
            val obj = item as? Map<*, *> ?: continue
            val candidate = parseReleaseObject(obj) ?: continue
            if (best == null || candidate.version > best.version) {
                best = candidate
            }
        }
        return best
    }

    private fun parseReleaseObject(root: Map<*, *>): ReleaseInfo? {

        if (root.containsKey("draft") && root["draft"] != false) return null
        if (root.containsKey("prerelease") && root["prerelease"] != false) return null

        val tagName = (root["tag_name"] as? String)?.trim()?.takeIf { it.isNotEmpty() }
            ?: return null
        val version = parseSemVer(tagName) ?: return null

        val title = (root["name"] as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: tagName
        val releaseNotes = (root["body"] as? String)?.trim().orEmpty()

        val rawHtmlUrl = (root["html_url"] as? String)?.trim().orEmpty()
        val htmlUrl = if (rawHtmlUrl.isEmpty()) {
            "https://github.com/$GITHUB_OWNER/$GITHUB_REPO/releases/tag/$tagName"
        } else {
            if (!isAllowedUpdateUrl(rawHtmlUrl)) return null
            rawHtmlUrl
        }

        val rawAssets = root["assets"] as? List<*> ?: return null
        val assets = ArrayList<ParsedAsset>(rawAssets.size)
        for (item in rawAssets) {
            val map = item as? Map<*, *> ?: continue
            val name = (map["name"] as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: continue
            val downloadUrl = (map["browser_download_url"] as? String)?.trim()
                ?.takeIf { it.isNotEmpty() } ?: continue
            val size = when (val rawSize = map["size"]) {
                is Long -> rawSize
                is Int -> rawSize.toLong()
                is Double -> if (rawSize >= 0.0 && rawSize <= Long.MAX_VALUE.toDouble()) rawSize.toLong() else -1L
                else -> 0L
            }
            if (size < 0L) continue
            assets.add(ParsedAsset(name = name, downloadUrl = downloadUrl, sizeBytes = size))
        }

        val apkAsset = assets.firstOrNull {
            it.name.lowercase(Locale.ROOT).endsWith("-android-release.apk")
        } ?: assets.firstOrNull {
            it.name.lowercase(Locale.ROOT).endsWith(".apk")
        } ?: return null

        val expectedChecksumAssetName = "${apkAsset.name}.sha256"
        val sha256Asset = assets.firstOrNull { it.name == expectedChecksumAssetName } ?: return null

        if (apkAsset.sizeBytes > MAX_APK_BYTES) return null
        if (sha256Asset.sizeBytes > MAX_CHECKSUM_BYTES) return null
        if (!isAllowedUpdateUrl(apkAsset.downloadUrl)) return null
        if (!isAllowedUpdateUrl(sha256Asset.downloadUrl)) return null

        val effectiveVersion = Regex("""(?:^|[-_])v?(\d+\.\d+\.\d+)(?:[-_.]|$)""", RegexOption.IGNORE_CASE)
            .find(apkAsset.name)
            ?.groupValues
            ?.getOrNull(1)
            ?.let(::parseSemVer)
            ?: version

        return ReleaseInfo(
            tagName = tagName,
            version = effectiveVersion,
            title = title,
            releaseNotes = releaseNotes,
            htmlUrl = htmlUrl,
            apkAssetName = apkAsset.name,
            apkDownloadUrl = apkAsset.downloadUrl,
            apkSizeBytes = apkAsset.sizeBytes,
            sha256AssetName = sha256Asset.name,
            sha256DownloadUrl = sha256Asset.downloadUrl
        )
    }

    /**
     * Layer 2 — Parses an expected SHA-256 digest from `.sha256` file contents.
     * Supports `<64-hex>  <filename>`, `<64-hex> *<filename>`, or bare `<64-hex>`.
     * When [expectedFileName] is provided and a filename is present, verifies basename equality
     * (case-insensitive) and rejects mismatches.
     */
    fun parseExpectedSha256(content: String, expectedFileName: String? = null): String? {
        val nonBlankLines = content
            .lineSequence()
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .toList()
        if (nonBlankLines.isEmpty()) return null

        val expectedBaseName = expectedFileName
            ?.trim()
            ?.takeIf { it.isNotEmpty() }
            ?.let(::extractBasename)

        if (nonBlankLines.size == 1) {
            return parseSingleChecksumLine(nonBlankLines[0], expectedBaseName)
        }

        if (expectedBaseName == null) return null

        var matchedDigest: String? = null
        for (line in nonBlankLines) {
            val parsed = parseChecksumLineParts(line) ?: continue
            val lineFileName = parsed.second ?: continue
            if (lineFileName.equals(expectedBaseName, ignoreCase = true)) {
                if (matchedDigest != null) return null // Ambiguous duplicate entries
                matchedDigest = parsed.first
            }
        }
        return matchedDigest
    }

    fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return bytesToLowerHex(digest)
    }

    fun computeFileSha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(8 * 1024)
        file.inputStream().use { input ->
            while (true) {
                val read = input.read(buffer)
                if (read == -1) break
                if (read == 0) continue
                digest.update(buffer, 0, read)
            }
        }
        return bytesToLowerHex(digest.digest())
    }

    /**
     * Layer 2 — Constant-time SHA-256 hex digest comparison via [MessageDigest.isEqual].
     */
    fun verifySha256(actualHex: String, expectedHex: String): Boolean {
        val actual = actualHex.trim().lowercase(Locale.ROOT)
        val expected = expectedHex.trim().lowercase(Locale.ROOT)
        if (!isStrictSha256Hex(actual) || !isStrictSha256Hex(expected)) return false
        return MessageDigest.isEqual(
            actual.toByteArray(Charsets.US_ASCII),
            expected.toByteArray(Charsets.US_ASCII)
        )
    }

    /**
     * Layer 3 — Verifies downloaded APK identity, strict anti-downgrade versionCode, and pinned
     * release signing certificate across ALL signers.
     */
    fun verifyPackageIdentity(
        archivePackageName: String?,
        archiveVersionCode: Long,
        currentVersionCode: Long,
        signerCertSha256List: List<String>,
        trustedCertSha256: String = TRUSTED_RELEASE_CERT_SHA256
    ): PackageVerificationResult {
        val normalizedTrusted = normalizeCertSha256(trustedCertSha256)
            ?: return PackageVerificationResult.Invalid("Invalid pinned release certificate digest")

        if (archivePackageName != EXPECTED_APPLICATION_ID) {
            return PackageVerificationResult.Invalid(
                "Package ID mismatch: expected $EXPECTED_APPLICATION_ID, got ${archivePackageName ?: "<missing>"}"
            )
        }

        if (archiveVersionCode <= currentVersionCode) {
            return PackageVerificationResult.Invalid(
                "Update versionCode ($archiveVersionCode) must be greater than installed ($currentVersionCode)"
            )
        }

        if (signerCertSha256List.isEmpty()) {
            return PackageVerificationResult.Invalid("APK contains no signing certificates")
        }

        for (rawSigner in signerCertSha256List) {
            val normalizedSigner = normalizeCertSha256(rawSigner)
                ?: return PackageVerificationResult.Invalid("Malformed APK signing certificate digest")
            if (!verifySha256(normalizedSigner, normalizedTrusted)) {
                return PackageVerificationResult.Invalid(
                    "APK signing certificate does not match trusted PocketHID release key"
                )
            }
        }

        return PackageVerificationResult.Valid
    }

    /**
     * Tiny RFC 8259 recursive-descent JSON parser with zero external or Android dependencies.
     * Supports objects (`Map<String, Any?>`), arrays (`List<Any?>`), strings with escapes/`\uXXXX`,
     * numbers (`Long`/`Double`), booleans, and `null`. Returns `null` on invalid JSON.
     */
    internal fun parseJsonValue(input: String): Any? {
        return JsonParser(input).parseRoot()
    }

    private class JsonParser(private val input: String) {
        private val n = input.length
        private var i = 0

        fun parseRoot(): Any? {
            skipWs()
            val parsed = parseValue(0)
            if (parsed === JsonParseError) return null
            skipWs()
            return if (i == n) parsed else null
        }

        private fun skipWs() {
            while (i < n) {
                val c = input[i]
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                    i++
                } else {
                    break
                }
            }
        }

        private fun parseValue(depth: Int): Any? {
            if (i >= n) return JsonParseError
            return when (input[i]) {
                '{' -> parseObject(depth)
                '[' -> parseArray(depth)
                '"' -> parseString()
                't' -> {
                    if (input.startsWith("true", i)) {
                        i += 4
                        true
                    } else {
                        JsonParseError
                    }
                }
                'f' -> {
                    if (input.startsWith("false", i)) {
                        i += 5
                        false
                    } else {
                        JsonParseError
                    }
                }
                'n' -> {
                    if (input.startsWith("null", i)) {
                        i += 4
                        null
                    } else {
                        JsonParseError
                    }
                }
                '-', in '0'..'9' -> parseNumber()
                else -> JsonParseError
            }
        }

        private fun parseObject(depth: Int): Any {
            if (depth > MAX_JSON_DEPTH) return JsonParseError
            i++ // consume '{'
            skipWs()
            val map = LinkedHashMap<String, Any?>()
            if (i < n && input[i] == '}') {
                i++
                return map
            }
            while (i < n) {
                skipWs()
                val key = parseString()
                if (key === JsonParseError) return JsonParseError
                skipWs()
                if (i >= n || input[i] != ':') return JsonParseError
                i++
                skipWs()
                val value = parseValue(depth + 1)
                if (value === JsonParseError) return JsonParseError
                map[key as String] = value
                skipWs()
                if (i >= n) return JsonParseError
                when (input[i]) {
                    ',' -> i++
                    '}' -> {
                        i++
                        return map
                    }
                    else -> return JsonParseError
                }
            }
            return JsonParseError
        }

        private fun parseArray(depth: Int): Any {
            if (depth > MAX_JSON_DEPTH) return JsonParseError
            i++ // consume '['
            skipWs()
            val list = ArrayList<Any?>()
            if (i < n && input[i] == ']') {
                i++
                return list
            }
            while (i < n) {
                skipWs()
                val value = parseValue(depth + 1)
                if (value === JsonParseError) return JsonParseError
                list.add(value)
                skipWs()
                if (i >= n) return JsonParseError
                when (input[i]) {
                    ',' -> i++
                    ']' -> {
                        i++
                        return list
                    }
                    else -> return JsonParseError
                }
            }
            return JsonParseError
        }

        private fun parseString(): Any {
            if (i >= n || input[i] != '"') return JsonParseError
            i++
            val sb = StringBuilder()
            while (i < n) {
                val ch = input[i++]
                when {
                    ch == '"' -> return sb.toString()
                    ch == '\\' -> {
                        if (i >= n) return JsonParseError
                        when (input[i++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (i + 4 > n) return JsonParseError
                                val hex = input.substring(i, i + 4)
                                if (!hex.all(::isHexChar)) return JsonParseError
                                val codeUnit = hex.toIntOrNull(16) ?: return JsonParseError
                                sb.append(codeUnit.toChar())
                                i += 4
                            }
                            else -> return JsonParseError
                        }
                    }
                    ch.code < 0x20 -> return JsonParseError
                    else -> sb.append(ch)
                }
            }
            return JsonParseError
        }

        private fun parseNumber(): Any {
            val start = i
            if (input[i] == '-') {
                i++
                if (i >= n) return JsonParseError
            }
            when (input[i]) {
                '0' -> {
                    i++
                    if (i < n && input[i] in '0'..'9') return JsonParseError
                }
                in '1'..'9' -> {
                    while (i < n && input[i] in '0'..'9') i++
                }
                else -> return JsonParseError
            }
            var isFloat = false
            if (i < n && input[i] == '.') {
                isFloat = true
                i++
                if (i >= n || input[i] !in '0'..'9') return JsonParseError
                while (i < n && input[i] in '0'..'9') i++
            }
            if (i < n && (input[i] == 'e' || input[i] == 'E')) {
                isFloat = true
                i++
                if (i < n && (input[i] == '+' || input[i] == '-')) i++
                if (i >= n || input[i] !in '0'..'9') return JsonParseError
                while (i < n && input[i] in '0'..'9') i++
            }
            val token = input.substring(start, i)
            return if (isFloat) {
                token.toDoubleOrNull() ?: JsonParseError
            } else {
                token.toLongOrNull() ?: token.toDoubleOrNull() ?: JsonParseError
            }
        }
    }

    private data class ParsedAsset(
        val name: String,
        val downloadUrl: String,
        val sizeBytes: Long
    )

    private fun parseSingleChecksumLine(line: String, expectedBaseName: String?): String? {
        val (digest, fileName) = parseChecksumLineParts(line) ?: return null
        if (expectedBaseName != null && fileName != null && !fileName.equals(expectedBaseName, ignoreCase = true)) {
            return null
        }
        return digest
    }

    private fun parseChecksumLineParts(line: String): Pair<String, String?>? {
        val hexToken = line.takeWhile { !it.isWhitespace() }
        val normalizedHex = hexToken.lowercase(Locale.ROOT)
        if (!isStrictSha256Hex(normalizedHex)) return null

        val remainder = line.drop(hexToken.length).trim()
        if (remainder.isEmpty()) {
            return normalizedHex to null
        }
        val cleanedPath = if (remainder.startsWith('*')) {
            remainder.substring(1).trim()
        } else {
            remainder
        }
        if (cleanedPath.isEmpty()) return null
        val baseName = extractBasename(cleanedPath)
        if (baseName.isEmpty()) return null
        return normalizedHex to baseName
    }

    private fun extractBasename(path: String): String {
        return path.substringAfterLast('/').substringAfterLast('\\').trim()
    }

    private fun normalizeCertSha256(raw: String): String? {
        val cleaned = buildString(raw.length) {
            for (ch in raw) {
                if (ch != ':' && !ch.isWhitespace()) {
                    append(ch.lowercaseChar())
                }
            }
        }
        return if (isStrictSha256Hex(cleaned)) cleaned else null
    }

    private fun isStrictSha256Hex(value: String): Boolean {
        return value.length == 64 && value.all(::isHexChar)
    }

    private fun isHexChar(ch: Char): Boolean {
        return ch in '0'..'9' || ch in 'a'..'f' || ch in 'A'..'F'
    }

    private fun bytesToLowerHex(bytes: ByteArray): String {
        val hexChars = "0123456789abcdef"
        val out = CharArray(bytes.size * 2)
        for (idx in bytes.indices) {
            val v = bytes[idx].toInt() and 0xFF
            out[idx * 2] = hexChars[v ushr 4]
            out[idx * 2 + 1] = hexChars[v and 0x0F]
        }
        return String(out)
    }
}
