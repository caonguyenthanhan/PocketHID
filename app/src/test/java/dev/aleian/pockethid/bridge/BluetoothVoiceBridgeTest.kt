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
}
