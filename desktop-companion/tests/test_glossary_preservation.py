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


def test_load_config_migrates_deprecated_default_aliases_preserving_custom(tmp_path) -> None:
    import json
    from pockethid_desktop.config import load_config

    cfg_path = tmp_path / "desktop_config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "user_aliases": {
                    "áp": "app",
                    "asen": "Agent",
                    "asian": "Agent",
                    "cái lốc": "cái log",
                    "like option": "Live Caption",
                    "azern": "Agent",
                    "custom_key": "MyCustomTerm",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_config(config_path=cfg_path, env={})
    for bad in ("áp", "asen", "asian", "cái lốc", "like option"):
        assert bad not in loaded.user_aliases
    assert loaded.user_aliases["azern"] == "Agent"
    assert loaded.user_aliases["custom_key"] == "MyCustomTerm"

    # Custom override with same key ("áp" -> "áp suất") MUST be preserved
    cfg_path.write_text(
        json.dumps({"user_aliases": {"áp": "áp suất"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    loaded_custom = load_config(config_path=cfg_path, env={})
    assert loaded_custom.user_aliases["áp"] == "áp suất"


def test_user_readded_deprecated_alias_after_migration_is_preserved(tmp_path) -> None:
    from pockethid_desktop.config import CURRENT_GLOSSARY_MIGRATION_VERSION, load_config, save_config

    cfg_path = tmp_path / "desktop_config.json"
    cfg = load_config(config_path=cfg_path, env={})
    assert cfg.glossary_migration_version == CURRENT_GLOSSARY_MIGRATION_VERSION

    # User explicitly re-adds "áp" -> "app" after migration already ran
    cfg.user_aliases["áp"] = "app"
    save_config(cfg, config_path=cfg_path)

    reloaded = load_config(config_path=cfg_path, env={})
    assert reloaded.user_aliases["áp"] == "app"


def test_merge_glossary_sync_blocks_old_phone_defaults_but_allows_migrated_peer(tmp_path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import CURRENT_GLOSSARY_MIGRATION_VERSION, DesktopConfig

    cfg = DesktopConfig(
        glossary_migration_version=CURRENT_GLOSSARY_MIGRATION_VERSION,
        glossary_updated_at=100,
    )
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=MagicMock(),
        injector=MagicMock(),
        config_path=tmp_path / "desktop_config.json",
    )

    # 1. Old phone pushes stale defaults with newer timestamp (no migration_version)
    ctrl.merge_glossary_sync(
        {
            "updated_at": 200,
            "user_aliases": {
                "áp": "app",
                "asen": "Agent",
                "asian": "Agent",
                "cái lốc": "cái log",
                "like option": "Live Caption",
                "azern": "Agent",
            },
        },
        persist=False,
    )
    for bad in ("áp", "asen", "asian", "cái lốc", "like option"):
        assert bad not in ctrl.config.user_aliases
    assert ctrl.config.user_aliases["azern"] == "Agent"
    # Stripping deprecated aliases from legacy payload bumps updated_at > incoming_ts
    # so Android immediately pulls the cleaned glossary instead of seeing in_sync.
    assert ctrl.config.glossary_updated_at == 201

    # 2. Migrated peer explicitly sending migration_version >= 1 keeps deliberate choice
    ctrl.merge_glossary_sync(
        {
            "updated_at": 300,
            "migration_version": CURRENT_GLOSSARY_MIGRATION_VERSION,
            "user_aliases": {"áp": "app"},
        },
        persist=False,
    )
    assert ctrl.config.user_aliases["áp"] == "app"
