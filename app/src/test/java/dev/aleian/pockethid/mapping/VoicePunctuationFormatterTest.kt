package dev.aleian.pockethid.mapping

import org.junit.Assert.assertEquals
import org.junit.Test

class VoicePunctuationFormatterTest {

    @Test
    fun `converts Vietnamese spoken punctuation, newlines, bullets, quotes and auto-capitalizes`() {
        assertEquals(
            "hôm nay trời đẹp, đi cà phê.\nNhớ mang áo mưa",
            VoicePunctuationFormatter.format("hôm nay trời đẹp phẩy đi cà phê chấm xuống hàng nhớ mang áo mưa")
        )
        assertEquals(
            "bạn ăn cơm chưa? Ngon quá!",
            VoicePunctuationFormatter.format("bạn ăn cơm chưa hỏi chấm ngon quá chấm than")
        )
        assertEquals(
            "đoạn một.\n\nĐoạn hai",
            VoicePunctuationFormatter.format("đoạn một chấm đoạn mới đoạn hai")
        )
        assertEquals(
            "\"xin chào\" (bản nháp)",
            VoicePunctuationFormatter.format("mở ngoặc kép xin chào đóng ngoặc kép mở ngoặc bản nháp đóng ngoặc")
        )
        assertEquals(
            "danh sách:\n- Mua sữa\n- Mua bánh",
            VoicePunctuationFormatter.format("danh sách hai chấm gạch đầu dòng mua sữa gạch đầu dòng mua bánh")
        )
    }

    @Test
    fun `protects Vietnamese compound words from false-positive punctuation`() {
        assertEquals(
            "tôi đi chấm công và chấm điểm bài kiểm tra",
            VoicePunctuationFormatter.format("tôi đi chấm công và chấm điểm bài kiểm tra")
        )
        assertEquals(
            "cho thêm nước chấm và muối chấm",
            VoicePunctuationFormatter.format("cho thêm nước chấm và muối chấm")
        )
        assertEquals(
            "anh ấy phẩy tay nhẹ",
            VoicePunctuationFormatter.format("anh ấy phẩy tay nhẹ")
        )
        assertEquals(
            "xe tải đang xuống hàng hóa ở kho",
            VoicePunctuationFormatter.format("xe tải đang xuống hàng hóa ở kho")
        )
    }

    @Test
    fun `TextInjector formatDictationText respects inline punctuation toggle and trailing space`() {
        assertEquals(
            "xin chào,\nCảm ơn ",
            TextInjector.formatDictationText(
                rawText = "xin chào phẩy xuống hàng cảm ơn",
                appendTrailingSpace = true,
                applyInlinePunctuation = true
            )
        )
        assertEquals(
            "xin chào phẩy xuống hàng cảm ơn ",
            TextInjector.formatDictationText(
                rawText = "xin chào phẩy xuống hàng cảm ơn",
                appendTrailingSpace = true,
                applyInlinePunctuation = false
            )
        )
    }
}
