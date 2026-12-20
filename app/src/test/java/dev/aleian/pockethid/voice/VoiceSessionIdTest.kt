package dev.aleian.pockethid.voice

import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceSessionIdTest {

    @Test
    fun `next generates distinct session IDs with prefix`() {
        val a = VoiceSessionId.next("bt")
        val b = VoiceSessionId.next("bt")
        assertTrue(a.startsWith("bt-"))
        assertTrue(b.startsWith("bt-"))
        assertNotEquals(a, b)
    }

    @Test
    fun `bluetooth frame builders include session_id only when non-blank`() {
        val sid = "bt-7-deadbeef"
        assertEquals(
            "{\"cmd\":\"phone_status\",\"state\":\"listening\",\"partial_text\":\"Xin chào\",\"error\":\"\",\"session_id\":\"bt-7-deadbeef\"}\n",
            BluetoothVoiceBridge.buildStatusFrame("listening", "Xin chào", "", sid)
        )
        assertFalse(BluetoothVoiceBridge.buildStatusFrame("idle").contains("session_id"))

        assertEquals(
            "{\"cmd\":\"inject_text\",\"text\":\"Alo\",\"auto_commands\":true,\"session_id\":\"bt-7-deadbeef\"}\n",
            BluetoothVoiceBridge.buildInjectTextFrame("Alo", true, sid)
        )
        assertEquals(
            "{\"cmd\":\"inject_agent\",\"text\":\"control c\",\"session_id\":\"bt-7-deadbeef\"}\n",
            BluetoothVoiceBridge.buildInjectAgentFrame("control c", sid)
        )
        assertEquals(
            "{\"cmd\":\"audio_start\",\"codec\":\"ima_adpcm\",\"sample_rate\":16000,\"language\":\"vi\",\"session_id\":\"bt-7-deadbeef\"}\n",
            BluetoothVoiceBridge.buildAudioStartFrame(16000, "vi", "dictation", sid)
        )
        assertEquals(
            "{\"cmd\":\"audio_end\",\"commit\":true,\"session_id\":\"bt-7-deadbeef\"}\n",
            BluetoothVoiceBridge.buildAudioEndFrame(true, sid)
        )
        assertFalse(BluetoothVoiceBridge.buildAudioEndFrame(false).contains("session_id"))
    }

    @Test
    fun `lan payload builders include session_id only when non-blank`() {
        val sid = "lan-3-cafebabe"
        assertEquals(
            "{\"state\":\"listening\",\"partial_text\":\"A\",\"error\":\"\",\"session_id\":\"lan-3-cafebabe\"}",
            DesktopLanBridgeClient.buildPhoneStatusPayload("listening", "A", "", sid)
        )
        assertFalse(DesktopLanBridgeClient.buildPhoneStatusPayload("idle").contains("session_id"))
        assertEquals(
            "{\"text\":\"Chào\",\"auto_commands\":true,\"session_id\":\"lan-3-cafebabe\"}",
            DesktopLanBridgeClient.buildJsonTextPayload("Chào", true, sid)
        )
    }

    @Test
    fun `lan and bt reject stale_ignored skipped and deferred responses instead of reporting success`() {
        val stale = DesktopLanBridgeClient.interpretBridgeActionResult(
            dev.aleian.pockethid.bridge.BridgeResult.Success(
                "{\"ok\":false,\"action\":\"stale_ignored\",\"reason\":\"unregistered_session\"}"
            )
        )
        assertTrue(stale is dev.aleian.pockethid.bridge.BridgeResult.Failure)
        val staleF = stale as dev.aleian.pockethid.bridge.BridgeResult.Failure
        assertEquals("unregistered_session", staleF.reason)
        assertTrue(staleF.isRejected)
        assertFalse(staleF.canFallbackToHid)

        val deferred = DesktopLanBridgeClient.interpretBridgeActionResult(
            dev.aleian.pockethid.bridge.BridgeResult.Success(
                "{\"ok\":false,\"action\":\"deferred_recording_active\",\"error\":\"recording_active\",\"message\":\"keep draft\"}"
            )
        )
        assertTrue(deferred is dev.aleian.pockethid.bridge.BridgeResult.Failure)
        val defF = deferred as dev.aleian.pockethid.bridge.BridgeResult.Failure
        assertEquals("keep draft", defF.reason)
        assertFalse(defF.canFallbackToHid)

        val skipped = DesktopLanBridgeClient.interpretBridgeActionResult(
            dev.aleian.pockethid.bridge.BridgeResult.Success(
                "{\"ok\":true,\"action\":\"agent_skipped\",\"reason\":\"window_switched\"}"
            )
        )
        assertTrue(skipped is dev.aleian.pockethid.bridge.BridgeResult.Failure)
        assertFalse((skipped as dev.aleian.pockethid.bridge.BridgeResult.Failure).canFallbackToHid)

        val postSendTimeout = dev.aleian.pockethid.bridge.BridgeResult.Failure(
            reason = "Connection timed out",
            transportSent = true
        )
        assertFalse(postSendTimeout.canFallbackToHid)

        val unreachable = dev.aleian.pockethid.bridge.BridgeResult.Failure(
            reason = "Connection refused",
            transportSent = false
        )
        assertTrue(unreachable.canFallbackToHid)

        val ok = DesktopLanBridgeClient.interpretBridgeActionResult(
            dev.aleian.pockethid.bridge.BridgeResult.Success(
                "{\"ok\":true,\"action\":\"text\",\"text\":\"Xin chào\"}"
            )
        )
        assertTrue(ok is dev.aleian.pockethid.bridge.BridgeResult.Success)

        val btAck = BluetoothVoiceBridge.parseAckFrame(
            "{\"cmd\":\"ack\",\"ok\":false,\"action\":\"stale_ignored\",\"reason\":\"unregistered_session\"}\n"
        )
        assertEquals(false, btAck?.ok)
        assertEquals("stale_ignored", btAck?.action)
        assertEquals("unregistered_session", btAck?.reason)
    }
}
