package dev.aleian.pockethid.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Static JVM UI accessibility, Android 9 (API 28) compatibility, and scroll hierarchy contract tests.
 */
class PocketUiContractTest {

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

    private fun findMatches(root: File, file: File, code: String, regex: Regex): List<String> {
        val relative = file.relativeTo(root).path.replace('\\', '/')
        return regex.findAll(code).map { match ->
            val line = code.substring(0, match.range.first).count { it == '\n' } + 1
            "$relative:$line (${match.value.trim()})"
        }.toList()
    }

    @Test
    fun allClickableControlsUsePocketClickableWrapper() {
        val uiDir = File(findAppDir(), "src/main/java/dev/aleian/pockethid/ui")
        assertTrue("Expected ui directory to exist: ${uiDir.path}", uiDir.isDirectory)

        val ktFiles = uiDir.walkTopDown()
            .filter { it.isFile && it.extension == "kt" && it.name != "PocketClickable.kt" }
            .toList()
        assertTrue("Expected UI Kotlin files to scan", ktFiles.size >= 10)

        val rawClickableRegex = Regex("""\.clickable\s*[({]""")
        val violations = mutableListOf<String>()

        for (file in ktFiles) {
            val code = stripKotlinComments(file.readText())
            violations.addAll(findMatches(uiDir, file, code, rawClickableRegex))
        }

        assertTrue(
            "All UI controls must use .pocketClickable(...) instead of raw .clickable " +
                "(found ${violations.size} violation(s): ${violations.joinToString(", ")})",
            violations.isEmpty()
        )
    }

    @Test
    fun noWindowInsetsIsImeVisibleForAndroid9Safety() {
        val srcRoot = File(findAppDir(), "src/main/java")
        assertTrue("Expected main source root to exist: ${srcRoot.path}", srcRoot.isDirectory)

        val ktFiles = srcRoot.walkTopDown().filter { it.isFile && it.extension == "kt" }.toList()
        assertTrue("Expected Kotlin source files to scan", ktFiles.isNotEmpty())

        val imeVisibleRegex = Regex("""\bisImeVisible\b""")
        val violations = mutableListOf<String>()

        for (file in ktFiles) {
            val code = stripKotlinComments(file.readText())
            violations.addAll(findMatches(srcRoot, file, code, imeVisibleRegex))
        }

        assertTrue(
            "WindowInsets.isImeVisible must not be used (Android 9 / API 28 safety invariant; " +
                "violations: ${violations.joinToString(", ")})",
            violations.isEmpty()
        )
    }

    @Test
    fun verticalScrollFilesHaveNoNestedVerticalScroll() {
        val appDir = findAppDir()
        val srcRoot = File(appDir, "src/main/java")
        assertTrue("Expected main source root to exist: ${srcRoot.path}", srcRoot.isDirectory)

        val verticalScrollRegex = Regex("""\.verticalScroll\s*\(""")
        val ktFiles = srcRoot.walkTopDown().filter { it.isFile && it.extension == "kt" }.toList()
        assertTrue("Expected Kotlin source files to scan", ktFiles.isNotEmpty())

        val nestedViolations = mutableListOf<String>()
        for (file in ktFiles) {
            val code = stripKotlinComments(file.readText())
            val count = verticalScrollRegex.findAll(code).count()
            if (count > 1) {
                val relative = file.relativeTo(srcRoot).path.replace('\\', '/')
                nestedViolations.add("$relative ($count verticalScroll declarations)")
            }
        }

        assertTrue(
            "No single file may declare more than one .verticalScroll(...) container " +
                "(violations: ${nestedViolations.joinToString(", ")})",
            nestedViolations.isEmpty()
        )

        val mainScreenFile = File(appDir, "src/main/java/dev/aleian/pockethid/ui/screens/MainScreen.kt")
        assertTrue("Expected MainScreen.kt to exist", mainScreenFile.isFile)
        val mainScreenCode = stripKotlinComments(mainScreenFile.readText())
        assertFalse(
            "MainScreen.kt must not attach .verticalScroll(...) to its root scaffold container",
            verticalScrollRegex.containsMatchIn(mainScreenCode)
        )
    }

    @Test
    fun settingsInteractiveButtonsEnforceMinTouchTarget() {
        val screensDir = File(findAppDir(), "src/main/java/dev/aleian/pockethid/ui/screens")
        val settingsFiles = listOf(
            File(screensDir, "SettingsScreen.kt"),
            File(screensDir, "SettingsSections.kt")
        )

        val pocketClickableRegex = Regex("""\.pocketClickable\s*\(""")
        val rawClickableRegex = Regex("""\.clickable\s*[({]""")
        val optOutRegex = Regex("""enforceMinTouchTarget\s*=\s*false""")

        for (file in settingsFiles) {
            assertTrue("Expected settings file to exist: ${file.path}", file.isFile)
            val code = stripKotlinComments(file.readText())

            assertTrue(
                "${file.name} must use .pocketClickable(...) for interactive controls",
                pocketClickableRegex.containsMatchIn(code)
            )
            assertFalse(
                "${file.name} must not use raw .clickable",
                rawClickableRegex.containsMatchIn(code)
            )
            assertFalse(
                "${file.name} must not opt out of 48dp touch targets via enforceMinTouchTarget = false",
                optOutRegex.containsMatchIn(code)
            )
        }
    }
}
