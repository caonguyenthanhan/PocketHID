"""Regression tests ensuring default glossary never corrupts valid technical or everyday prose."""

from __future__ import annotations

import pytest

from pockethid_desktop.context_glossary import DEFAULT_USER_ALIASES, PersonalGlossary


@pytest.mark.parametrize(
    "valid_text",
    [
        "Bảo vệ sụt áp và mất áp",
        "MBA nâng áp và bộ điều áp dưới tải",
        "Rơ le kém áp",
        "Đo nồng độ asen trong nước",
        "Asian food",
        "Cái lốc máy",
        "I like option B",
        "Huyết áp cao và điện áp trung thế",
    ],
)
def test_default_glossary_preserves_valid_prose(valid_text: str) -> None:
    glossary = PersonalGlossary(aliases=dict(DEFAULT_USER_ALIASES), enabled=True)
    assert glossary.apply(valid_text) == valid_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("mở azern", "mở Agent"),
        ("dùng tini ai", "dùng Tiny AI"),
        ("ghim trên thanh tát ba", "ghim trên thanh taskbar"),
        ("chỗ quý ghệ windows", "chỗ widget windows"),
        ("bấm nút lu", "bấm nút Lưu"),
        ("tăng độ chính xét", "tăng độ chính xác"),
        ("sửa file rét mây", "sửa file README"),
    ],
)
def test_default_glossary_fixes_unambiguous_aliases(raw: str, expected: str) -> None:
    glossary = PersonalGlossary(aliases=dict(DEFAULT_USER_ALIASES), enabled=True)
    assert glossary.apply(raw) == expected
