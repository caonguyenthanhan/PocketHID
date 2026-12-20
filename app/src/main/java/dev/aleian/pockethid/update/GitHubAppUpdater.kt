package dev.aleian.pockethid.update

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.DisposableHandle
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

sealed class UpdateUiState {
    data object Idle : UpdateUiState()
    data object Checking : UpdateUiState()
    data class UpToDate(val currentVersion: String) : UpdateUiState()
    data class Available(val release: ReleaseInfo) : UpdateUiState()
    data class Downloading(val release: ReleaseInfo, val progressPercent: Int) : UpdateUiState()
    data class Verifying(val release: ReleaseInfo) : UpdateUiState()
    data class ReadyToInstall(val release: ReleaseInfo, val apkFile: File) : UpdateUiState()
    data class Error(val reason: String, val release: ReleaseInfo? = null) : UpdateUiState()
}

/**
 * Reactive In-App GitHub Auto-Updater enforcing 3-layer fail-closed trust:
 * 1. Manual HTTPS redirect resolution against [AppUpdateContract.ALLOWED_UPDATE_HOSTS].
 * 2. Streaming SHA-256 verification against the release `.sha256` asset.
 * 3. Package ID, anti-downgrade `versionCode`, and pinned signing certificate check before install.
 */
object GitHubAppUpdater {

    private const val UPDATES_DIR_NAME = "updates"
    private const val TEMP_APK_NAME = "pending-update.apk.tmp"
    private const val FINAL_APK_NAME = "pockethid-update.apk"
    private const val USER_AGENT = "PocketHID-Android"
    private const val CONNECT_TIMEOUT_MS = 15_000
    private const val READ_TIMEOUT_MS = 30_000
    private const val DOWNLOAD_READ_TIMEOUT_MS = 60_000

    private val REDIRECT_STATUS_CODES = setOf(301, 302, 303, 307, 308)

    private val _state = MutableStateFlow<UpdateUiState>(UpdateUiState.Idle)
    val state: StateFlow<UpdateUiState> = _state.asStateFlow()

    private val _bannerDismissed = MutableStateFlow(false)
    val bannerDismissed: StateFlow<Boolean> = _bannerDismissed.asStateFlow()

    private val checkInProgress = AtomicBoolean(false)
    private val downloadInProgress = AtomicBoolean(false)

    @Volatile
    private var hasCheckedThisSession: Boolean = false

    @Volatile
    private var lastAnnouncedTag: String? = null

    fun dismissBanner() {
        _bannerDismissed.value = true
    }

    fun getInstalledVersionInfo(context: Context): Pair<String, Long> {
        val packageInfo = getPackageInfoCompat(context)
        val versionName = packageInfo.versionName?.trim().orEmpty().ifEmpty { "0.0.0" }
        val versionCode = packageInfo.longVersionCode
        return versionName to versionCode
    }

    fun cleanupOldApks(context: Context) {
        if (downloadInProgress.get()) return
        val updatesDir = File(context.cacheDir, UPDATES_DIR_NAME)
        if (!updatesDir.exists() || !updatesDir.isDirectory) return
        updatesDir.listFiles()?.forEach { file ->
            if (file.isFile && (file.name.endsWith(".apk") || file.name.endsWith(".tmp"))) {
                runCatching { file.delete() }
            }
        }
    }

    suspend fun checkForUpdate(context: Context, force: Boolean = false): UpdateUiState {
        val appContext = context.applicationContext
        if (downloadInProgress.get()) {
            return _state.value
        }
        if (!force && hasCheckedThisSession) {
            return _state.value
        }
        if (!checkInProgress.compareAndSet(false, true)) {
            return _state.value
        }

        val previousState = _state.value
        if (force || previousState is UpdateUiState.Idle || previousState is UpdateUiState.Error) {
            _state.value = UpdateUiState.Checking
        }

        return try {
            val (currentVersionName, _) = getInstalledVersionInfo(appContext)
            val currentSemVer = AppUpdateContract.parseInstalledSemVer(currentVersionName)
            if (currentSemVer == null) {
                val invalidState = if (force) {
                    UpdateUiState.Error("Unsupported installed version format: $currentVersionName")
                } else {
                    UpdateUiState.Idle
                }
                _state.value = invalidState
                return invalidState
            }

            val fetchResult = withContext(Dispatchers.IO) {
                fetchBytesWithStrictRedirects(
                    initialUrl = AppUpdateContract.LATEST_RELEASE_API_URL,
                    maxBytes = AppUpdateContract.MAX_API_JSON_BYTES,
                    accept = "application/vnd.github+json"
                )
            }

            hasCheckedThisSession = true

            val nextState = when (fetchResult) {
                HttpBytesResult.NotFound -> UpdateUiState.UpToDate(currentVersionName)
                is HttpBytesResult.Failure -> {
                    if (force) {
                        UpdateUiState.Error(fetchResult.reason)
                    } else {
                        UpdateUiState.Idle
                    }
                }
                is HttpBytesResult.Success -> {
                    val json = fetchResult.bytes.toString(Charsets.UTF_8)
                    var release = AppUpdateContract.parseLatestReleaseJson(json)
                    if (release == null) {
                        // Fallback when /releases/latest is a Desktop-only release without an APK asset.
                        val listResult = withContext(Dispatchers.IO) {
                            fetchBytesWithStrictRedirects(
                                initialUrl = AppUpdateContract.RELEASES_LIST_API_URL,
                                maxBytes = AppUpdateContract.MAX_API_JSON_BYTES,
                                accept = "application/vnd.github+json"
                            )
                        }
                        if (listResult is HttpBytesResult.Success) {
                            release = AppUpdateContract.parseLatestAndroidReleaseFromListJson(
                                listResult.bytes.toString(Charsets.UTF_8)
                            )
                        }
                    }
                    if (release == null) {
                        if (force) {
                            UpdateUiState.Error("Release metadata or SHA-256 asset is missing or untrusted")
                        } else {
                            UpdateUiState.Idle
                        }
                    } else if (release.version > currentSemVer) {
                        if (force || lastAnnouncedTag != release.tagName) {
                            _bannerDismissed.value = false
                            lastAnnouncedTag = release.tagName
                        }
                        UpdateUiState.Available(release)
                    } else {
                        UpdateUiState.UpToDate(currentVersionName)
                    }
                }
            }

            _state.value = nextState
            nextState
        } catch (e: CancellationException) {
            if (_state.value is UpdateUiState.Checking) {
                _state.value = previousState
            }
            throw e
        } catch (e: Exception) {
            val reason = e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName
            val failState = if (force) UpdateUiState.Error(reason) else UpdateUiState.Idle
            _state.value = failState
            failState
        } finally {
            checkInProgress.set(false)
        }
    }

    suspend fun downloadAndVerifyUpdate(context: Context, release: ReleaseInfo): UpdateUiState {
        val appContext = context.applicationContext
        if (!downloadInProgress.compareAndSet(false, true)) {
            return _state.value
        }

        val updatesDir = File(appContext.cacheDir, UPDATES_DIR_NAME)
        val tmpFile = File(updatesDir, TEMP_APK_NAME)
        val finalFile = File(updatesDir, FINAL_APK_NAME)

        return try {
            withContext(Dispatchers.IO) {
                if (!updatesDir.exists() && !updatesDir.mkdirs()) {
                    return@withContext emitError(release, "Unable to create update cache directory")
                }
                if (tmpFile.exists()) {
                    tmpFile.delete()
                }

                // Step 1: Download & parse expected SHA-256 digest with strict HTTPS redirect validation
                _state.value = UpdateUiState.Downloading(release, progressPercent = 0)
                val checksumFetch = fetchBytesWithStrictRedirects(
                    initialUrl = release.sha256DownloadUrl,
                    maxBytes = AppUpdateContract.MAX_CHECKSUM_BYTES,
                    accept = "text/plain, application/octet-stream, */*"
                )
                val expectedSha256 = when (checksumFetch) {
                    is HttpBytesResult.Success -> {
                        val content = checksumFetch.bytes.toString(Charsets.UTF_8)
                        AppUpdateContract.parseExpectedSha256(content, release.apkAssetName)
                            ?: return@withContext emitError(
                                release,
                                "Invalid or mismatched SHA-256 checksum file"
                            )
                    }
                    HttpBytesResult.NotFound -> {
                        return@withContext emitError(release, "Release SHA-256 checksum asset not found")
                    }
                    is HttpBytesResult.Failure -> {
                        return@withContext emitError(release, "Checksum download failed: ${checksumFetch.reason}")
                    }
                }

                // Step 2: Stream APK download with strict HTTPS redirect checks & byte limit
                val apkDownloadError = downloadFileWithStrictRedirects(
                    initialUrl = release.apkDownloadUrl,
                    targetFile = tmpFile,
                    maxBytes = AppUpdateContract.MAX_APK_BYTES,
                    expectedSizeHint = release.apkSizeBytes
                ) { percent ->
                    _state.value = UpdateUiState.Downloading(release, percent)
                }
                if (apkDownloadError != null) {
                    tmpFile.delete()
                    return@withContext emitError(release, apkDownloadError)
                }

                // Step 3: Layer 2 — Verify SHA-256 digest of downloaded APK
                _state.value = UpdateUiState.Verifying(release)
                currentCoroutineContext().ensureActive()
                val actualSha256 = AppUpdateContract.computeFileSha256(tmpFile)
                if (!AppUpdateContract.verifySha256(actualSha256, expectedSha256)) {
                    tmpFile.delete()
                    return@withContext emitError(
                        release,
                        "SHA-256 integrity verification failed"
                    )
                }

                // Step 4: Layer 3 — Verify Package ID, anti-downgrade versionCode, and pinned release cert
                currentCoroutineContext().ensureActive()
                val archiveInfo = getPackageArchiveInfoCompat(appContext, tmpFile.absolutePath)
                if (archiveInfo == null) {
                    tmpFile.delete()
                    return@withContext emitError(release, "Downloaded APK archive could not be verified")
                }

                val (currentVersionName, currentVersionCode) = getInstalledVersionInfo(appContext)
                if (archiveInfo.longVersionCode == currentVersionCode &&
                    archiveInfo.packageName == appContext.packageName
                ) {
                    tmpFile.delete()
                    val upToDate = UpdateUiState.UpToDate(currentVersionName)
                    _state.value = upToDate
                    return@withContext upToDate
                }
                val signerCertDigests = extractSignerCertSha256List(archiveInfo)
                val identityResult = AppUpdateContract.verifyPackageIdentity(
                    archivePackageName = archiveInfo.packageName,
                    archiveVersionCode = archiveInfo.longVersionCode,
                    currentVersionCode = currentVersionCode,
                    signerCertSha256List = signerCertDigests
                )
                if (identityResult is PackageVerificationResult.Invalid) {
                    tmpFile.delete()
                    return@withContext emitError(release, identityResult.reason)
                }

                // Step 5: Atomically promote verified APK to FileProvider-exposed path
                if (finalFile.exists()) {
                    finalFile.delete()
                }
                if (!tmpFile.renameTo(finalFile)) {
                    tmpFile.delete()
                    return@withContext emitError(release, "Unable to finalize verified update APK")
                }

                val ready = UpdateUiState.ReadyToInstall(release = release, apkFile = finalFile)
                _state.value = ready
                ready
            }
        } catch (e: CancellationException) {
            runCatching { tmpFile.delete() }
            _state.value = UpdateUiState.Available(release)
            throw e
        } catch (e: Exception) {
            runCatching { tmpFile.delete() }
            val reason = e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName
            emitError(release, reason)
        } finally {
            downloadInProgress.set(false)
        }
    }

    fun canRequestPackageInstalls(context: Context): Boolean {
        return context.packageManager.canRequestPackageInstalls()
    }

    fun createUnknownSourcesSettingsIntent(context: Context): Intent {
        return Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES).apply {
            data = Uri.parse("package:${context.packageName}")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    fun createInstallIntent(context: Context, apkFile: File): Intent {
        val apkUri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile
        )
        return Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(apkUri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    fun launchInstaller(context: Context, apkFile: File): Boolean {
        if (!apkFile.isFile) return false
        if (!canRequestPackageInstalls(context)) {
            runCatching { context.startActivity(createUnknownSourcesSettingsIntent(context)) }
            return false
        }
        return runCatching {
            context.startActivity(createInstallIntent(context, apkFile))
            true
        }.getOrDefault(false)
    }

    private fun emitError(release: ReleaseInfo?, reason: String): UpdateUiState.Error {
        val state = UpdateUiState.Error(reason = reason, release = release)
        _state.value = state
        return state
    }

    private sealed class HttpBytesResult {
        data class Success(val bytes: ByteArray) : HttpBytesResult()
        data object NotFound : HttpBytesResult()
        data class Failure(val reason: String) : HttpBytesResult()
    }

    private suspend fun fetchBytesWithStrictRedirects(
        initialUrl: String,
        maxBytes: Long,
        accept: String
    ): HttpBytesResult {
        if (!AppUpdateContract.isAllowedUpdateUrl(initialUrl)) {
            return HttpBytesResult.Failure("Blocked untrusted update URL")
        }

        var currentUrl = initialUrl
        var redirects = 0

        while (true) {
            currentCoroutineContext().ensureActive()
            var connection: HttpURLConnection? = null
            var cancelHandle: DisposableHandle? = null
            try {
                val conn = openStrictConnection(
                    urlString = currentUrl,
                    accept = accept,
                    readTimeoutMs = READ_TIMEOUT_MS
                )
                connection = conn
                cancelHandle = bindCancellationDisconnect(conn)

                val statusCode = conn.responseCode
                if (statusCode in REDIRECT_STATUS_CODES) {
                    val location = conn.getHeaderField("Location")
                    val nextUrl = AppUpdateContract.resolveAndValidateRedirect(currentUrl, location)
                        ?: return HttpBytesResult.Failure("Blocked untrusted redirect destination")
                    redirects++
                    if (redirects > AppUpdateContract.MAX_REDIRECT_HOPS) {
                        return HttpBytesResult.Failure("Exceeded maximum redirect hops")
                    }
                    currentUrl = nextUrl
                    continue
                }

                if (statusCode == HttpURLConnection.HTTP_NOT_FOUND) {
                    return HttpBytesResult.NotFound
                }
                if (statusCode != HttpURLConnection.HTTP_OK) {
                    return HttpBytesResult.Failure("HTTP $statusCode")
                }

                val declaredLength = conn.contentLengthLong
                if (declaredLength > maxBytes) {
                    return HttpBytesResult.Failure("Response exceeds maximum allowed size")
                }

                val out = ByteArrayOutputStream()
                val buffer = ByteArray(8 * 1024)
                var totalRead = 0L
                conn.inputStream.use { input ->
                    while (true) {
                        currentCoroutineContext().ensureActive()
                        val read = input.read(buffer)
                        if (read == -1) break
                        if (read == 0) continue
                        totalRead += read
                        if (totalRead > maxBytes) {
                            return HttpBytesResult.Failure("Response exceeds maximum allowed size")
                        }
                        out.write(buffer, 0, read)
                    }
                }
                return HttpBytesResult.Success(out.toByteArray())
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                currentCoroutineContext().ensureActive()
                val reason = e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName
                return HttpBytesResult.Failure(reason)
            } finally {
                cancelHandle?.dispose()
                runCatching { connection?.disconnect() }
            }
        }
    }

    private suspend fun downloadFileWithStrictRedirects(
        initialUrl: String,
        targetFile: File,
        maxBytes: Long,
        expectedSizeHint: Long,
        onProgress: (Int) -> Unit
    ): String? {
        if (!AppUpdateContract.isAllowedUpdateUrl(initialUrl)) {
            return "Blocked untrusted APK download URL"
        }

        var currentUrl = initialUrl
        var redirects = 0

        while (true) {
            currentCoroutineContext().ensureActive()
            var connection: HttpURLConnection? = null
            var cancelHandle: DisposableHandle? = null
            try {
                val conn = openStrictConnection(
                    urlString = currentUrl,
                    accept = "application/octet-stream, */*",
                    readTimeoutMs = DOWNLOAD_READ_TIMEOUT_MS
                )
                connection = conn
                cancelHandle = bindCancellationDisconnect(conn)

                val statusCode = conn.responseCode
                if (statusCode in REDIRECT_STATUS_CODES) {
                    val location = conn.getHeaderField("Location")
                    val nextUrl = AppUpdateContract.resolveAndValidateRedirect(currentUrl, location)
                        ?: return "Blocked untrusted APK redirect destination"
                    redirects++
                    if (redirects > AppUpdateContract.MAX_REDIRECT_HOPS) {
                        return "Exceeded maximum redirect hops during APK download"
                    }
                    currentUrl = nextUrl
                    continue
                }

                if (statusCode != HttpURLConnection.HTTP_OK) {
                    return "APK download failed (HTTP $statusCode)"
                }

                val declaredLength = conn.contentLengthLong
                if (declaredLength > maxBytes) {
                    return "APK exceeds maximum allowed size"
                }

                val totalExpected = when {
                    declaredLength > 0L -> declaredLength
                    expectedSizeHint > 0L -> expectedSizeHint
                    else -> -1L
                }

                var totalRead = 0L
                var lastPercent = -1
                val buffer = ByteArray(8 * 1024)
                conn.inputStream.use { input ->
                    FileOutputStream(targetFile).use { output ->
                        while (true) {
                            currentCoroutineContext().ensureActive()
                            val read = input.read(buffer)
                            if (read == -1) break
                            if (read == 0) continue
                            totalRead += read
                            if (totalRead > maxBytes) {
                                return "APK exceeds maximum allowed size"
                            }
                            output.write(buffer, 0, read)
                            if (totalExpected > 0L) {
                                val percent = ((totalRead * 100L) / totalExpected)
                                    .toInt()
                                    .coerceIn(0, 100)
                                if (percent != lastPercent) {
                                    lastPercent = percent
                                    onProgress(percent)
                                }
                            }
                        }
                        output.flush()
                    }
                }
                if (totalRead <= 0L) {
                    return "Downloaded APK file is empty"
                }
                if (lastPercent < 100) {
                    onProgress(100)
                }
                return null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                currentCoroutineContext().ensureActive()
                return e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName
            } finally {
                cancelHandle?.dispose()
                runCatching { connection?.disconnect() }
            }
        }
    }

    private fun openStrictConnection(
        urlString: String,
        accept: String,
        readTimeoutMs: Int
    ): HttpURLConnection {
        val url = URL(urlString)
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = CONNECT_TIMEOUT_MS
            readTimeout = readTimeoutMs
            instanceFollowRedirects = false
            useCaches = false
            setRequestProperty("User-Agent", USER_AGENT)
            setRequestProperty("Accept", accept)
            val host = runCatching { URI(urlString).host?.lowercase(Locale.ROOT) }.getOrNull()
            if (host == "api.github.com") {
                setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
            }
        }
        return conn
    }

    private suspend fun bindCancellationDisconnect(conn: HttpURLConnection): DisposableHandle? {
        val job = currentCoroutineContext()[Job]
        return job?.invokeOnCompletion { cause ->
            if (cause != null) {
                CoroutineScope(Dispatchers.IO).launch {
                    runCatching { conn.disconnect() }
                }
            }
        }
    }

    private fun getPackageInfoCompat(context: Context): PackageInfo {
        val pm = context.packageManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.getPackageInfo(context.packageName, PackageManager.PackageInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.getPackageInfo(context.packageName, 0)
        }
    }

    private fun getPackageArchiveInfoCompat(context: Context, apkPath: String): PackageInfo? {
        val pm = context.packageManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.getPackageArchiveInfo(
                apkPath,
                PackageManager.PackageInfoFlags.of(PackageManager.GET_SIGNING_CERTIFICATES.toLong())
            )
        } else {
            @Suppress("DEPRECATION")
            pm.getPackageArchiveInfo(apkPath, PackageManager.GET_SIGNING_CERTIFICATES)
        }
    }

    private fun extractSignerCertSha256List(packageInfo: PackageInfo): List<String> {
        val signingInfo = packageInfo.signingInfo ?: return emptyList()
        val signatures = if (signingInfo.hasMultipleSigners()) {
            signingInfo.apkContentsSigners
        } else {
            signingInfo.apkContentsSigners?.takeIf { it.isNotEmpty() }
                ?: signingInfo.signingCertificateHistory
        } ?: return emptyList()

        return signatures.map { sig -> AppUpdateContract.sha256Hex(sig.toByteArray()) }
    }
}
