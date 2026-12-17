"""Unit tests for DesktopConfig validation, persistence, and env overrides."""

from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from pockethid_desktop.config import (
    DEFAULT_WHISPER_MODEL,
    DesktopConfig,
    PHOWHISPER_LARGE_MODEL,
    PHOWHISPER_MEDIUM_MODEL,
    PHOWHISPER_SMALL_MODEL,
    RECOMMENDED_WHISPER_MODELS,
    load_config,
    save_config,
)


def test_default_config_values_and_bind_host() -> None:
    cfg = DesktopConfig()
    assert cfg.hotkey == "ctrl+alt+space"
    assert cfg.language == "vi"
    assert cfg.mic_source == "auto"
    assert cfg.stt_backend == "faster_whisper"
    assert cfg.whisper_model == PHOWHISPER_SMALL_MODEL
    assert DEFAULT_WHISPER_MODEL == "mad1999/pho-whisper-small-ct2"
    assert RECOMMENDED_WHISPER_MODELS == (
        PHOWHISPER_SMALL_MODEL,
        PHOWHISPER_MEDIUM_MODEL,
        PHOWHISPER_LARGE_MODEL,
        "large-v3",
        "large-v3-turbo",
        "medium",
        "small",
        "base",
    )
    assert cfg.audio_input_device == ""
    assert cfg.append_trailing_space is True
    assert cfg.bluetooth_bridge_enabled is True
    assert cfg.lan_enabled is True
    assert cfg.lan_bind_host == "0.0.0.0"
    assert cfg.lan_port == 8765
    assert cfg.discovery_port == 8766


def test_lan_enabled_defaults_bind_host_to_all_interfaces() -> None:
    cfg = DesktopConfig(lan_enabled=True)
    assert cfg.lan_bind_host == "0.0.0.0"

    cfg.set_lan_enabled(False)
    assert cfg.lan_enabled is False
    assert cfg.lan_bind_host == "127.0.0.1"

    cfg.set_lan_enabled(True)
    assert cfg.lan_enabled is True
    assert cfg.lan_bind_host == "0.0.0.0"

    cfg_disabled = DesktopConfig(lan_enabled=False)
    assert cfg_disabled.lan_bind_host == "127.0.0.1"


def test_save_and_load_generates_strong_hex_token(tmp_path: Path) -> None:
    cfg_path = tmp_path / "nested" / "desktop_config.json"
    cfg = DesktopConfig(
        language="en",
        whisper_model="base",
        mic_source="phone",
        audio_input_device="Microphone Array [Windows WASAPI]",
    )
    assert cfg.lan_token == ""

    saved = save_config(cfg, config_path=cfg_path)
    assert cfg_path.exists()
    assert re.fullmatch(r"[0-9a-f]{32}", saved.lan_token)

    reloaded = load_config(config_path=cfg_path, env={})
    assert reloaded.language == "en"
    assert reloaded.whisper_model == "base"
    assert reloaded.mic_source == "phone"
    assert reloaded.audio_input_device == "Microphone Array [Windows WASAPI]"
    assert reloaded.discovery_port == 8766
    assert reloaded.lan_token == saved.lan_token


def test_backward_compatible_with_v1_1_config_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "legacy_config.json"
    legacy_payload = {
        "hotkey": "ctrl+alt+space",
        "language": "vi",
        "lan_enabled": False,
        "lan_bind_host": "127.0.0.1",
        "lan_port": 8765,
        "lan_token": "0123456789abcdef0123456789abcdef",
    }
    cfg_path.write_text(json.dumps(legacy_payload), encoding="utf-8")

    loaded = load_config(config_path=cfg_path, env={})
    assert loaded.lan_enabled is False
    assert loaded.lan_bind_host == "127.0.0.1"
    assert loaded.mic_source == "auto"
    assert loaded.discovery_port == 8766
    assert loaded.append_trailing_space is True
    assert loaded.bluetooth_bridge_enabled is True


def test_load_config_handles_utf8_bom_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "bom_config.json"
    payload = {
        "hotkey": "ctrl+alt+space",
        "language": "vi",
        "append_trailing_space": False,
        "bluetooth_bridge_enabled": True,
        "lan_token": "abcdef0123456789abcdef0123456789",
    }
    raw_with_bom = b"\xef\xbb\xbf" + json.dumps(payload, ensure_ascii=False).encode("utf-8")
    cfg_path.write_bytes(raw_with_bom)

    loaded = load_config(config_path=cfg_path, env={})
    assert loaded.language == "vi"
    assert loaded.append_trailing_space is False
    assert loaded.bluetooth_bridge_enabled is True
    assert loaded.lan_token == "abcdef0123456789abcdef0123456789"


def test_env_overrides_take_precedence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "desktop_config.json"
    save_config(DesktopConfig(language="vi", lan_enabled=False), config_path=cfg_path)

    env = {
        "POCKETHID_HOTKEY": "ctrl+shift+space",
        "POCKETHID_LANGUAGE": "auto",
        "POCKETHID_MIC_SOURCE": "pc",
        "POCKETHID_STT_BACKEND": "openai_compatible",
        "POCKETHID_WHISPER_MODEL": "medium",
        "POCKETHID_AUDIO_INPUT_DEVICE": "USB Mic",
        "POCKETHID_LAN_ENABLED": "true",
        "POCKETHID_BLUETOOTH_ENABLED": "false",
        "POCKETHID_APPEND_TRAILING_SPACE": "false",
        "POCKETHID_LAN_PORT": "9876",
        "POCKETHID_DISCOVERY_PORT": "9877",
        "POCKETHID_API_KEY": "sk-test-secret",
        "POCKETHID_API_BASE_URL": "https://api.groq.com/openai/v1",
    }
    loaded = load_config(config_path=cfg_path, env=env)
    assert loaded.hotkey == "ctrl+shift+space"
    assert loaded.language == "auto"
    assert loaded.mic_source == "pc"
    assert loaded.stt_backend == "openai_compatible"
    assert loaded.whisper_model == "medium"
    assert loaded.audio_input_device == "USB Mic"
    assert loaded.lan_enabled is True
    assert loaded.bluetooth_bridge_enabled is False
    assert loaded.append_trailing_space is False
    assert loaded.lan_bind_host == "0.0.0.0"
    assert loaded.lan_port == 9876
    assert loaded.discovery_port == 9877
    assert loaded.api_key == "sk-test-secret"
    assert loaded.api_base_url == "https://api.groq.com/openai/v1"

    safe = loaded.to_safe_dict()
    assert safe["api_key"] == "***"
    assert "sk-test-secret" not in json.dumps(safe)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lan_port": 80},
        {"lan_port": 70000},
        {"lan_port": True},
        {"discovery_port": 80},
        {"discovery_port": 70000},
        {"discovery_port": False},
        {"mic_source": "bluetooth"},
        {"max_record_seconds": 4},
        {"max_record_seconds": 121},
        {"max_record_seconds": False},
        {"stt_backend": "whisper_cpp"},
        {"language": "fr"},
        {"hotkey": "   "},
        {"api_base_url": "ftp://invalid.example.com"},
        {"append_trailing_space": "yes"},
        {"bluetooth_bridge_enabled": 1},
        {"audio_input_device": 123},
    ],
)
def test_invalid_config_raises_value_error(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        DesktopConfig(**kwargs)  # type: ignore[arg-type]


def test_malformed_json_file_raises_value_error(tmp_path: Path) -> None:
    bad_path = tmp_path / "broken.json"
    bad_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Failed to parse config file"):
        load_config(config_path=bad_path, env={})


def test_invalid_boolean_env_raises_value_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="POCKETHID_LAN_ENABLED"):
        load_config(
            config_path=tmp_path / "missing.json",
            env={"POCKETHID_LAN_ENABLED": "maybe"},
        )
