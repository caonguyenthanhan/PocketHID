package dev.aleian.pockethid.mapping

import dev.aleian.pockethid.model.HidConstants
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceAgentHidFallbackTest {

    @Test
    fun `resolves common Vietnamese and phonetic shortcuts into exact HID key chords`() {
        val winV = VoiceAgentHidFallback.resolve("mở windows v")
        assertEquals(1, winV.size)
        assertEquals(HidConstants.KEY_V, winV[0].keyCode)
        assertEquals(HidConstants.MOD_LEFT_GUI, winV[0].modifiers)
        assertEquals("Win + V", winV[0].label)

        assertEquals("Win + V", VoiceAgentHidFallback.resolve("windows về").single().label)
        assertEquals("Ctrl + C", VoiceAgentHidFallback.resolve("căn trôn xê").single().label)
        assertEquals("Ctrl + V", VoiceAgentHidFallback.resolve("control v").single().label)
        assertEquals("Ctrl + Shift + T", VoiceAgentHidFallback.resolve("mở lại tab vừa đóng").single().label)
        assertEquals("Alt + Tab", VoiceAgentHidFallback.resolve("chuyển cửa sổ").single().label)
        assertEquals("Win + Shift + S", VoiceAgentHidFallback.resolve("chụp màn hình").single().label)
    }

    @Test
    fun `resolves multi-step chained commands and blocks destructive phrases`() {
        val chain = VoiceAgentHidFallback.resolve("chọn tất cả rồi sao chép rồi dán")
        assertEquals(listOf("Ctrl + A", "Ctrl + C", "Ctrl + V"), chain.map { it.label })

        // Destructive / risky commands are NEVER executed blindly in local HID fallback
        assertTrue(VoiceAgentHidFallback.resolve("tắt máy").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("alt f4").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("đóng ứng dụng").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("khóa máy").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("mở powershell").isEmpty())
    }
}
