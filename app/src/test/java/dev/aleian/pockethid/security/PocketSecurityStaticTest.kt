package dev.aleian.pockethid.security

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Document
import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Static JVM security, manifest hardening, signing gate, and reliability contract tests.
 */
class PocketSecurityStaticTest {

    private val androidNamespace = "http://schemas.android.com/apk/res/android"

    private fun findAppDir(): File {
        var current: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        while (current != null) {
            if (File(current, "src/main/AndroidManifest.xml").isFile) {
                return current
            }
            val appSubdir = File(current, "app")
            if (File(appSubdir, "src/main/AndroidManifest.xml").isFile) {
                return appSubdir
            }
            current = current.parentFile
        }
        error("Unable to locate PocketHID app module directory from user.dir=${System.getProperty("user.dir")}")
    }

    private fun parseXml(file: File): Document {
        assertTrue("Expected XML file to exist: ${file.path}", file.isFile)
        val factory = DocumentBuilderFactory.newInstance().apply {
            isNamespaceAware = true
        }
        return factory.newDocumentBuilder().parse(file)
    }

    private fun Element.androidAttr(localName: String): String {
        return getAttributeNS(androidNamespace, localName)
            .ifEmpty { getAttribute("android:$localName") }
    }

    private fun stripKotlinComments(source: String): String {
        val out = StringBuilder(source.length)
        var i = 0
        val n = source.length
        while (i < n) {
            val c = source[i]
            val next = if (i + 1 < n) source[i + 1] else '\u0000'
            when {
                c == '"' && i + 2 < n && source[i + 1] == '"' && source[i + 2] == '"' -> {
                    out.append("\"\"\"")
                    i += 3
                    while (i < n) {
                        if (source[i] == '"' && i + 2 < n && source[i + 1] == '"' && source[i + 2] == '"') {
                            while (i + 3 < n && source[i + 3] == '"') {
                                out.append(source[i])
                                i++
                            }
                            out.append("\"\"\"")
                            i += 3
                            break
                        }
                        out.append(source[i])
                        i++
                    }
                }
                c == '"' -> {
                    out.append(c)
                    i++
                    while (i < n) {
                        val ch = source[i]
                        out.append(ch)
                        i++
                        if (ch == '\\' && i < n) {
                            out.append(source[i])
                            i++
                        } else if (ch == '"') {
                            break
                        }
                    }
                }
                c == '/' && next == '/' -> {
                    i += 2
                    while (i < n && source[i] != '\n') {
                        i++
                    }
                }
                c == '/' && next == '*' -> {
                    var depth = 1
                    i += 2
                    while (i < n && depth > 0) {
                        if (source[i] == '/' && i + 1 < n && source[i + 1] == '*') {
                            depth++
                            i += 2
                        } else if (source[i] == '*' && i + 1 < n && source[i + 1] == '/') {
                            depth--
                            i += 2
                        } else {
                            if (source[i] == '\n') out.append('\n')
                            i++
                        }
                    }
                }
                else -> {
                    out.append(c)
                    i++
                }
            }
        }
        return out.toString()
    }

    @Test
    fun manifestAllowsOnlyApprovedPermissions() {
        val manifest = parseXml(File(findAppDir(), "src/main/AndroidManifest.xml"))

        val sdk23Nodes = manifest.getElementsByTagName("uses-permission-sdk-23")
        assertEquals(
            "AndroidManifest.xml must not declare undeclared uses-permission-sdk-23 entries",
            0,
            sdk23Nodes.length
        )

        val nodes = manifest.getElementsByTagName("uses-permission")
        val declaredPermissions = mutableSetOf<String>()
        for (i in 0 until nodes.length) {
            val element = nodes.item(i) as Element
            val name = element.androidAttr("name")
            assertTrue("Empty android:name on <uses-permission>", name.isNotBlank())
            declaredPermissions.add(name)
        }

        val approvedPermissions = setOf(
            "android.permission.BLUETOOTH",
            "android.permission.BLUETOOTH_ADMIN",
            "android.permission.BLUETOOTH_CONNECT",
            "android.permission.BLUETOOTH_ADVERTISE",
            "android.permission.FOREGROUND_SERVICE",
            "android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE",
            "android.permission.FOREGROUND_SERVICE_MICROPHONE",
            "android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
            "android.permission.POST_NOTIFICATIONS",
            "android.permission.VIBRATE",
            "android.permission.RECORD_AUDIO",
            "android.permission.WAKE_LOCK",
            "android.permission.INTERNET",
            "android.permission.REQUEST_INSTALL_PACKAGES",
            "android.permission.CAMERA"
        )

        val forbiddenPermissions = setOf(
            "android.permission.QUERY_ALL_PACKAGES",
            "android.permission.BIND_ACCESSIBILITY_SERVICE",
            "android.permission.READ_CONTACTS",
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.READ_EXTERNAL_STORAGE"
        )

        for (forbidden in forbiddenPermissions) {
            assertFalse(
                "Forbidden permission must not be present in AndroidManifest.xml: $forbidden",
                declaredPermissions.contains(forbidden)
            )
        }

        assertEquals(
            "AndroidManifest.xml <uses-permission> entries must exactly match the approved allowlist",
            approvedPermissions,
            declaredPermissions
        )
    }

    @Test
    fun manifestHardeningContracts() {
        val manifest = parseXml(File(findAppDir(), "src/main/AndroidManifest.xml"))

        val applications = manifest.getElementsByTagName("application")
        assertEquals("Expected exactly one <application> tag", 1, applications.length)
        val application = applications.item(0) as Element
        assertEquals(
            "android:allowBackup must be explicitly false",
            "false",
            application.androidAttr("allowBackup")
        )

        val services = manifest.getElementsByTagName("service")
        var hidService: Element? = null
        for (i in 0 until services.length) {
            val service = services.item(i) as Element
            val name = service.androidAttr("name")
            if (name == ".service.HidDeviceService" || name.endsWith(".HidDeviceService")) {
                hidService = service
                break
            }
        }

        assertNotNull("HidDeviceService must be declared in AndroidManifest.xml", hidService)
        val resolvedService = hidService!!
        assertEquals(
            "HidDeviceService must set android:exported=\"false\"",
            "false",
            resolvedService.androidAttr("exported")
        )
        assertEquals(
            "HidDeviceService must declare android:foregroundServiceType=\"connectedDevice|microphone\"",
            "connectedDevice|microphone",
            resolvedService.androidAttr("foregroundServiceType")
        )
    }

    @Test
    fun backupRulesExcludeSharedPrefsAndDatastore() {
        val appDir = findAppDir()

        val backupDoc = parseXml(File(appDir, "src/main/res/xml/backup_rules.xml"))
        val backupExcludes = extractExcludes(backupDoc.documentElement)
        assertTrue(
            "backup_rules.xml must exclude sharedpref domain (found: $backupExcludes)",
            backupExcludes.any { (domain, _) -> domain == "sharedpref" }
        )
        assertTrue(
            "backup_rules.xml must exclude datastore (found: $backupExcludes)",
            backupExcludes.any { (_, path) -> path.contains("datastore") }
        )
        assertTrue(
            "backup_rules.xml must exclude pockethid_usage_stats.json (found: $backupExcludes)",
            backupExcludes.any { (_, path) -> path.contains("pockethid_usage_stats.json") }
        )

        val extractionDoc = parseXml(File(appDir, "src/main/res/xml/data_extraction_rules.xml"))
        val requiredSections = listOf("cloud-backup", "device-transfer")
        for (sectionName in requiredSections) {
            val sectionNodes = extractionDoc.getElementsByTagName(sectionName)
            assertEquals(
                "data_extraction_rules.xml must declare <$sectionName>",
                1,
                sectionNodes.length
            )
            val sectionElement = sectionNodes.item(0) as Element
            val excludes = extractExcludes(sectionElement)
            assertTrue(
                "data_extraction_rules.xml <$sectionName> must exclude sharedpref (found: $excludes)",
                excludes.any { (domain, _) -> domain == "sharedpref" }
            )
            assertTrue(
                "data_extraction_rules.xml <$sectionName> must exclude datastore (found: $excludes)",
                excludes.any { (_, path) -> path.contains("datastore") }
            )
            assertTrue(
                "data_extraction_rules.xml <$sectionName> must exclude pockethid_usage_stats.json (found: $excludes)",
                excludes.any { (_, path) -> path.contains("pockethid_usage_stats.json") }
            )
        }
    }

    private fun extractExcludes(parent: Element): List<Pair<String, String>> {
        val nodes = parent.getElementsByTagName("exclude")
        val excludes = mutableListOf<Pair<String, String>>()
        for (i in 0 until nodes.length) {
            val el = nodes.item(i) as Element
            excludes.add(el.getAttribute("domain") to el.getAttribute("path"))
        }
        return excludes
    }

    @Test
    fun releaseBuildHasFailClosedSigningGate() {
        val buildGradleFile = File(findAppDir(), "build.gradle.kts")
        assertTrue("Expected app/build.gradle.kts to exist", buildGradleFile.isFile)
        val code = stripKotlinComments(buildGradleFile.readText())

        assertTrue(
            "app/build.gradle.kts must define signingConfigs",
            code.contains("signingConfigs")
        )
        assertTrue(
            "app/build.gradle.kts must resolve POCKETHID_RELEASE_STORE_FILE",
            code.contains("POCKETHID_RELEASE_STORE_FILE")
        )
        assertTrue(
            "app/build.gradle.kts must fail closed with GradleException when release signing is missing",
            code.contains("GradleException") && Regex("""throw\s+GradleException\s*\(""").containsMatchIn(code)
        )
    }

    @Test
    fun feedbackTestsContainNoThreadSleep() {
        val appDir = findAppDir()
        val testDirs = listOf(
            File(appDir, "src/test/java/dev/aleian/pockethid/haptic"),
            File(appDir, "src/test/java/dev/aleian/pockethid/audio")
        )
        val sleepRegex = Regex("""Thread\s*\.\s*sleep\s*\(""")
        val violations = mutableListOf<String>()

        for (dir in testDirs) {
            assertTrue("Expected test directory to exist: ${dir.path}", dir.isDirectory)
            val ktFiles = dir.walkTopDown().filter { it.isFile && it.extension == "kt" }.toList()
            assertTrue("Expected at least one Kotlin test file in ${dir.path}", ktFiles.isNotEmpty())
            for (file in ktFiles) {
                val code = stripKotlinComments(file.readText())
                sleepRegex.findAll(code).forEach { match ->
                    val line = code.substring(0, match.range.first).count { it == '\n' } + 1
                    violations.add("${file.name}:$line")
                }
            }
        }

        assertTrue(
            "Feedback unit tests must not use Thread.sleep (found: ${violations.joinToString(", ")})",
            violations.isEmpty()
        )
    }

    @Test
    fun timingSensitiveClassesUseMonotonicClock() {
        val srcRoot = File(findAppDir(), "src/main/java/dev/aleian/pockethid")
        val timingSensitiveFiles = listOf(
            "power/ScreenWakeManager.kt",
            "mapping/FastScrollController.kt",
            "mapping/GestureInterpreter.kt",
            "ui/components/PresenterSafeExitButton.kt",
            "ui/components/PocketImeInputView.kt",
            "ui/screens/OneHandScreen.kt",
            "ui/screens/KeyboardScreen.kt",
            "ui/screens/LandscapeDeckScreen.kt",
            "ui/screens/MouseScreen.kt"
        )
        val wallClockRegex = Regex("""System\s*\.\s*currentTimeMillis\s*\(""")
        val violations = mutableListOf<String>()

        for (relativePath in timingSensitiveFiles) {
            val file = File(srcRoot, relativePath)
            assertTrue("Expected timing-sensitive file to exist: ${file.path}", file.isFile)
            val code = stripKotlinComments(file.readText())
            wallClockRegex.findAll(code).forEach { match ->
                val line = code.substring(0, match.range.first).count { it == '\n' } + 1
                violations.add("$relativePath:$line")
            }
        }

        assertTrue(
            "Timing-sensitive classes must use SystemMonotonicClock instead of System.currentTimeMillis() " +
                "(violations: ${violations.joinToString(", ")})",
            violations.isEmpty()
        )
    }

    @Test
    fun hidServiceDoesNotUseStartStickyOrHardcodedNotificationStrings() {
        val hidServiceFile = File(findAppDir(), "src/main/java/dev/aleian/pockethid/service/HidDeviceService.kt")
        assertTrue("Expected HidDeviceService.kt to exist", hidServiceFile.isFile)
        val code = stripKotlinComments(hidServiceFile.readText())

        assertTrue(
            "HidDeviceService must return START_NOT_STICKY",
            Regex("""\bSTART_NOT_STICKY\b""").containsMatchIn(code)
        )
        assertFalse(
            "HidDeviceService must not use START_STICKY",
            Regex("""\bSTART_STICKY\b""").containsMatchIn(code)
        )
        assertTrue(
            "HidDeviceService must use centralized PocketStrings.notif* helpers",
            code.contains("PocketStrings.notif")
        )
        assertFalse(
            "HidDeviceService must not contain hardcoded \"Initializing PocketHID...\"",
            code.contains("Initializing PocketHID...")
        )
        assertFalse(
            "HidDeviceService must not contain hardcoded \"Ready for Bluetooth connection\"",
            code.contains("Ready for Bluetooth connection")
        )
        assertTrue(
            "HidDeviceService must dynamically check RECORD_AUDIO before passing FOREGROUND_SERVICE_TYPE_MICROPHONE",
            code.contains("RECORD_AUDIO") &&
                code.contains("FOREGROUND_SERVICE_TYPE_MICROPHONE") &&
                code.contains("resolveForegroundServiceType")
        )
        assertFalse(
            "HidDeviceService must not use System.currentTimeMillis()",
            Regex("""System\s*\.\s*currentTimeMillis\s*\(""").containsMatchIn(code)
        )
    }

    @Test
    fun desktopLanBridgeEnforcesLocalHostBoundaryAndNoRedirects() {
        val bridgeFile = File(findAppDir(), "src/main/java/dev/aleian/pockethid/bridge/DesktopLanBridgeClient.kt")
        assertTrue("Expected DesktopLanBridgeClient.kt to exist", bridgeFile.isFile)
        val code = stripKotlinComments(bridgeFile.readText())

        assertTrue(
            "DesktopLanBridgeClient must disable automatic HTTP redirects",
            code.contains("instanceFollowRedirects = false")
        )
        assertTrue(
            "DesktopLanBridgeClient must gate outbound requests through isAllowedLocalHost/normalizeAllowedHost",
            code.contains("isAllowedLocalHost") && code.contains("normalizeAllowedHost")
        )
    }

    @Test
    fun inAppUpdaterEnforcesThreeLayerTrustAndScopedFileProvider() {
        val appDir = findAppDir()

        // 1. Verify FileProvider declaration in AndroidManifest.xml is non-exported and scoped
        val manifest = parseXml(File(appDir, "src/main/AndroidManifest.xml"))
        val providers = manifest.getElementsByTagName("provider")
        var fileProvider: Element? = null
        for (i in 0 until providers.length) {
            val provider = providers.item(i) as Element
            if (provider.androidAttr("name") == "androidx.core.content.FileProvider") {
                fileProvider = provider
                break
            }
        }
        assertNotNull("FileProvider must be declared in AndroidManifest.xml", fileProvider)
        val resolvedProvider = fileProvider!!
        assertEquals(
            "FileProvider must set android:exported=\"false\"",
            "false",
            resolvedProvider.androidAttr("exported")
        )
        assertEquals(
            "FileProvider must set android:grantUriPermissions=\"true\"",
            "true",
            resolvedProvider.androidAttr("grantUriPermissions")
        )
        assertEquals(
            "FileProvider must scope authority to \${applicationId}.fileprovider",
            "\${applicationId}.fileprovider",
            resolvedProvider.androidAttr("authorities")
        )

        val metaNodes = resolvedProvider.getElementsByTagName("meta-data")
        var hasFilePathsMeta = false
        for (i in 0 until metaNodes.length) {
            val meta = metaNodes.item(i) as Element
            if (meta.androidAttr("name") == "android.support.FILE_PROVIDER_PATHS" &&
                meta.androidAttr("resource") == "@xml/file_paths"
            ) {
                hasFilePathsMeta = true
                break
            }
        }
        assertTrue(
            "FileProvider must reference @xml/file_paths via android.support.FILE_PROVIDER_PATHS",
            hasFilePathsMeta
        )

        // 2. Verify file_paths.xml exposes ONLY cache-path updates/
        val filePathsDoc = parseXml(File(appDir, "src/main/res/xml/file_paths.xml"))
        val rootChildren = filePathsDoc.documentElement.childNodes
        val pathElements = mutableListOf<Element>()
        for (i in 0 until rootChildren.length) {
            val child = rootChildren.item(i)
            if (child.nodeType == Node.ELEMENT_NODE) {
                pathElements.add(child as Element)
            }
        }
        assertEquals(
            "file_paths.xml must expose exactly one scoped path entry",
            1,
            pathElements.size
        )
        assertEquals(
            "file_paths.xml must use <cache-path>",
            "cache-path",
            pathElements[0].tagName
        )
        assertEquals(
            "file_paths.xml must expose ONLY updates/",
            "updates/",
            pathElements[0].getAttribute("path")
        )

        // 3. Verify GitHubAppUpdater enforces all 3 security layers
        val updaterFile = File(appDir, "src/main/java/dev/aleian/pockethid/update/GitHubAppUpdater.kt")
        assertTrue("Expected GitHubAppUpdater.kt to exist", updaterFile.isFile)
        val updaterCode = stripKotlinComments(updaterFile.readText())
        assertTrue(
            "GitHubAppUpdater must disable automatic HTTP redirects",
            updaterCode.contains("instanceFollowRedirects = false")
        )
        assertTrue(
            "GitHubAppUpdater must validate every redirect with resolveAndValidateRedirect",
            updaterCode.contains("resolveAndValidateRedirect")
        )
        assertTrue(
            "GitHubAppUpdater must verify downloaded APK SHA-256 via verifySha256",
            updaterCode.contains("verifySha256")
        )
        assertTrue(
            "GitHubAppUpdater must verify package identity and signing cert via verifyPackageIdentity",
            updaterCode.contains("verifyPackageIdentity")
        )

        // 4. Verify AppUpdateContract pins the exact release signing certificate SHA-256
        val contractFile = File(appDir, "src/main/java/dev/aleian/pockethid/update/AppUpdateContract.kt")
        assertTrue("Expected AppUpdateContract.kt to exist", contractFile.isFile)
        val contractCode = stripKotlinComments(contractFile.readText())
        val pinnedCertRegex = Regex(
            """TRUSTED_RELEASE_CERT_SHA256\s*=\s*"21b4dd3c2919b844a5eb5c5de8c0d2a39ae9bec5b6042cabaf722e82d32961a9""""
        )
        assertTrue(
            "AppUpdateContract must pin TRUSTED_RELEASE_CERT_SHA256 to the official release certificate",
            pinnedCertRegex.containsMatchIn(contractCode)
        )
    }

    @Test
    fun qrPairingEnforcesLocalHostAndSchemeBoundaries() {
        val appDir = findAppDir()
        val qrPairingFile = File(appDir, "src/main/java/dev/aleian/pockethid/bridge/DesktopQrPairing.kt")
        assertTrue("Expected DesktopQrPairing.kt to exist", qrPairingFile.isFile)
        val code = stripKotlinComments(qrPairingFile.readText())

        assertTrue(
            "DesktopQrPairing.kt must enforce the pockethid URI scheme",
            code.contains("\"pockethid\"")
        )
        assertTrue(
            "DesktopQrPairing.kt must enforce the pair URI host",
            code.contains("\"pair\"")
        )
        assertTrue(
            "DesktopQrPairing.kt must validate LAN hosts via DesktopLanBridgeClient.normalizeAllowedHost and isAllowedLocalHost",
            code.contains("DesktopLanBridgeClient.normalizeAllowedHost") &&
                code.contains("DesktopLanBridgeClient.isAllowedLocalHost")
        )
        assertFalse(
            "DesktopQrPairing.kt must not depend on android.net.Uri so JVM unit tests run without Robolectric",
            code.contains("android.net.Uri")
        )

        // Verify AndroidManifest.xml declares singleTop and pockethid://pair deep link on MainActivity
        val manifest = parseXml(File(appDir, "src/main/AndroidManifest.xml"))
        val activities = manifest.getElementsByTagName("activity")
        var mainActivity: Element? = null
        for (i in 0 until activities.length) {
            val activity = activities.item(i) as Element
            val name = activity.androidAttr("name")
            if (name == ".MainActivity" || name.endsWith(".MainActivity")) {
                mainActivity = activity
                break
            }
        }
        assertNotNull("MainActivity must be declared in AndroidManifest.xml", mainActivity)
        val resolvedActivity = mainActivity!!
        assertEquals(
            "MainActivity must set android:launchMode=\"singleTop\" for QR deep links",
            "singleTop",
            resolvedActivity.androidAttr("launchMode")
        )

        val filters = resolvedActivity.getElementsByTagName("intent-filter")
        var hasPairingFilter = false
        for (i in 0 until filters.length) {
            val filter = filters.item(i) as Element
            val actions = filter.getElementsByTagName("action")
            val hasViewAction = (0 until actions.length).any { idx ->
                (actions.item(idx) as Element).androidAttr("name") == "android.intent.action.VIEW"
            }
            val dataNodes = filter.getElementsByTagName("data")
            val hasPairSchemeAndHost = (0 until dataNodes.length).any { idx ->
                val dataEl = dataNodes.item(idx) as Element
                dataEl.androidAttr("scheme") == "pockethid" && dataEl.androidAttr("host") == "pair"
            }
            if (hasViewAction && hasPairSchemeAndHost) {
                hasPairingFilter = true
                break
            }
        }
        assertTrue(
            "MainActivity must declare an ACTION_VIEW intent-filter for pockethid://pair",
            hasPairingFilter
        )
    }
}
