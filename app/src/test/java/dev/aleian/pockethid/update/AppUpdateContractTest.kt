package dev.aleian.pockethid.update

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class AppUpdateContractTest {

    private val sampleValidSha256 =
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    private val sampleEmptySha256 =
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    // --- Layer 1: HTTPS Allowlist & Redirect Validator ---

    @Test
    fun `isAllowedUpdateUrl permits all allowlisted GitHub HTTPS hosts`() {
        val validUrls = listOf(
            AppUpdateContract.LATEST_RELEASE_API_URL,
            "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/app-android-release.apk",
            "https://github.com:443/caonguyenthanhan/PocketHID/releases/tag/v1.3.0",
            "https://OBJECTS.GITHUBUSERCONTENT.COM/github-production-release-asset-2e65be/123?X-Amz-Signature=abc",
            "https://release-assets.githubusercontent.com/github-production-release-asset/foo.apk?sig=1&exp=2",
            "https://github-releases.githubusercontent.com/12345/app.apk.sha256"
        )
        for (url in validUrls) {
            assertTrue("Expected URL to be allowed: $url", AppUpdateContract.isAllowedUpdateUrl(url))
        }
    }

    @Test
    fun `isAllowedUpdateUrl rejects http, untrusted hosts, userinfo, non-443 ports, and control chars`() {
        val rejectedUrls = listOf(
            "",
            "http://api.github.com/repos/caonguyenthanhan/PocketHID/releases/latest",
            "http://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/app.apk",
            "https://evil.com/pockethid.apk",
            "https://github.com.evil.com/pockethid.apk",
            "https://notgithub.com/pockethid.apk",
            "https://github.com@evil.com/pockethid.apk",
            "https://user:pass@github.com/pockethid.apk",
            "https://github.com:8443/pockethid.apk",
            "https://api.github.com:80/repos/caonguyenthanhan/PocketHID/releases/latest",
            "https://github.com/path with spaces.apk",
            " https://github.com/caonguyenthanhan/PocketHID",
            "https://github.com/a\r\nb",
            "https://github.com\\evil.com/a.apk",
            "file:///etc/passwd"
        )
        for (url in rejectedUrls) {
            assertFalse("Expected URL to be rejected: $url", AppUpdateContract.isAllowedUpdateUrl(url))
        }
    }

    @Test
    fun `resolveAndValidateRedirect resolves safe relative and cross-host GitHub redirects and blocks evil targets`() {
        val baseDownloadUrl =
            "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk"

        val relativeResolved = AppUpdateContract.resolveAndValidateRedirect(
            baseDownloadUrl,
            "/caonguyenthanhan/PocketHID/releases/download/v1.3.1/pockethid-v1.3.1-android-release.apk"
        )
        assertEquals(
            "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.1/pockethid-v1.3.1-android-release.apk",
            relativeResolved
        )

        val cdnRedirect = "https://objects.githubusercontent.com/github-production-release-asset/42?token=xyz"
        assertEquals(
            cdnRedirect,
            AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, cdnRedirect)
        )

        val protocolRelativeCdn = "//release-assets.githubusercontent.com/asset/123?sig=ok"
        assertEquals(
            "https://release-assets.githubusercontent.com/asset/123?sig=ok",
            AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, protocolRelativeCdn)
        )

        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, "https://evil.com/malware.apk"))
        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, "//evil.com/malware.apk"))
        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, "http://objects.githubusercontent.com/a.apk"))
        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, "https://github.com@evil.com/a.apk"))
        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, null))
        assertNull(AppUpdateContract.resolveAndValidateRedirect(baseDownloadUrl, ""))
        assertNull(AppUpdateContract.resolveAndValidateRedirect("https://evil.com/start", "/relative"))
    }

    // --- SemVer Parsing & Ordering ---

    @Test
    fun `parseSemVer accepts stable versions and compares numerically`() {
        assertEquals(SemVer(1, 3, 0), AppUpdateContract.parseSemVer("v1.3.0"))
        assertEquals(SemVer(1, 3, 0), AppUpdateContract.parseSemVer("V1.3.0"))
        assertEquals(SemVer(1, 2, 10), AppUpdateContract.parseSemVer("1.2.10"))
        assertEquals(SemVer(0, 0, 1), AppUpdateContract.parseSemVer(" 0.0.1 "))

        val v129 = AppUpdateContract.parseSemVer("1.2.9")!!
        val v1210 = AppUpdateContract.parseSemVer("1.2.10")!!
        val v200 = AppUpdateContract.parseSemVer("v2.0.0")!!

        assertTrue(v1210 > v129)
        assertTrue(v200 > v1210)
        assertEquals(0, v1210.compareTo(SemVer(1, 2, 10)))
    }

    @Test
    fun `parseSemVer strictly rejects prereleases, build metadata, and malformed strings`() {
        val rejected = listOf(
            "",
            "   ",
            "v1.3.0-rc.1",
            "1.3.0-beta",
            "1.3.0-alpha.1",
            "1.3.0+build.5",
            "1.3",
            "v1.3.0.1",
            "vv1.3.0",
            "01.2.3",
            "1.-2.3",
            "release-1.3.0"
        )
        for (raw in rejected) {
            assertNull("Expected SemVer to be rejected: '$raw'", AppUpdateContract.parseSemVer(raw))
        }
    }

    // --- GitHub Latest Release JSON Parser ---

    @Test
    fun `parseLatestReleaseJson selects android-release apk and exact sha256 asset`() {
        val json = """
            {
              "tag_name": "v1.3.0",
              "name": "PocketHID v1.3.0 — Auto-Update",
              "body": "Highlights:\n- Added 3-layer verified updater\n- Unicode test: Ti\u1ebfng Vi\u1ec7t",
              "html_url": "https://github.com/caonguyenthanhan/PocketHID/releases/tag/v1.3.0",
              "draft": false,
              "prerelease": false,
              "author": { "login": "caonguyenthanhan", "id": 12345, "site_admin": false },
              "assets": [
                {
                  "name": "PocketHID-Desktop-v1.3.0-win64.zip",
                  "size": 8400000,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/PocketHID-Desktop-v1.3.0-win64.zip"
                },
                {
                  "name": "generic-debug.apk",
                  "size": 5000000,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/generic-debug.apk"
                },
                {
                  "name": "pockethid-v1.3.0-android-release.apk",
                  "size": 12345678,
                  "label": null,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk"
                },
                {
                  "name": "pockethid-v1.3.0-android-release.apk.sha256",
                  "size": 106,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk.sha256"
                }
              ]
            }
        """.trimIndent()

        val release = AppUpdateContract.parseLatestReleaseJson(json)
        assertNotNull(release)
        release!!
        assertEquals("v1.3.0", release.tagName)
        assertEquals(SemVer(1, 3, 0), release.version)
        assertEquals("PocketHID v1.3.0 — Auto-Update", release.title)
        assertTrue(release.releaseNotes.contains("Tiếng Việt"))
        assertEquals("https://github.com/caonguyenthanhan/PocketHID/releases/tag/v1.3.0", release.htmlUrl)
        assertEquals("pockethid-v1.3.0-android-release.apk", release.apkAssetName)
        assertEquals(12345678L, release.apkSizeBytes)
        assertEquals("pockethid-v1.3.0-android-release.apk.sha256", release.sha256AssetName)
    }

    @Test
    fun `parseLatestReleaseJson falls back to generic apk when android-release suffix absent`() {
        val json = """
            {
              "tag_name": "v1.4.0",
              "name": "v1.4.0",
              "body": null,
              "draft": false,
              "prerelease": false,
              "assets": [
                {
                  "name": "app-release.apk",
                  "size": 9000000,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.4.0/app-release.apk"
                },
                {
                  "name": "app-release.apk.sha256",
                  "size": 84,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.4.0/app-release.apk.sha256"
                }
              ]
            }
        """.trimIndent()

        val release = AppUpdateContract.parseLatestReleaseJson(json)
        assertNotNull(release)
        assertEquals("app-release.apk", release!!.apkAssetName)
        assertEquals("app-release.apk.sha256", release.sha256AssetName)
        assertEquals("", release.releaseNotes)
    }

    @Test
    fun `parseLatestReleaseJson rejects prerelease, draft, missing sha256, and untrusted download URLs`() {
        val baseAssets = """
            "assets": [
              {
                "name": "pockethid-v1.3.0-android-release.apk",
                "size": 1024,
                "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk"
              },
              {
                "name": "pockethid-v1.3.0-android-release.apk.sha256",
                "size": 100,
                "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk.sha256"
              }
            ]
        """.trimIndent()

        // prerelease: true
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """{"tag_name":"v1.3.0","draft":false,"prerelease":true,$baseAssets}"""
            )
        )

        // draft: true
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """{"tag_name":"v1.3.0","draft":true,"prerelease":false,$baseAssets}"""
            )
        )

        // prerelease tag suffix even if flag is false
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """{"tag_name":"v1.3.0-rc.1","draft":false,"prerelease":false,$baseAssets}"""
            )
        )

        // Missing .sha256 asset (fail closed)
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """
                {
                  "tag_name": "v1.3.0",
                  "draft": false,
                  "prerelease": false,
                  "assets": [
                    {
                      "name": "pockethid-v1.3.0-android-release.apk",
                      "size": 1024,
                      "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk"
                    }
                  ]
                }
                """.trimIndent()
            )
        )

        // Untrusted non-GitHub host in APK browser_download_url (fail closed)
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """
                {
                  "tag_name": "v1.3.0",
                  "draft": false,
                  "prerelease": false,
                  "assets": [
                    {
                      "name": "pockethid-v1.3.0-android-release.apk",
                      "size": 1024,
                      "browser_download_url": "https://evil.example.com/pockethid-v1.3.0-android-release.apk"
                    },
                    {
                      "name": "pockethid-v1.3.0-android-release.apk.sha256",
                      "size": 100,
                      "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v1.3.0/pockethid-v1.3.0-android-release.apk.sha256"
                    }
                  ]
                }
                """.trimIndent()
            )
        )

        // Malformed JSON
        assertNull(AppUpdateContract.parseLatestReleaseJson("{not valid json"))
    }

    @Test
    fun `parseLatestReleaseJson uses APK filename version when release tag is higher`() {
        val mixedRelease = AppUpdateContract.parseLatestReleaseJson(
            """
            {
              "tag_name": "v3.0.0",
              "draft": false,
              "prerelease": false,
              "assets": [
                {
                  "name": "PocketHID-v2.4.2-android-release.apk",
                  "size": 47880619,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.0.0/PocketHID-v2.4.2-android-release.apk"
                },
                {
                  "name": "PocketHID-v2.4.2-android-release.apk.sha256",
                  "size": 102,
                  "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.0.0/PocketHID-v2.4.2-android-release.apk.sha256"
                }
              ]
            }
            """.trimIndent()
        )
        assertNotNull(mixedRelease)
        assertEquals(SemVer(2, 4, 2), mixedRelease!!.version)
    }

    @Test
    fun `parseInstalledSemVer supports rc suffixes with proper SemVer precedence while remote stays strict`() {
        val v242 = AppUpdateContract.parseInstalledSemVer("2.4.2")!!
        val rc1 = AppUpdateContract.parseInstalledSemVer("2.4.3-rc1")!!
        val rc2 = AppUpdateContract.parseInstalledSemVer("2.4.3-rc2")!!
        val rc10 = AppUpdateContract.parseInstalledSemVer("2.4.3-rc10")!!
        val v243 = AppUpdateContract.parseInstalledSemVer("2.4.3")!!

        assertTrue(v242 < rc1)
        assertTrue(rc1 < rc2)
        assertTrue(rc2 < rc10)
        assertTrue(rc10 < v243)
        assertEquals("2.4.3-rc1", rc1.toString())

        // Remote release parser MUST continue rejecting pre-release tags
        assertNull(AppUpdateContract.parseSemVer("2.4.3-rc1"))
        assertNull(
            AppUpdateContract.parseLatestReleaseJson(
                """{"tag_name":"v2.4.3-rc2","draft":false,"prerelease":false,"assets":[]}"""
            )
        )
    }

    @Test
    fun `parseLatestAndroidReleaseFromListJson skips desktop-only and prerelease entries`() {
        val listJson = """
            [
              {
                "tag_name": "v3.1.3",
                "draft": false,
                "prerelease": false,
                "assets": [
                  {
                    "name": "PocketHID-Desktop-Setup-v3.1.3.exe",
                    "size": 100000,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v3.1.3/PocketHID-Desktop-Setup-v3.1.3.exe"
                  }
                ]
              },
              {
                "tag_name": "v2.4.4-rc1",
                "draft": false,
                "prerelease": true,
                "assets": [
                  {
                    "name": "PocketHID-v2.4.4-rc1-android.apk",
                    "size": 48000000,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.4-rc1/PocketHID-v2.4.4-rc1-android.apk"
                  },
                  {
                    "name": "PocketHID-v2.4.4-rc1-android.apk.sha256",
                    "size": 102,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.4-rc1/PocketHID-v2.4.4-rc1-android.apk.sha256"
                  }
                ]
              },
              {
                "tag_name": "v2.4.3",
                "draft": false,
                "prerelease": false,
                "assets": [
                  {
                    "name": "PocketHID-v2.4.3-android-release.apk",
                    "size": 47900000,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.3/PocketHID-v2.4.3-android-release.apk"
                  },
                  {
                    "name": "PocketHID-v2.4.3-android-release.apk.sha256",
                    "size": 102,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.3/PocketHID-v2.4.3-android-release.apk.sha256"
                  }
                ]
              },
              {
                "tag_name": "v2.4.4",
                "draft": false,
                "prerelease": false,
                "assets": [
                  {
                    "name": "PocketHID-v2.4.4-android-release.apk",
                    "size": 48100000,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.4/PocketHID-v2.4.4-android-release.apk"
                  },
                  {
                    "name": "PocketHID-v2.4.4-android-release.apk.sha256",
                    "size": 102,
                    "browser_download_url": "https://github.com/caonguyenthanhan/PocketHID/releases/download/v2.4.4/PocketHID-v2.4.4-android-release.apk.sha256"
                  }
                ]
              }
            ]
        """.trimIndent()
        val picked = AppUpdateContract.parseLatestAndroidReleaseFromListJson(listJson)
        assertNotNull(picked)
        assertEquals("v2.4.4", picked!!.tagName)
        assertEquals(SemVer(2, 4, 4), picked.version)
    }

    // --- Layer 2: SHA-256 Digest Parser & Verifier ---

    @Test
    fun `parseExpectedSha256 parses standard, binary-star, and bare formats and rejects mismatches`() {
        assertEquals(
            sampleValidSha256,
            AppUpdateContract.parseExpectedSha256(
                "$sampleValidSha256  pockethid-v1.3.0-android-release.apk\n",
                expectedFileName = "pockethid-v1.3.0-android-release.apk"
            )
        )

        assertEquals(
            sampleValidSha256,
            AppUpdateContract.parseExpectedSha256(
                "${sampleValidSha256.uppercase()} *app/build/outputs/apk/release/app-release.apk",
                expectedFileName = "app-release.apk"
            )
        )

        assertEquals(
            sampleValidSha256,
            AppUpdateContract.parseExpectedSha256(
                "  $sampleValidSha256  \n",
                expectedFileName = "app-release.apk"
            )
        )

        // Mismatched filename must be rejected
        assertNull(
            AppUpdateContract.parseExpectedSha256(
                "$sampleValidSha256  other-app.apk",
                expectedFileName = "app-release.apk"
            )
        )

        // Bad length or non-hex must be rejected
        assertNull(AppUpdateContract.parseExpectedSha256("abcd1234  app-release.apk", "app-release.apk"))
        assertNull(AppUpdateContract.parseExpectedSha256("z".repeat(64) + "  app-release.apk", "app-release.apk"))
        assertNull(AppUpdateContract.parseExpectedSha256("", "app-release.apk"))
    }

    @Test
    fun `sha256Hex, computeFileSha256, and verifySha256 compute and compare digests accurately`() {
        assertEquals(sampleEmptySha256, AppUpdateContract.sha256Hex(ByteArray(0)))
        assertEquals(sampleValidSha256, AppUpdateContract.sha256Hex("abc".toByteArray(Charsets.UTF_8)))

        val tmpFile = File.createTempFile("pockethid-sha-test-", ".bin")
        try {
            tmpFile.writeBytes("abc".toByteArray(Charsets.UTF_8))
            assertEquals(sampleValidSha256, AppUpdateContract.computeFileSha256(tmpFile))
        } finally {
            tmpFile.delete()
        }

        assertTrue(AppUpdateContract.verifySha256(sampleValidSha256, sampleValidSha256.uppercase()))
        assertFalse(AppUpdateContract.verifySha256(sampleValidSha256, sampleEmptySha256))
        assertFalse(AppUpdateContract.verifySha256("short", "short"))
        assertFalse(AppUpdateContract.verifySha256("g".repeat(64), "g".repeat(64)))
    }

    // --- Layer 3: Package Identity & Pinned Release Certificate Verification ---

    @Test
    fun `verifyPackageIdentity accepts exact packageId, strictly higher versionCode, and pinned release cert`() {
        val result = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256)
        )
        assertEquals(PackageVerificationResult.Valid, result)

        // Also accepts uppercase colon-delimited certificate digest representation
        val colonCert = AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256
            .uppercase()
            .chunked(2)
            .joinToString(":")
        val colonResult = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 7L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(colonCert)
        )
        assertEquals(PackageVerificationResult.Valid, colonResult)
    }

    @Test
    fun `verifyPackageIdentity rejects wrong packageId, downgrade or replay versionCode, wrong cert, empty certs, and mixed signers`() {
        // Wrong package ID
        val wrongPkg = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = "dev.evil.pockethid",
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256)
        )
        assertTrue(wrongPkg is PackageVerificationResult.Invalid)

        // Missing package ID
        val nullPkg = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = null,
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256)
        )
        assertTrue(nullPkg is PackageVerificationResult.Invalid)

        // Equal versionCode (anti-replay/downgrade)
        val equalVersion = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 5L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256)
        )
        assertTrue(equalVersion is PackageVerificationResult.Invalid)

        // Lower versionCode (anti-downgrade)
        val downgradeVersion = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 4L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256)
        )
        assertTrue(downgradeVersion is PackageVerificationResult.Invalid)

        // Wrong signing cert
        val wrongCert = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(sampleValidSha256)
        )
        assertTrue(wrongCert is PackageVerificationResult.Invalid)

        // Empty cert list
        val emptyCerts = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = emptyList()
        )
        assertTrue(emptyCerts is PackageVerificationResult.Invalid)

        // Multi-signer containing untrusted co-signer must fail closed
        val mixedSigners = AppUpdateContract.verifyPackageIdentity(
            archivePackageName = AppUpdateContract.EXPECTED_APPLICATION_ID,
            archiveVersionCode = 6L,
            currentVersionCode = 5L,
            signerCertSha256List = listOf(
                AppUpdateContract.TRUSTED_RELEASE_CERT_SHA256,
                sampleValidSha256
            )
        )
        assertTrue(mixedSigners is PackageVerificationResult.Invalid)
    }
}
