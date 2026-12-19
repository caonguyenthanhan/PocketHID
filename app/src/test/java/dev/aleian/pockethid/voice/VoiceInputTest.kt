package dev.aleian.pockethid.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceInputTest {

    @Test
    fun testUnavailable() {
        val platform = FakeVoicePlatform(available = false)
        val controller = VoiceInputController(platform)
        
        assertEquals(VoiceState.UNAVAILABLE, controller.state.value)
        
        // Attempt to start
        controller.startListening()
        assertEquals(VoiceState.UNAVAILABLE, controller.state.value)
    }

    @Test
    fun testPermissionDenied() {
        val platform = FakeVoicePlatform(available = true, hasPermission = false)
        val controller = VoiceInputController(platform)
        
        assertEquals(VoiceState.IDLE, controller.state.value)
        
        controller.startListening()
        assertEquals(VoiceState.ERROR, controller.state.value)
    }

    @Test
    fun testStateTransitions() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)
        
        assertEquals(VoiceState.IDLE, controller.state.value)
        
        controller.startListening()
        assertEquals(VoiceState.LISTENING, controller.state.value)
        assertTrue(platform.started)
        
        // End of speech
        controller.onEndOfSpeech()
        assertEquals(VoiceState.PROCESSING, controller.state.value)
        
        // Results
        controller.processResultText("hello world")
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("hello world", controller.transcript.value)
    }

    @Test
    fun testEmptyResult() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)
        
        controller.startListening()
        controller.onEndOfSpeech()
        
        // Empty text should yield error
        controller.processResultText("")
        assertEquals(VoiceState.ERROR, controller.state.value)
    }

    @Test
    fun testVietnameseUnicode() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)
        
        controller.startListening("vi-VN")
        // We can't easily assert the Intent extra here without more mocking, but we can verify text
        controller.processResultText("Xin chào Việt Nam")
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("Xin chào Việt Nam", controller.transcript.value)
    }

    @Test
    fun testCancel() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)
        
        controller.startListening()
        assertEquals(VoiceState.LISTENING, controller.state.value)
        
        controller.cancel()
        assertEquals(VoiceState.IDLE, controller.state.value)
        assertTrue(platform.cancelled)
    }

    @Test
    fun testCleanup() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)
        
        controller.startListening()
        controller.processPartialText("đang nói")
        assertEquals("đang nói", controller.partialTranscript.value)

        controller.cleanup()
        assertEquals(VoiceState.IDLE, controller.state.value)
        assertEquals("", controller.partialTranscript.value)
        assertTrue(platform.destroyed)
    }

    @Test
    fun testPartialTranscriptUpdatesAndClearsProperly() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)

        assertEquals("", controller.partialTranscript.value)

        controller.startListening("vi-VN")
        assertEquals("", controller.partialTranscript.value)

        controller.processPartialText("  Xin chào  ")
        assertEquals("Xin chào", controller.partialTranscript.value)
        assertEquals("Xin chào", controller.transcript.value)

        controller.processPartialText("Xin chào Việt Nam")
        assertEquals("Xin chào Việt Nam", controller.partialTranscript.value)

        // Final result clears partialTranscript while setting transcript
        controller.processResultText("Xin chào Việt Nam!")
        assertEquals(VoiceState.RESULT, controller.state.value)
        assertEquals("Xin chào Việt Nam!", controller.transcript.value)
        assertEquals("", controller.partialTranscript.value)

        // Starting again clears previous state, and cancel clears partialTranscript
        controller.startListening("vi-VN")
        controller.processPartialText("Đang kiểm tra")
        assertEquals("Đang kiểm tra", controller.partialTranscript.value)
        controller.cancel()
        assertEquals(VoiceState.IDLE, controller.state.value)
        assertEquals("", controller.partialTranscript.value)
        assertEquals("", controller.transcript.value)
    }

    @Test
    fun testSilenceTimeoutPassedToPlatformWithDefaultAndCustomValues() {
        val platform = FakeVoicePlatform(available = true, hasPermission = true)
        val controller = VoiceInputController(platform)

        // Default silenceTimeoutMs = 1500L preserves backward compatibility
        controller.startListening("vi-VN")
        assertEquals("vi-VN", platform.languageCode)
        assertEquals(1500L, platform.lastSilenceTimeoutMs)

        // Custom fast dictation timeout
        controller.startListening("vi-VN", silenceTimeoutMs = 1200L)
        assertEquals(1200L, platform.lastSilenceTimeoutMs)

        // Custom agent timeout
        controller.startListening("en-US", silenceTimeoutMs = 1100L)
        assertEquals("en-US", platform.languageCode)
        assertEquals(1100L, platform.lastSilenceTimeoutMs)

        // Custom long sentence timeout
        controller.startListening("vi-VN", silenceTimeoutMs = 2600L)
        assertEquals(2600L, platform.lastSilenceTimeoutMs)
    }
}
