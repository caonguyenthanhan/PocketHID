"""Regression tests preventing Tiny AI from leaking Context Window prompt headers."""

from __future__ import annotations

from pockethid_desktop.tiny_ai_editor import validate_ai_edit


def test_validate_ai_edit_rejects_leaked_context_window_header() -> None:
    original = "Tôi cần kiểm tra tại sao hệ thống bị lỗi ở bước này."
    leaked = (
        "Ứng dụng: PocketHID - Antigravity IDE - STT_MISHEARING_LOG.md | "
        "Từ khóa chuyên ngành: Tiny LLM, Context Window, Live Caption"
    )
    assert validate_ai_edit(original, leaked) is None


def test_validate_ai_edit_allows_context_words_if_present_in_original() -> None:
    original = "Ứng dụng: PocketHID đang chạy tốt."
    edited = "Ứng dụng: PocketHID đang chạy rất tốt."
    assert validate_ai_edit(original, edited) == edited
