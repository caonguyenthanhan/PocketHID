package dev.aleian.pockethid.voice

import android.speech.SpeechRecognizer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceFinishCommitTest {

    @Test
    fun `finishListening calls stopListening and commits onResults cleanly`() {
        val platform = FakeVoicePlatform()
        val controller = VoiceInputController(platform)

        controller.startListening("vi-VN")
        assertEquals(VoiceState.LISTENING, controller.state.value)

        controller.processPartialText("xin chào mọi người")
        controller.finishListening()

        assertTrue(platform.stopped)
        assertFalse(platform.cancelled)
        assertTrue(controller.isFinishingForCommit)
        assertEquals(VoiceState.PROCESSING, controller.state.value)

        controller.processResultText("xin chào mọi người hôm nay")
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("xin chào mọi người hôm nay", controller.transcript.value)
        assertFalse(controller.isFinishingForCommit)
    }

    @Test
    fun `finishListening rescues pending partial text on STT error or stall`() {
        val platform = FakeVoicePlatform()
        val controller = VoiceInputController(platform)

        controller.startListening("vi-VN")
        controller.processPartialText("chốt câu ngay lập tức")
        controller.finishListening()

        // Simulate Android SpeechRecognizer returning ERROR_NO_MATCH after stopListening()
        controller.onError(SpeechRecognizer.ERROR_NO_MATCH)
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("chốt câu ngay lập tức", controller.transcript.value)

        // Second scenario: stall rescue via commitPendingPartialIfNeeded()
        controller.startListening("vi-VN")
        controller.processPartialText("câu cứu hộ khi treo")
        controller.finishListening()
        assertTrue(controller.commitPendingPartialIfNeeded())
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("câu cứu hộ khi treo", controller.transcript.value)
    }

    @Test
    fun `cancel discards transcript and never rescues partial text`() {
        val platform = FakeVoicePlatform()
        val controller = VoiceInputController(platform)

        controller.startListening("vi-VN")
        controller.processPartialText("văn bản cần hủy")
        controller.cancel()

        assertTrue(platform.cancelled)
        assertFalse(controller.isFinishingForCommit)
        assertEquals(VoiceState.IDLE, controller.state.value)
        assertEquals("", controller.transcript.value)
        assertFalse(controller.commitPendingPartialIfNeeded())
    }

    @Test
    fun `startListening forwards silenceTimeoutMs and records lastErrorCode on timeout`() {
        val platform = FakeVoicePlatform()
        val controller = VoiceInputController(platform)

        controller.startListening("vi-VN", silenceTimeoutMs = 1100L)
        assertEquals(1100L, platform.lastSilenceTimeoutMs)
        assertEquals(null, controller.lastErrorCode)

        controller.onError(SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
        assertEquals(VoiceState.ERROR, controller.state.value)
        assertEquals(SpeechRecognizer.ERROR_SPEECH_TIMEOUT, controller.lastErrorCode)

        controller.startListening("vi-VN")
        assertEquals(1500L, platform.lastSilenceTimeoutMs)
        assertEquals(null, controller.lastErrorCode)
    }
}
