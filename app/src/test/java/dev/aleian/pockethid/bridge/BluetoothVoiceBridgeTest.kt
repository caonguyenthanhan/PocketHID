package dev.aleian.pockethid.bridge

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.UUID

class BluetoothVoiceBridgeTest {

    @Test
    fun `VOICE_SERVICE_UUID_STR is valid standard UUID matching desktop companion`() {
        assertEquals(
            "a55a1001-e234-4b56-8a78-9abcdef01234",
            BluetoothVoiceBridge.VOICE_SERVICE_UUID_STR
        )
        val parsed = UUID.fromString(BluetoothVoiceBridge.VOICE_SERVICE_UUID_STR)
        assertEquals(BluetoothVoiceBridge.VOICE_SERVICE_UUID_STR, parsed.toString())
    }

    @Test
    fun `buildHelloFrame produces newline-terminated JSON with proper escaping`() {
        assertEquals(
            "{\"cmd\":\"hello\",\"device_name\":\"Pixel 9 Pro\"}\n",
            BluetoothVoiceBridge.buildHelloFrame("Pixel 9 Pro")
        )
        assertEquals(
            "{\"cmd\":\"hello\",\"device_name\":\"Điện thoại \\\"An\\\"\\\\1\\n\"}\n",
            BluetoothVoiceBridge.buildHelloFrame("Điện thoại \"An\"\\1\n")
        )
    }

    @Test
    fun `buildStatusFrame preserves Vietnamese Unicode and escapes quotes and newlines`() {
        assertEquals(
            "{\"cmd\":\"phone_status\",\"state\":\"idle\",\"partial_text\":\"\",\"error\":\"\"}\n",
            BluetoothVoiceBridge.buildStatusFrame("idle")
        )
        assertEquals(
            "{\"cmd\":\"phone_status\",\"state\":\"listening\",\"partial_text\":\"Xin chào \\\"PC\\\"\\nđang nghe\",\"error\":\"\"}\n",
            BluetoothVoiceBridge.buildStatusFrame(
                state = "listening",
                partialText = "Xin chào \"PC\"\nđang nghe"
            )
        )
        assertEquals(
            "{\"cmd\":\"phone_status\",\"state\":\"error\",\"partial_text\":\"\",\"error\":\"Cần cấp quyền Micro\\t\\r\\n\"}\n",
            BluetoothVoiceBridge.buildStatusFrame(
                state = "error",
                error = "Cần cấp quyền Micro\t\r\n"
            )
        )
    }

    @Test
    fun `buildInjectTextFrame preserves Vietnamese Unicode and escapes special characters`() {
        val sample = "Xin chào Việt Nam!\n\"Mạng LAN\"\\test\t\r\u0007"
        val frame = BluetoothVoiceBridge.buildInjectTextFrame(sample, autoCommands = true)
        assertEquals(
            "{\"cmd\":\"inject_text\",\"text\":\"Xin chào Việt Nam!\\n\\\"Mạng LAN\\\"\\\\test\\t\\r\\u0007\",\"auto_commands\":true}\n",
            frame
        )
        assertTrue(frame.endsWith("\n"))

        val frameNoAuto = BluetoothVoiceBridge.buildInjectTextFrame("Tiếng Việt có dấu", autoCommands = false)
        assertEquals(
            "{\"cmd\":\"inject_text\",\"text\":\"Tiếng Việt có dấu\",\"auto_commands\":false}\n",
            frameNoAuto
        )
    }

    @Test
    fun `parseIncomingFrame decodes start_voice stop_voice and ignores non-command or malformed frames`() {
        assertEquals(
            BtVoiceCommand.StartVoice("vi"),
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"start_voice\",\"language\":\"vi\"}\n")
        )
        assertEquals(
            BtVoiceCommand.StartVoice("en"),
            BluetoothVoiceBridge.parseIncomingFrame("  { \"cmd\" : \"START_VOICE\", \"language\" : \"EN\" }  ")
        )
        assertEquals(
            BtVoiceCommand.StartVoice("auto"),
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"start_voice\"}")
        )
        assertEquals(
            BtVoiceCommand.StartVoice("auto"),
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"start_voice\",\"language\":\"   \"}")
        )
        assertEquals(
            BtVoiceCommand.StopVoice,
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"stop_voice\"}\r\n")
        )
        assertEquals(
            BtVoiceCommand.StartVoice("vi", "agent"),
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"start_voice\",\"language\":\"vi\",\"mode\":\"agent\"}\n")
        )
        assertEquals(
            "{\"cmd\":\"inject_agent\",\"text\":\"mở windows v\"}\n",
            BluetoothVoiceBridge.buildInjectAgentFrame("mở windows v")
        )
        assertEquals(
            "{\"cmd\":\"audio_start\",\"codec\":\"ima_adpcm\",\"sample_rate\":16000,\"language\":\"vi\",\"mode\":\"agent\"}\n",
            BluetoothVoiceBridge.buildAudioStartFrame(16000, "vi", "agent")
        )
        assertEquals(
            BtVoiceCommand.FinishVoice,
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"finish_voice\"}\n")
        )
        assertEquals(
            BtVoiceCommand.CancelVoice,
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"cancel_voice\"}\n")
        )

        // pc_telemetry parsing
        val pcTelem = BluetoothVoiceBridge.parsePcTelemetryFrame(
            "{\"cmd\":\"pc_telemetry\",\"battery_pct\":87,\"charging\":true,\"app_ram_mb\":112.4,\"sys_ram_used_pct\":45.5,\"tiny_ai_mode\":\"format\"}\n"
        )
        assertEquals(87, pcTelem?.batteryPct)
        assertEquals(true, pcTelem?.charging)
        assertEquals(112.4f, pcTelem?.appRamMb ?: 0f, 0.05f)
        assertEquals(45.5f, pcTelem?.sysRamUsedPct ?: 0f, 0.05f)
        assertEquals("format", pcTelem?.tinyAiMode)

        // Lock-screen audio & phone_telemetry frame builders
        assertEquals(
            "{\"cmd\":\"audio_start\",\"codec\":\"ima_adpcm\",\"sample_rate\":16000,\"language\":\"vi\"}\n",
            BluetoothVoiceBridge.buildAudioStartFrame(16000, "vi")
        )
        assertEquals(
            "{\"cmd\":\"audio_chunk\",\"seq\":3,\"data\":\"AQID\",\"predictor\":-120,\"step_index\":7,\"samples\":1600}\n",
            BluetoothVoiceBridge.buildAudioChunkFrame(3, "AQID", -120, 7, 1600)
        )
        assertEquals(
            "{\"cmd\":\"audio_end\",\"commit\":true}\n",
            BluetoothVoiceBridge.buildAudioEndFrame(true)
        )
        val telemFrame = BluetoothVoiceBridge.buildPhoneTelemetryFrame(
            dev.aleian.pockethid.stats.PhoneTelemetrySnapshot(
                batteryPct = 76,
                charging = false,
                batteryTempC = 31.5f,
                batteryDrainPerHr = 4.2f,
                appRamMb = 44.3f,
                sysRamUsedGb = 5.1f,
                sysRamTotalGb = 8.0f,
                sysRamUsedPct = 63.8f,
                screenLocked = true
            )
        )
        assertTrue(telemFrame.contains("\"cmd\":\"phone_telemetry\""))
        assertTrue(telemFrame.contains("\"battery_pct\":76"))
        assertTrue(telemFrame.contains("\"screen_locked\":true"))
        assertTrue(telemFrame.endsWith("\n"))

        // Control/handshake frames that do not trigger voice actions return null cleanly
        assertNull(
            BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"welcome\",\"language\":\"vi\",\"version\":\"1.4.0\"}")
        )
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"pong\"}"))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"ack\",\"ok\":true}"))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"ack\",\"ok\":true,\"meta\":{\"seq\":2}}"))

        // Malformed / empty lines return null without throwing
        assertNull(BluetoothVoiceBridge.parseIncomingFrame(""))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("   \n"))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("not-json"))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":123}"))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"cmd\":\"start_voice\""))
        assertNull(BluetoothVoiceBridge.parseIncomingFrame("{\"other\":\"value\"}"))
    }

    @Test
    fun `buildGlossarySyncFrame and parseGlossarySyncFrame match Desktop schema 1-to-1`() {
        val payload = dev.aleian.pockethid.model.GlossarySyncPayload(
            glossaryEnabled = true,
            domainContextEnabled = true,
            userKeywords = listOf("Tiny LLM", "Context Window"),
            userAliases = mapOf("tia libya" to "Tiny LLM", "bị up a" to "PWA"),
            updatedAt = 1766150000L
        )
        val frame = BluetoothVoiceBridge.buildGlossarySyncFrame(payload)
        assertEquals(
            "{\"cmd\":\"sync_glossary\",\"glossary_enabled\":true,\"domain_context_enabled\":true," +
                "\"user_keywords\":[\"Tiny LLM\",\"Context Window\"]," +
                "\"user_aliases\":{\"tia libya\":\"Tiny LLM\",\"bị up a\":\"PWA\"}," +
                "\"updated_at\":1766150000,\"migration_version\":1}\n",
            frame
        )

        val decoded = BluetoothVoiceBridge.parseGlossarySyncFrame(frame)
        assertEquals(payload, decoded)

        // Voice command parser ignores sync_glossary frames cleanly
        assertNull(BluetoothVoiceBridge.parseIncomingFrame(frame))
        // Glossary parser ignores non-glossary frames cleanly
        assertNull(BluetoothVoiceBridge.parseGlossarySyncFrame("{\"cmd\":\"pong\"}\n"))
        assertNull(BluetoothVoiceBridge.parseGlossarySyncFrame("{\"cmd\":\"pc_telemetry\",\"battery_pct\":50}\n"))
    }
}
