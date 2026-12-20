"""Regression tests preventing Tiny AI from leaking Context Window prompt headers."""

from __future__ import annotations

import pytest

from pockethid_desktop.tiny_ai_editor import validate_ai_edit


@pytest.mark.parametrize(
    ("original", "leaked"),
    [
        (
            "Tôi cần kiểm tra tại sao hệ thống bị lỗi ngay bước này khi xử lý dữ liệu dài.",
            "Ứng dụng: PocketHID IDE | Từ khóa chuyên ngành: Python, Kotlin, Tiny LLM, Windows",
        ),
        (
            "Tôi cần kiểm tra tại sao hệ thống bị lỗi ngay bước này khi xử lý câu trước.",
            "Mạch câu trước: Tôi đang nói về cách sửa lỗi đồng bộ giữa hai thiết bị ngay.",
        ),
        (
            "Tôi cần kiểm tra tại sao hệ thống bị lỗi ngay bước này khi đang ghi âm lại.",
            "Ngữ cảnh hiện tại: PocketHID đang mở trong cửa sổ làm việc chính trên máy.",
        ),
    ],
)
def test_validate_ai_edit_rejects_leaked_context_window_header(original: str, leaked: str) -> None:
    # Ensure ratio is strictly inside [0.45, 1.85] so the marker filter itself is exercised
    ratio = len(leaked) / len(original)
    assert 0.45 <= ratio <= 1.85, f"Test setup ratio out of range: {ratio:.2f}"
    assert validate_ai_edit(original, leaked) is None


def test_validate_ai_edit_allows_context_words_if_present_in_original() -> None:
    original = "Ứng dụng: PocketHID đang chạy tốt."
    edited = "Ứng dụng: PocketHID đang chạy rất tốt."
    assert validate_ai_edit(original, edited) == edited
