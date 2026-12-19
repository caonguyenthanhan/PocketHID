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
        assertTrue(VoiceAgentHidFallback.resolve("xóa vĩnh viễn").isEmpty())
    }

    @Test
    fun `resolves keyboard-only gap commands accurately`() {
        fun assertSingle(phrase: String, expectedKey: Byte, expectedMod: Byte, expectedLabel: String) {
            val chords = VoiceAgentHidFallback.resolve(phrase)
            assertEquals("Expected 1 chord for '$phrase'", 1, chords.size)
            assertEquals("Key mismatch for '$phrase'", expectedKey, chords[0].keyCode)
            assertEquals("Modifier mismatch for '$phrase'", expectedMod, chords[0].modifiers)
            assertEquals("Label mismatch for '$phrase'", expectedLabel, chords[0].label)
        }

        val ctrl = HidConstants.MOD_LEFT_CTRL
        val shift = HidConstants.MOD_LEFT_SHIFT
        val ctrlShift: Byte = (ctrl.toInt() or shift.toInt()).toByte()

        assertSingle("xuống hàng", HidConstants.KEY_ENTER, 0, "Enter")
        assertSingle("xuống dòng", HidConstants.KEY_ENTER, 0, "Enter")
        assertSingle("xuống hàng không gửi", HidConstants.KEY_ENTER, shift, "Shift + Enter")
        assertSingle("xuống dòng không gửi", HidConstants.KEY_ENTER, shift, "Shift + Enter")
        assertSingle("shift enter", HidConstants.KEY_ENTER, shift, "Shift + Enter")

        assertSingle("khoảng cách", HidConstants.KEY_SPACE, 0, "Space")
        assertSingle("dấu cách", HidConstants.KEY_SPACE, 0, "Space")
        assertSingle("cách ra", HidConstants.KEY_SPACE, 0, "Space")
        assertSingle("space", HidConstants.KEY_SPACE, 0, "Space")

        assertSingle("thụt lề", HidConstants.KEY_TAB, 0, "Tab")
        assertSingle("tab", HidConstants.KEY_TAB, 0, "Tab")
        assertSingle("lùi lề", HidConstants.KEY_TAB, shift, "Shift + Tab")
        assertSingle("bỏ thụt lề", HidConstants.KEY_TAB, shift, "Shift + Tab")
        assertSingle("shift tab", HidConstants.KEY_TAB, shift, "Shift + Tab")

        assertSingle("xóa", HidConstants.KEY_BACKSPACE, 0, "Backspace")
        assertSingle("xóa lùi", HidConstants.KEY_BACKSPACE, 0, "Backspace")
        assertSingle("backspace", HidConstants.KEY_BACKSPACE, 0, "Backspace")
        assertSingle("xóa phải", HidConstants.KEY_DELETE, 0, "Delete")
        assertSingle("delete", HidConstants.KEY_DELETE, 0, "Delete")
        assertSingle("xóa từ", HidConstants.KEY_BACKSPACE, ctrl, "Ctrl + Backspace")
        assertSingle("xóa từ phải", HidConstants.KEY_DELETE, ctrl, "Ctrl + Delete")

        assertSingle("đầu dòng", HidConstants.KEY_HOME, 0, "Home")
        assertSingle("home", HidConstants.KEY_HOME, 0, "Home")
        assertSingle("cuối dòng", HidConstants.KEY_END, 0, "End")
        assertSingle("end", HidConstants.KEY_END, 0, "End")
        assertSingle("lên trang", HidConstants.KEY_PAGEUP, 0, "PageUp")
        assertSingle("pageup", HidConstants.KEY_PAGEUP, 0, "PageUp")
        assertSingle("xuống trang", HidConstants.KEY_PAGEDOWN, 0, "PageDown")
        assertSingle("pagedown", HidConstants.KEY_PAGEDOWN, 0, "PageDown")

        assertSingle("trái", HidConstants.KEY_LEFT, 0, "Left")
        assertSingle("phải", HidConstants.KEY_RIGHT, 0, "Right")
        assertSingle("lên", HidConstants.KEY_UP, 0, "Up")
        assertSingle("xuống", HidConstants.KEY_DOWN, 0, "Down")

        assertSingle("đổi bộ gõ", HidConstants.KEY_NONE, ctrlShift, "Ctrl + Shift")
    }

    @Test
    fun `parses Vietnamese and English repeat counts safely up to 10 repeats`() {
        val spaces3 = VoiceAgentHidFallback.resolve("cách 3 cái")
        assertEquals(3, spaces3.size)
        assertTrue(spaces3.all { it.keyCode == HidConstants.KEY_SPACE && it.label == "Space" })

        val delWords2 = VoiceAgentHidFallback.resolve("xóa 2 từ")
        assertEquals(2, delWords2.size)
        assertTrue(delWords2.all { it.keyCode == HidConstants.KEY_BACKSPACE && it.modifiers == HidConstants.MOD_LEFT_CTRL })

        val delChars3 = VoiceAgentHidFallback.resolve("xóa 3 ký tự")
        assertEquals(3, delChars3.size)
        assertTrue(delChars3.all { it.keyCode == HidConstants.KEY_BACKSPACE && it.modifiers == 0.toByte() })

        val delCharsWord3 = VoiceAgentHidFallback.resolve("xóa ba ký tự")
        assertEquals(3, delCharsWord3.size)
        assertTrue(delCharsWord3.all { it.keyCode == HidConstants.KEY_BACKSPACE && it.modifiers == 0.toByte() })

        val enter2 = VoiceAgentHidFallback.resolve("xuống 2 hàng")
        assertEquals(2, enter2.size)
        assertTrue(enter2.all { it.keyCode == HidConstants.KEY_ENTER && it.modifiers == 0.toByte() })

        val left4 = VoiceAgentHidFallback.resolve("trái 4 lần")
        assertEquals(4, left4.size)
        assertTrue(left4.all { it.keyCode == HidConstants.KEY_LEFT })

        val tab2 = VoiceAgentHidFallback.resolve("tab 2 lần")
        assertEquals(2, tab2.size)
        assertTrue(tab2.all { it.keyCode == HidConstants.KEY_TAB })

        val undoTwice = VoiceAgentHidFallback.resolve("xóa hai lần")
        assertEquals(2, undoTwice.size)
        assertTrue(undoTwice.all { it.keyCode == HidConstants.KEY_BACKSPACE })

        val enSpace3 = VoiceAgentHidFallback.resolve("space 3 times")
        assertEquals(3, enSpace3.size)
        assertTrue(enSpace3.all { it.keyCode == HidConstants.KEY_SPACE })

        // Repeat count > 10 is safely clamped to 10; 0 is rejected
        val clamped = VoiceAgentHidFallback.resolve("xóa 25 ký tự")
        assertEquals(10, clamped.size)
        assertTrue(VoiceAgentHidFallback.resolve("xóa 0 ký tự").isEmpty())

        // Non-repeatable chords (like Ctrl+W close tab) must NOT repeat
        assertTrue(VoiceAgentHidFallback.resolve("đóng tab 5 lần").isEmpty())

        // Chained repeat commands work end-to-end
        val chained = VoiceAgentHidFallback.resolve("xóa 2 từ rồi xuống 2 hàng")
        assertEquals(listOf("Ctrl + Backspace", "Ctrl + Backspace", "Enter", "Enter"), chained.map { it.label })
    }

    @Test
    fun `stripVietnameseTones folds diacritics and d-stroke without losing spaces`() {
        assertEquals("can cho dat", VoiceAgentHidFallback.stripVietnameseTones("Cần   cho dắt"))
        assertEquals("chon tat ca", VoiceAgentHidFallback.stripVietnameseTones("Chọn tất cả"))
        assertEquals("dieu khien doi bo go", VoiceAgentHidFallback.stripVietnameseTones("Điều khiển đổi bộ gõ"))
    }

    @Test
    fun `resolves tone-insensitive Vietnamese synonyms and real PhoWhisper mishearings`() {
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("cần cho dắt").single().label)
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("hân đu").single().label)
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("ân đu").single().label)
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("thu hồi").single().label)
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("quay lại").single().label)
        assertEquals("Ctrl + Z", VoiceAgentHidFallback.resolve("bỏ bước vừa rồi").single().label)
        assertEquals("Ctrl + A", VoiceAgentHidFallback.resolve("cân trôn a").single().label)
        assertEquals("Ctrl + A", VoiceAgentHidFallback.resolve("chọn hát").single().label)
        assertEquals("Ctrl + A", VoiceAgentHidFallback.resolve("bôi đen hết").single().label)
        assertEquals("Ctrl + C", VoiceAgentHidFallback.resolve("cân trôn cơ").single().label)
        assertEquals("Ctrl + C", VoiceAgentHidFallback.resolve("cóp pi").single().label)
        assertEquals("Ctrl + V", VoiceAgentHidFallback.resolve("cân trôn về").single().label)
        assertEquals("Ctrl + V", VoiceAgentHidFallback.resolve("dan ra").single().label)
        assertEquals("Ctrl + X", VoiceAgentHidFallback.resolve("cân trôn ích").single().label)
        assertEquals("Ctrl + I", VoiceAgentHidFallback.resolve("cân trôn i").single().label)
        assertEquals("Ctrl + I", VoiceAgentHidFallback.resolve("in nghiêng").single().label)
        assertEquals("Ctrl + Y", VoiceAgentHidFallback.resolve("cân trôn i dài").single().label)
        assertEquals("Ctrl + Y", VoiceAgentHidFallback.resolve("khôi phục thao tác").single().label)
        assertEquals("Ctrl + S", VoiceAgentHidFallback.resolve("cần cho ét").single().label)

        // Repeatable undo/redo with Vietnamese tones & units
        val undo2 = VoiceAgentHidFallback.resolve("thu hồi 2 lần")
        assertEquals(listOf("Ctrl + Z", "Ctrl + Z"), undo2.map { it.label })
        val redo3 = VoiceAgentHidFallback.resolve("lam lai ba lan")
        assertEquals(listOf("Ctrl + Y", "Ctrl + Y", "Ctrl + Y"), redo3.map { it.label })

        // Tone-stripped spoken modifiers
        assertEquals("Ctrl + S", VoiceAgentHidFallback.resolve("con tro s").single().label)
        assertEquals("Win + V", VoiceAgentHidFallback.resolve("uyn do v").single().label)
        assertEquals("Win + E", VoiceAgentHidFallback.resolve("cua so e").single().label)
        assertEquals("Shift + Enter", VoiceAgentHidFallback.resolve("xip enter").single().label)
        assertEquals("Alt + Tab", VoiceAgentHidFallback.resolve("an tab").single().label)

        // Tone-stripped Red safety blocks remain strictly blocked
        assertTrue(VoiceAgentHidFallback.resolve("tat may").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("khoa may").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("xoa vinh vien").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("dong ung dung").isEmpty())
        assertTrue(VoiceAgentHidFallback.resolve("khoi dong lai").isEmpty())
    }
}
