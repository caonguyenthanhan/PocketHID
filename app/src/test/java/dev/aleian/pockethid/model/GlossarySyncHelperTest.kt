package dev.aleian.pockethid.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GlossarySyncHelperTest {

    @Test
    fun `parseKeywords trims deduplicates case-insensitively and caps at 80`() {
        val raw = " Tiny LLM, Context Window , tiny llm\nPSCAD, , TRV , pscad "
        assertEquals(
            listOf("Tiny LLM", "Context Window", "PSCAD", "TRV"),
            GlossarySyncHelper.parseKeywords(raw)
        )

        val overflow = (1..120).joinToString(", ") { "Term$it" }
        val parsed = GlossarySyncHelper.parseKeywords(overflow)
        assertEquals(GlossarySyncHelper.MAX_KEYWORDS, parsed.size)
        assertEquals("Term1", parsed.first())
        assertEquals("Term80", parsed.last())
        assertEquals("Tiny LLM, Context Window", GlossarySyncHelper.formatKeywords(listOf("Tiny LLM", " ", "Context Window")))
    }

    @Test
    fun `parseAliases handles formatting invalid lines and caps at 150`() {
        val raw = """
            tia libya = Tiny LLM
            invalid line without separator
            = missing left
            missing right =
            Bị Up A = PWA
            concert=context
        """.trimIndent()

        val aliases = GlossarySyncHelper.parseAliases(raw)
        assertEquals(
            mapOf(
                "tia libya" to "Tiny LLM",
                "bị up a" to "PWA",
                "concert" to "context"
            ),
            aliases
        )

        val formatted = GlossarySyncHelper.formatAliases(aliases)
        assertTrue(formatted.contains("tia libya = Tiny LLM"))
        assertTrue(formatted.contains("bị up a = PWA"))
        assertTrue(formatted.contains("concert = context"))

        val overflow = (1..200).joinToString("\n") { "wrong$it = right$it" }
        assertEquals(GlossarySyncHelper.MAX_ALIASES, GlossarySyncHelper.parseAliases(overflow).size)
    }

    @Test
    fun `applyAliases replaces whole Unicode words longest-first and honors enabled flag`() {
        val aliases = mapOf(
            "cat" to "cut",
            "tia libya" to "Tiny LLM",
            "bị up a" to "PWA",
            "price" to "\$100"
        )

        val replaced = GlossarySyncHelper.applyAliases(
            text = "I checked category for Tia Libya, bị up a and price.",
            aliases = aliases,
            enabled = true
        )
        assertEquals("I checked category for Tiny LLM, PWA and \$100.", replaced)

        val unchanged = GlossarySyncHelper.applyAliases(
            text = "Tia Libya bị up a",
            aliases = aliases,
            enabled = false
        )
        assertEquals("Tia Libya bị up a", unchanged)
    }

    @Test
    fun `resolveLastWriteWins handles newer older equal and fresh zero timestamps`() {
        val emptyFresh = GlossarySyncPayload(
            glossaryEnabled = true,
            domainContextEnabled = true,
            userKeywords = emptyList(),
            userAliases = emptyMap(),
            updatedAt = 0L
        )
        val pcPopulated = GlossarySyncPayload(
            glossaryEnabled = true,
            domainContextEnabled = false,
            userKeywords = listOf("PSCAD"),
            userAliases = mapOf("trv" to "TRV"),
            updatedAt = 1766150000L
        )
        val phoneNewer = pcPopulated.copy(
            userKeywords = listOf("Tiny LLM"),
            updatedAt = 1766150100L
        )

        // Fresh phone (0) vs populated PC (> 0) -> PC wins
        assertEquals(pcPopulated, GlossarySyncHelper.resolveLastWriteWins(emptyFresh, pcPopulated))
        // Populated phone (> 0) vs fresh PC (0) -> phone wins
        assertEquals(pcPopulated, GlossarySyncHelper.resolveLastWriteWins(pcPopulated, emptyFresh))
        // incoming > local -> incoming wins
        assertEquals(phoneNewer, GlossarySyncHelper.resolveLastWriteWins(pcPopulated, phoneNewer))
        // incoming < local -> local wins
        assertEquals(phoneNewer, GlossarySyncHelper.resolveLastWriteWins(phoneNewer, pcPopulated))
        // equal timestamp -> local wins deterministically
        val sameTsIncoming = phoneNewer.copy(userKeywords = listOf("Other"))
        assertEquals(phoneNewer, GlossarySyncHelper.resolveLastWriteWins(phoneNewer, sameTsIncoming))
    }

    @Test
    fun `buildSyncFrame and parseSyncFrame round-trip shared Desktop schema`() {
        val original = GlossarySyncPayload(
            glossaryEnabled = true,
            domainContextEnabled = false,
            userKeywords = listOf("Tiny LLM", "Context Window"),
            userAliases = mapOf("tia libya" to "Tiny LLM", "bị up a" to "PWA"),
            updatedAt = 1766150000L
        )
        val frame = GlossarySyncHelper.buildSyncFrame(original)
        assertTrue(frame.endsWith("\n"))
        assertTrue(frame.contains("\"cmd\":\"sync_glossary\""))
        assertTrue(frame.contains("\"updated_at\":1766150000"))

        val parsed = GlossarySyncHelper.parseSyncFrame(frame, requireCmd = true)
        assertNotNull(parsed)
        assertEquals(original, parsed)

        // HTTP response without cmd field parses when requireCmd = false and handles float updated_at
        val httpJson = """
            {
              "glossary_enabled": false,
              "domain_context_enabled": true,
              "user_keywords": ["PSCAD", "TRV"],
              "user_aliases": {"p scad": "PSCAD"},
              "updated_at": 1766150999.75
            }
        """.trimIndent()
        val parsedHttp = GlossarySyncHelper.parseSyncFrame(httpJson, requireCmd = false)
        assertNotNull(parsedHttp)
        assertFalse(parsedHttp!!.glossaryEnabled)
        assertTrue(parsedHttp.domainContextEnabled)
        assertEquals(listOf("PSCAD", "TRV"), parsedHttp.userKeywords)
        assertEquals(mapOf("p scad" to "PSCAD"), parsedHttp.userAliases)
        assertEquals(1766150999L, parsedHttp.updatedAt)

        // Strict rejections
        assertNull(GlossarySyncHelper.parseSyncFrame(httpJson, requireCmd = true))
        assertNull(GlossarySyncHelper.parseSyncFrame("{\"cmd\":\"pong\"}", requireCmd = true))
        assertNull(GlossarySyncHelper.parseSyncFrame("{\"cmd\":\"other\",\"updated_at\":12}", requireCmd = false))
        assertNull(GlossarySyncHelper.parseSyncFrame("not-json", requireCmd = false))
    }

    @Test
    fun parseSyncFrame_unwrapsDesktopEnvelope_andPreservesMigrationVersion() {
        val envelope = """
            {
              "ok": true,
              "action": "migrated",
              "glossary": {
                "glossary_enabled": true,
                "domain_context_enabled": true,
                "user_keywords": ["PSCAD"],
                "user_aliases": {"áp": "app", "azern": "Agent"},
                "updated_at": 102,
                "migration_version": 1
              }
            }
        """.trimIndent()
        val parsed = GlossarySyncHelper.parseSyncFrame(envelope, requireCmd = false)
        assertNotNull(parsed)
        assertEquals(102L, parsed!!.updatedAt)
        assertEquals(1, parsed.migrationVersion)
        // Migrated peer keeps deliberate user override ("áp" -> "app")
        assertEquals("app", parsed.userAliases["áp"])
        assertEquals("Agent", parsed.userAliases["azern"])

        // Round-trip outgoing JSON includes migration_version
        val outgoing = GlossarySyncHelper.buildJsonPayload(parsed)
        assertTrue(outgoing.contains("\"migration_version\":1"))
    }

    @Test
    fun parseSyncFrame_stripsDeprecatedDefaults_onlyFromUnmigratedPayload() {
        val legacy = """
            {
              "user_aliases": {
                "áp": "app",
                "asen": "Agent",
                "asian": "Agent",
                "cái lốc": "cái log",
                "like option": "Live Caption",
                "azern": "Agent"
              },
              "updated_at": 101
            }
        """.trimIndent()
        val parsedLegacy = GlossarySyncHelper.parseSyncFrame(legacy, requireCmd = false)
        assertNotNull(parsedLegacy)
        assertFalse(parsedLegacy!!.userAliases.containsKey("áp"))
        assertFalse(parsedLegacy.userAliases.containsKey("asen"))
        assertFalse(parsedLegacy.userAliases.containsKey("asian"))
        assertFalse(parsedLegacy.userAliases.containsKey("cái lốc"))
        assertFalse(parsedLegacy.userAliases.containsKey("like option"))
        assertEquals("Agent", parsedLegacy.userAliases["azern"])
        assertEquals(GlossarySyncHelper.CURRENT_GLOSSARY_MIGRATION_VERSION, parsedLegacy.migrationVersion)
    }

    @Test
    fun fromSettings_doesNotClaimMigratedWhenVersionZero_andResolveLwwBreaksTieByMigrationVersion() {
        val unmigratedSettings = AppSettings(
            glossaryAliases = "áp = app\nazern = Agent",
            glossaryUpdatedAtSec = 150L,
            glossaryMigrationVersion = 0
        )
        val outgoing = GlossarySyncHelper.fromSettings(unmigratedSettings)
        // R01: never falsely stamp migration_version = 1 on unmigrated legacy data
        assertEquals(0, outgoing.migrationVersion)
        assertFalse(outgoing.userAliases.containsKey("áp"))
        assertEquals("Agent", outgoing.userAliases["azern"])

        // Equal updatedAt: higher migrationVersion wins deterministically
        val localOld = GlossarySyncPayload(
            glossaryEnabled = true,
            domainContextEnabled = true,
            userKeywords = listOf("PSCAD"),
            userAliases = mapOf("áp" to "app"),
            updatedAt = 200L,
            migrationVersion = 0
        )
        val remoteMigrated = localOld.copy(
            userAliases = mapOf("azern" to "Agent"),
            migrationVersion = 1
        )
        val winner = GlossarySyncHelper.resolveLastWriteWins(localOld, remoteMigrated)
        assertEquals(1, winner.migrationVersion)
        assertEquals(mapOf("azern" to "Agent"), winner.userAliases)
    }
}
