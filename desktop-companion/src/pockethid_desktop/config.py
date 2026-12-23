"""Configuration management for PocketHID Desktop Companion.

Handles loading, strict validation, environment variable overrides, and atomic
persistence of ``~/.pockethid/desktop_config.json``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import secrets
import socket
from typing import Any, Mapping

from pockethid_desktop.context_glossary import (
    BUILTIN_GLOSSARY_PACKS,
    DEFAULT_ENABLED_GLOSSARY_PACKS,
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
)

VALID_STT_BACKENDS: frozenset[str] = frozenset(
    {"faster_whisper", "sherpa_zipformer", "openai_compatible"}
)
VALID_LANGUAGES: frozenset[str] = frozenset({"vi", "en", "auto"})
VALID_MIC_SOURCES: frozenset[str] = frozenset({"auto", "phone", "pc"})
TINY_AI_MODES: frozenset[str] = frozenset({"off", "patch", "format", "polish"})
TINY_AI_SMALL_MODEL: str = "jncraton/Qwen2.5-0.5B-Instruct-ct2-int8"
TINY_AI_MEDIUM_MODEL: str = "jncraton/Qwen2.5-1.5B-Instruct-ct2-int8"
RECOMMENDED_TINY_AI_MODELS: tuple[str, ...] = (
    TINY_AI_SMALL_MODEL,
    TINY_AI_MEDIUM_MODEL,
)
AUDIO_DUCK_MODES: frozenset[str] = frozenset({"keep", "duck", "mute"})
DEFAULT_AUDIO_DUCK_MODE: str = "keep"
DEFAULT_AUDIO_DUCK_EXCLUDE_HEADPHONES: bool = True
CURRENT_GLOSSARY_MIGRATION_VERSION: int = 1

DEFAULT_TINY_AI_MODE: str = "off"
DEFAULT_TINY_AI_MODEL: str = TINY_AI_SMALL_MODEL

PHOWHISPER_SMALL_MODEL: str = "mad1999/pho-whisper-small-ct2"
PHOWHISPER_MEDIUM_MODEL: str = "mad1999/pho-whisper-medium-ct2"
PHOWHISPER_LARGE_MODEL: str = "mad1999/pho-whisper-large-ct2"

RECOMMENDED_WHISPER_MODELS: tuple[str, ...] = (
    PHOWHISPER_SMALL_MODEL,
    PHOWHISPER_MEDIUM_MODEL,
    PHOWHISPER_LARGE_MODEL,
    "large-v3",
    "large-v3-turbo",
    "medium",
    "small",
    "base",
)

MIN_PORT: int = 1024
MAX_PORT: int = 65535
MIN_RECORD_SECONDS: int = 5
MAX_RECORD_SECONDS: int = 120
MIN_SAMPLE_RATE: int = 8000
MAX_SAMPLE_RATE: int = 48000

DEFAULT_HOTKEY: str = "ctrl+alt+space"
DEFAULT_AGENT_HOTKEY: str = "ctrl+alt+a"
DEFAULT_LANGUAGE: str = "vi"
DEFAULT_MIC_SOURCE: str = "auto"
DEFAULT_STT_BACKEND: str = "faster_whisper"
DEFAULT_WHISPER_MODEL: str = PHOWHISPER_SMALL_MODEL
DEFAULT_WHISPER_DEVICE: str = "auto"
DEFAULT_WHISPER_COMPUTE_TYPE: str = "int8"
DEFAULT_WHISPER_INITIAL_PROMPT: str = (
    "Tiếng Việt có dấu chuẩn xác, xen thuật ngữ tiếng Anh: "
    "test, PC, laptop, API, GitHub, Bluetooth, Wi-Fi, PocketHID."
)
DEFAULT_MAX_RECORD_SECONDS: int = 45
DEFAULT_SAMPLE_RATE: int = 16000
DEFAULT_LAN_PORT: int = 8765
DEFAULT_DISCOVERY_PORT: int = 8766
DEFAULT_API_BASE_URL: str = "https://api.openai.com/v1"
DEFAULT_API_MODEL: str = "whisper-1"

_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_FALSY_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})


def default_config_path() -> Path:
    """Return the default configuration file path under the user's home directory."""
    return Path.home() / ".pockethid" / "desktop_config.json"


def default_log_path() -> Path:
    """Return the default rotating log file path (respecting ``POCKETHID_LOG_PATH``)."""
    env_override = os.environ.get("POCKETHID_LOG_PATH", "").strip()
    if env_override:
        return Path(env_override)
    return Path.home() / ".pockethid" / "desktop.log"


def default_stats_path() -> Path:
    """Return the default persistent usage/ROI stats JSON path."""
    return Path.home() / ".pockethid" / "usage_stats.json"


def generate_lan_token() -> str:
    """Generate a cryptographically strong 32-character lowercase hex token."""
    return secrets.token_hex(16)


def get_local_lan_ip() -> str:
    """Best-effort detection of this PC's primary LAN IPv4 address.

    Does not transmit network packets; falls back to ``127.0.0.1`` when offline.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return str(ip) if ip else "127.0.0.1"
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _parse_bool(value: str, env_name: str) -> bool:
    normalized = value.strip().lower()
    if normalized in _TRUTHY_VALUES:
        return True
    if normalized in _FALSY_VALUES:
        return False
    raise ValueError(
        f"Invalid boolean value {value!r} for {env_name}; expected true/false or 1/0."
    )


def _parse_int(value: str, env_name: str) -> int:
    try:
        return int(value.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer value {value!r} for {env_name}.") from exc


def _validate_strict_int(value: Any, field_name: str, minimum: int, maximum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer, got {type(value).__name__}.")
    if not (minimum <= value <= maximum):
        raise ValueError(
            f"{field_name} must be between {minimum} and {maximum}, got {value}."
        )


@dataclass
class DesktopConfig:
    """Validated runtime configuration for PocketHID Desktop Companion.

    Attributes:
        hotkey: Windows global hotkey combo to toggle mic recording.
        language: Transcription language (``"vi"``, ``"en"``, or ``"auto"``).
        mic_source: Active microphone source preference (``"auto"``, ``"phone"``, ``"pc"``).
            ``"auto"`` automatically uses the connected Android Phone Mic if armed,
            falling back seamlessly to the PC microphone.
        stt_backend: Speech-to-text backend (``"faster_whisper"`` or ``"openai_compatible"``).
        whisper_model: Model name or CTranslate2 HuggingFace repo passed to
            ``faster-whisper`` (default ``"mad1999/pho-whisper-small-ct2"``).
        whisper_device: Compute device for ``faster-whisper`` (``"auto"``, ``"cpu"``, ``"cuda"``).
        whisper_compute_type: Quantization mode for ``faster-whisper`` (e.g. ``"int8"``).
        audio_input_device: Optional PC microphone device name or index (empty string
            uses the Windows default input microphone).
        max_record_seconds: Hard upper limit per recording session in seconds (5..120).
        sample_rate: Microphone capture sample rate in Hz (default 16000).
        auto_voice_commands: Whether to interpret recognized VI/EN voice commands.
        append_trailing_space: Whether to append a trailing space after dictated text
            (defaults to ``True`` in v1.4.0 to prevent glued words across utterances).
        show_floating_pill: Whether to display the non-activating floating mic pill.
        bluetooth_bridge_enabled: Toggle for the zero-setup Windows Bluetooth RFCOMM
            voice bridge (defaults to ``True`` in v1.4.0).
        lan_enabled: Toggle for the token-authenticated local HTTP LAN bridge
            (defaults to ``True`` for Wi-Fi fallback).
        lan_bind_host: Host/IP to bind the LAN server (defaults to ``0.0.0.0`` when
            enabled or ``127.0.0.1`` when disabled).
        lan_port: TCP port for the LAN HTTP bridge (1024..65535).
        discovery_port: UDP port for local-LAN discovery responder (1024..65535).
        lan_token: Shared secret required in ``X-PocketHID-Token`` header.
        api_base_url: Base URL for OpenAI-compatible ``/audio/transcriptions`` fallback.
        api_key: API key for OpenAI-compatible STT fallback (never hardcoded).
        api_model: Remote transcription model name for OpenAI-compatible STT fallback.
    """

    hotkey: str = DEFAULT_HOTKEY
    agent_hotkey: str = DEFAULT_AGENT_HOTKEY
    agent_ai_fallback: bool = False
    agent_macros: dict[str, str] = field(default_factory=dict)
    glossary_enabled: bool = True
    domain_context_enabled: bool = True
    glossary_migration_version: int = 0
    enabled_glossary_packs: list[str] = field(
        default_factory=lambda: list(DEFAULT_ENABLED_GLOSSARY_PACKS)
    )
    custom_glossary_packs: list[dict[str, Any]] = field(default_factory=list)
    user_keywords: list[str] = field(default_factory=lambda: list(DEFAULT_USER_KEYWORDS))
    user_aliases: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_USER_ALIASES))
    glossary_updated_at: int = 0
    language: str = DEFAULT_LANGUAGE
    mic_source: str = DEFAULT_MIC_SOURCE
    stt_backend: str = DEFAULT_STT_BACKEND
    whisper_model: str = DEFAULT_WHISPER_MODEL
    whisper_device: str = DEFAULT_WHISPER_DEVICE
    whisper_compute_type: str = DEFAULT_WHISPER_COMPUTE_TYPE
    whisper_initial_prompt: str = DEFAULT_WHISPER_INITIAL_PROMPT
    audio_input_device: str = ""
    max_record_seconds: int = DEFAULT_MAX_RECORD_SECONDS
    sample_rate: int = DEFAULT_SAMPLE_RATE
    auto_voice_commands: bool = True
    inline_voice_punctuation: bool = True
    append_trailing_space: bool = True
    live_type_enabled: bool = False
    live_type_allow_unverified_apps: bool = False
    streaming_vad_enabled: bool = True
    streaming_pause_ms: int = 950
    streaming_preview_interval_ms: int = 1500
    tiny_ai_mode: str = DEFAULT_TINY_AI_MODE
    tiny_ai_model: str = TINY_AI_SMALL_MODEL
    eval_logging_enabled: bool = False
    audio_duck_mode: str = DEFAULT_AUDIO_DUCK_MODE
    audio_duck_exclude_headphones: bool = DEFAULT_AUDIO_DUCK_EXCLUDE_HEADPHONES
    show_floating_pill: bool = True
    bluetooth_bridge_enabled: bool = True
    lan_enabled: bool = True
    lan_bind_host: str = ""
    lan_port: int = DEFAULT_LAN_PORT
    discovery_port: int = DEFAULT_DISCOVERY_PORT
    lan_token: str = ""
    api_base_url: str = DEFAULT_API_BASE_URL
    api_key: str = ""
    api_model: str = DEFAULT_API_MODEL

    def __post_init__(self) -> None:
        self.hotkey = self.hotkey.strip()
        if not isinstance(self.agent_hotkey, str):
            raise ValueError(
                f"agent_hotkey must be a string, got {type(self.agent_hotkey).__name__}."
            )
        self.agent_hotkey = self.agent_hotkey.strip()
        if not isinstance(self.agent_macros, dict):
            raise ValueError(
                f"agent_macros must be a dict, got {type(self.agent_macros).__name__}."
            )
        self.agent_macros = {
            str(k).strip().lower(): str(v).strip().lower()
            for k, v in self.agent_macros.items()
            if str(k).strip() and str(v).strip()
        }
        if not isinstance(self.enabled_glossary_packs, list):
            raise ValueError(
                "enabled_glossary_packs must be a list, "
                f"got {type(self.enabled_glossary_packs).__name__}."
            )
        seen_packs: set[str] = set()
        clean_packs: list[str] = []
        for pid in self.enabled_glossary_packs:
            norm_pid = str(pid or "").strip().lower()
            if norm_pid in BUILTIN_GLOSSARY_PACKS and norm_pid not in seen_packs:
                seen_packs.add(norm_pid)
                clean_packs.append(norm_pid)
        self.enabled_glossary_packs = clean_packs
        if not isinstance(self.custom_glossary_packs, list):
            raise ValueError(
                "custom_glossary_packs must be a list, "
                f"got {type(self.custom_glossary_packs).__name__}."
            )
        clean_custom: list[dict[str, Any]] = []
        seen_cids: set[str] = set()
        for raw_pack in self.custom_glossary_packs[:20]:
            if not isinstance(raw_pack, Mapping):
                continue
            cid = str(raw_pack.get("id") or "").strip().lower()[:48]
            cname = " ".join(str(raw_pack.get("name") or "").strip().split())[:60]
            if not cid or not cname or cid in seen_cids:
                continue
            seen_cids.add(cid)
            raw_kws = raw_pack.get("keywords")
            kws: list[str] = []
            if isinstance(raw_kws, list):
                seen_pk: set[str] = set()
                for kw in raw_kws[:60]:
                    item = " ".join(str(kw or "").strip().split())[:60]
                    if item and item.lower() not in seen_pk:
                        seen_pk.add(item.lower())
                        kws.append(item)
            raw_als = raw_pack.get("aliases")
            als: dict[str, str] = {}
            if isinstance(raw_als, Mapping):
                for rk, rv in list(raw_als.items())[:80]:
                    sk = str(rk or "").strip().lower()[:80]
                    sv = str(rv or "").strip()[:80]
                    if sk and sv:
                        als[sk] = sv
            clean_custom.append(
                {
                    "id": cid,
                    "name": cname,
                    "enabled": bool(raw_pack.get("enabled", True)),
                    "keywords": kws,
                    "aliases": als,
                }
            )
        self.custom_glossary_packs = clean_custom
        if not isinstance(self.user_keywords, list):
            raise ValueError(
                f"user_keywords must be a list, got {type(self.user_keywords).__name__}."
            )
        seen_kw: set[str] = set()
        clean_kw: list[str] = []
        for kw in self.user_keywords:
            item = " ".join(str(kw).strip().split())
            if item and item.lower() not in seen_kw:
                seen_kw.add(item.lower())
                clean_kw.append(item)
        self.user_keywords = clean_kw[:80]
        if not isinstance(self.user_aliases, dict):
            raise ValueError(
                f"user_aliases must be a dict, got {type(self.user_aliases).__name__}."
            )
        self.user_aliases = {
            str(k).strip().lower()[:80]: str(v).strip()[:80]
            for k, v in self.user_aliases.items()
            if str(k).strip() and str(v).strip()
        }
        if len(self.user_aliases) > 150:
            self.user_aliases = dict(list(self.user_aliases.items())[:150])
        if isinstance(self.glossary_updated_at, bool) or not isinstance(
            self.glossary_updated_at, int
        ):
            raise ValueError(
                "glossary_updated_at must be a non-negative integer, "
                f"got {type(self.glossary_updated_at).__name__}."
            )
        if self.glossary_updated_at < 0:
            self.glossary_updated_at = 0
        self.language = self.language.strip().lower()
        self.mic_source = self.mic_source.strip().lower()
        self.stt_backend = self.stt_backend.strip().lower()
        self.whisper_model = self.whisper_model.strip()
        self.whisper_device = self.whisper_device.strip()
        self.whisper_compute_type = self.whisper_compute_type.strip()
        if not isinstance(self.whisper_initial_prompt, str):
            raise ValueError(
                "whisper_initial_prompt must be a string, "
                f"got {type(self.whisper_initial_prompt).__name__}."
            )
        self.whisper_initial_prompt = self.whisper_initial_prompt.strip()
        if not isinstance(self.audio_input_device, str):
            raise ValueError(
                f"audio_input_device must be a string, got {type(self.audio_input_device).__name__}."
            )
        self.audio_input_device = self.audio_input_device.strip()
        if not isinstance(self.tiny_ai_mode, str):
            raise ValueError(
                f"tiny_ai_mode must be a string, got {type(self.tiny_ai_mode).__name__}."
            )
        self.tiny_ai_mode = self.tiny_ai_mode.strip().lower()
        if not isinstance(self.tiny_ai_model, str):
            raise ValueError(
                f"tiny_ai_model must be a string, got {type(self.tiny_ai_model).__name__}."
            )
        self.tiny_ai_model = self.tiny_ai_model.strip()
        if not isinstance(self.audio_duck_mode, str):
            raise ValueError(
                f"audio_duck_mode must be a string, got {type(self.audio_duck_mode).__name__}."
            )
        self.audio_duck_mode = self.audio_duck_mode.strip().lower()
        self.lan_bind_host = self.lan_bind_host.strip()
        self.lan_token = self.lan_token.strip()
        self.api_base_url = self.api_base_url.strip().rstrip("/")
        self.api_key = self.api_key.strip()
        self.api_model = self.api_model.strip()

        if not self.lan_bind_host:
            self.lan_bind_host = "0.0.0.0" if self.lan_enabled else "127.0.0.1"

        self.validate()

    def validate(self) -> None:
        """Validate all configuration invariants, raising ValueError on violation."""
        if not self.hotkey:
            raise ValueError("hotkey must not be empty.")
        if not self.agent_hotkey:
            raise ValueError("agent_hotkey must not be empty.")
        if self.agent_hotkey.lower() == self.hotkey.lower():
            raise ValueError("agent_hotkey must differ from hotkey.")
        if self.language not in VALID_LANGUAGES:
            raise ValueError(
                f"language must be one of {sorted(VALID_LANGUAGES)}, got {self.language!r}."
            )
        if self.mic_source not in VALID_MIC_SOURCES:
            raise ValueError(
                f"mic_source must be one of {sorted(VALID_MIC_SOURCES)}, "
                f"got {self.mic_source!r}."
            )
        if self.stt_backend not in VALID_STT_BACKENDS:
            raise ValueError(
                f"stt_backend must be one of {sorted(VALID_STT_BACKENDS)}, "
                f"got {self.stt_backend!r}."
            )
        if not self.whisper_model:
            raise ValueError("whisper_model must not be empty.")
        if not self.whisper_device:
            raise ValueError("whisper_device must not be empty.")
        if not self.whisper_compute_type:
            raise ValueError("whisper_compute_type must not be empty.")
        if not isinstance(self.whisper_initial_prompt, str):
            raise ValueError(
                "whisper_initial_prompt must be a string, "
                f"got {type(self.whisper_initial_prompt).__name__}."
            )
        if not isinstance(self.audio_input_device, str):
            raise ValueError(
                f"audio_input_device must be a string, got {type(self.audio_input_device).__name__}."
            )
        _validate_strict_int(
            self.max_record_seconds,
            "max_record_seconds",
            MIN_RECORD_SECONDS,
            MAX_RECORD_SECONDS,
        )
        _validate_strict_int(
            self.sample_rate,
            "sample_rate",
            MIN_SAMPLE_RATE,
            MAX_SAMPLE_RATE,
        )
        _validate_strict_int(self.lan_port, "lan_port", MIN_PORT, MAX_PORT)
        _validate_strict_int(
            self.streaming_pause_ms, "streaming_pause_ms", 300, 2500
        )
        _validate_strict_int(
            self.streaming_preview_interval_ms,
            "streaming_preview_interval_ms",
            400,
            5000,
        )
        _validate_strict_int(
            self.discovery_port, "discovery_port", MIN_PORT, MAX_PORT
        )
        for bool_name in (
            "auto_voice_commands",
            "inline_voice_punctuation",
            "append_trailing_space",
            "live_type_enabled",
            "live_type_allow_unverified_apps",
            "streaming_vad_enabled",
            "agent_ai_fallback",
            "eval_logging_enabled",
            "audio_duck_exclude_headphones",
            "glossary_enabled",
            "domain_context_enabled",
            "show_floating_pill",
            "bluetooth_bridge_enabled",
            "lan_enabled",
        ):
            if not isinstance(getattr(self, bool_name), bool):
                raise ValueError(f"{bool_name} must be a boolean.")
        if self.tiny_ai_mode not in TINY_AI_MODES:
            raise ValueError(
                f"tiny_ai_mode must be one of {sorted(TINY_AI_MODES)}, "
                f"got {self.tiny_ai_mode!r}."
            )
        if not self.tiny_ai_model:
            raise ValueError("tiny_ai_model must not be empty.")
        if self.audio_duck_mode not in AUDIO_DUCK_MODES:
            raise ValueError(
                f"audio_duck_mode must be one of {sorted(AUDIO_DUCK_MODES)}, "
                f"got {self.audio_duck_mode!r}."
            )
        if not self.lan_bind_host:
            raise ValueError("lan_bind_host must not be empty.")
        if not (
            self.api_base_url.startswith("http://")
            or self.api_base_url.startswith("https://")
        ):
            raise ValueError(
                f"api_base_url must start with http:// or https://, got {self.api_base_url!r}."
            )
        if not self.api_model:
            raise ValueError("api_model must not be empty.")

    def ensure_lan_token(self) -> str:
        """Ensure ``lan_token`` is populated with a strong 32-char hex secret."""
        if not self.lan_token:
            self.lan_token = generate_lan_token()
        return self.lan_token

    def set_lan_enabled(self, enabled: bool) -> None:
        """Update ``lan_enabled`` and adjust default loopback/wildcard bind host."""
        self.lan_enabled = bool(enabled)
        if self.lan_enabled and self.lan_bind_host == "127.0.0.1":
            self.lan_bind_host = "0.0.0.0"
        elif not self.lan_enabled and self.lan_bind_host == "0.0.0.0":
            self.lan_bind_host = "127.0.0.1"
        self.validate()

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a JSON-compatible dictionary."""
        return asdict(self)

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize configuration with secret fields masked for logs/diagnostics."""
        data = self.to_dict()
        data["api_key"] = "***" if self.api_key else ""
        data["lan_token"] = (
            f"{self.lan_token[:4]}...{self.lan_token[-4:]}"
            if len(self.lan_token) >= 8
            else ("***" if self.lan_token else "")
        )
        return data


def load_config(
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> DesktopConfig:
    """Load configuration from JSON file and apply ``POCKETHID_*`` environment overrides.

    Args:
        config_path: Optional explicit path to config JSON. Defaults to
            ``~/.pockethid/desktop_config.json``.
        env: Optional environment variable mapping. Defaults to ``os.environ``.

    Returns:
        A validated ``DesktopConfig`` instance.

    Raises:
        ValueError: If the JSON file is malformed or any config/env value is invalid.
    """
    path = config_path if config_path is not None else default_config_path()
    environ = os.environ if env is None else env

    raw_data: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Failed to parse config file {path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError(f"Config file {path} must contain a JSON object.")
        raw_data.update(loaded)

    known_fields = set(DesktopConfig.__dataclass_fields__.keys())
    filtered: dict[str, Any] = {k: v for k, v in raw_data.items() if k in known_fields}

    # One-time migration: strip exact deprecated built-in aliases persisted by <= v3.1.0
    # while preserving user-customized values AND any entry intentionally re-added later.
    raw_mig = filtered.get("glossary_migration_version", 0)
    try:
        mig_ver = int(raw_mig) if not isinstance(raw_mig, bool) else 0
    except (TypeError, ValueError):
        mig_ver = 0
    if mig_ver < CURRENT_GLOSSARY_MIGRATION_VERSION:
        if isinstance(filtered.get("user_aliases"), dict):
            from pockethid_desktop.context_glossary import strip_deprecated_default_aliases

            cleaned_aliases, removed_aliases = strip_deprecated_default_aliases(
                filtered["user_aliases"]
            )
            if removed_aliases:
                filtered["user_aliases"] = cleaned_aliases
        filtered["glossary_migration_version"] = CURRENT_GLOSSARY_MIGRATION_VERSION

    # Apply environment variable overrides
    str_env_map = {
        "POCKETHID_HOTKEY": "hotkey",
        "POCKETHID_AGENT_HOTKEY": "agent_hotkey",
        "POCKETHID_LANGUAGE": "language",
        "POCKETHID_MIC_SOURCE": "mic_source",
        "POCKETHID_STT_BACKEND": "stt_backend",
        "POCKETHID_WHISPER_MODEL": "whisper_model",
        "POCKETHID_WHISPER_DEVICE": "whisper_device",
        "POCKETHID_WHISPER_COMPUTE_TYPE": "whisper_compute_type",
        "POCKETHID_WHISPER_PROMPT": "whisper_initial_prompt",
        "POCKETHID_AUDIO_INPUT_DEVICE": "audio_input_device",
        "POCKETHID_TINY_AI_MODE": "tiny_ai_mode",
        "POCKETHID_TINY_AI_MODEL": "tiny_ai_model",
        "POCKETHID_LAN_BIND_HOST": "lan_bind_host",
        "POCKETHID_LAN_TOKEN": "lan_token",
        "POCKETHID_API_KEY": "api_key",
        "POCKETHID_API_BASE_URL": "api_base_url",
        "POCKETHID_API_MODEL": "api_model",
    }
    for env_key, field_name in str_env_map.items():
        if env_key in environ and environ[env_key].strip() != "":
            filtered[field_name] = environ[env_key].strip()

    if "POCKETHID_LAN_PORT" in environ and environ["POCKETHID_LAN_PORT"].strip() != "":
        filtered["lan_port"] = _parse_int(
            environ["POCKETHID_LAN_PORT"], "POCKETHID_LAN_PORT"
        )

    if (
        "POCKETHID_DISCOVERY_PORT" in environ
        and environ["POCKETHID_DISCOVERY_PORT"].strip() != ""
    ):
        filtered["discovery_port"] = _parse_int(
            environ["POCKETHID_DISCOVERY_PORT"], "POCKETHID_DISCOVERY_PORT"
        )

    if (
        "POCKETHID_MAX_RECORD_SECONDS" in environ
        and environ["POCKETHID_MAX_RECORD_SECONDS"].strip() != ""
    ):
        filtered["max_record_seconds"] = _parse_int(
            environ["POCKETHID_MAX_RECORD_SECONDS"], "POCKETHID_MAX_RECORD_SECONDS"
        )

    if (
        "POCKETHID_BLUETOOTH_ENABLED" in environ
        and environ["POCKETHID_BLUETOOTH_ENABLED"].strip() != ""
    ):
        filtered["bluetooth_bridge_enabled"] = _parse_bool(
            environ["POCKETHID_BLUETOOTH_ENABLED"], "POCKETHID_BLUETOOTH_ENABLED"
        )

    if (
        "POCKETHID_APPEND_TRAILING_SPACE" in environ
        and environ["POCKETHID_APPEND_TRAILING_SPACE"].strip() != ""
    ):
        filtered["append_trailing_space"] = _parse_bool(
            environ["POCKETHID_APPEND_TRAILING_SPACE"],
            "POCKETHID_APPEND_TRAILING_SPACE",
        )

    if (
        "POCKETHID_INLINE_PUNCTUATION" in environ
        and environ["POCKETHID_INLINE_PUNCTUATION"].strip() != ""
    ):
        filtered["inline_voice_punctuation"] = _parse_bool(
            environ["POCKETHID_INLINE_PUNCTUATION"],
            "POCKETHID_INLINE_PUNCTUATION",
        )

    if (
        "POCKETHID_AGENT_AI_FALLBACK" in environ
        and environ["POCKETHID_AGENT_AI_FALLBACK"].strip() != ""
    ):
        filtered["agent_ai_fallback"] = _parse_bool(
            environ["POCKETHID_AGENT_AI_FALLBACK"],
            "POCKETHID_AGENT_AI_FALLBACK",
        )

    if (
        "POCKETHID_GLOSSARY_ENABLED" in environ
        and environ["POCKETHID_GLOSSARY_ENABLED"].strip() != ""
    ):
        filtered["glossary_enabled"] = _parse_bool(
            environ["POCKETHID_GLOSSARY_ENABLED"],
            "POCKETHID_GLOSSARY_ENABLED",
        )

    if (
        "POCKETHID_DOMAIN_CONTEXT_ENABLED" in environ
        and environ["POCKETHID_DOMAIN_CONTEXT_ENABLED"].strip() != ""
    ):
        filtered["domain_context_enabled"] = _parse_bool(
            environ["POCKETHID_DOMAIN_CONTEXT_ENABLED"],
            "POCKETHID_DOMAIN_CONTEXT_ENABLED",
        )

    if (
        "POCKETHID_LIVE_TYPE_ENABLED" in environ
        and environ["POCKETHID_LIVE_TYPE_ENABLED"].strip() != ""
    ):
        filtered["live_type_enabled"] = _parse_bool(
            environ["POCKETHID_LIVE_TYPE_ENABLED"],
            "POCKETHID_LIVE_TYPE_ENABLED",
        )

    if (
        "POCKETHID_LIVE_TYPE_ALLOW_UNVERIFIED_APPS" in environ
        and environ["POCKETHID_LIVE_TYPE_ALLOW_UNVERIFIED_APPS"].strip() != ""
    ):
        filtered["live_type_allow_unverified_apps"] = _parse_bool(
            environ["POCKETHID_LIVE_TYPE_ALLOW_UNVERIFIED_APPS"],
            "POCKETHID_LIVE_TYPE_ALLOW_UNVERIFIED_APPS",
        )

    explicit_bind_host = (
        "POCKETHID_LAN_BIND_HOST" in environ
        and environ["POCKETHID_LAN_BIND_HOST"].strip() != ""
    )
    if (
        "POCKETHID_LAN_ENABLED" in environ
        and environ["POCKETHID_LAN_ENABLED"].strip() != ""
    ):
        lan_enabled = _parse_bool(
            environ["POCKETHID_LAN_ENABLED"], "POCKETHID_LAN_ENABLED"
        )
        filtered["lan_enabled"] = lan_enabled
        if not explicit_bind_host:
            current_host = str(filtered.get("lan_bind_host", "")).strip()
            if lan_enabled and current_host in ("", "127.0.0.1"):
                filtered["lan_bind_host"] = "0.0.0.0"
            elif not lan_enabled and current_host in ("", "0.0.0.0"):
                filtered["lan_bind_host"] = "127.0.0.1"

    return DesktopConfig(**filtered)


def save_config(
    config: DesktopConfig,
    config_path: Path | None = None,
) -> DesktopConfig:
    """Validate and atomically save configuration to disk.

    Automatically generates a 32-character hex ``lan_token`` if empty before saving.

    Args:
        config: Configuration object to persist.
        config_path: Optional target path; defaults to ``~/.pockethid/desktop_config.json``.

    Returns:
        The validated ``DesktopConfig`` instance (with ``lan_token`` populated).
    """
    config.ensure_lan_token()
    config.validate()

    path = config_path if config_path is not None else default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n"
    temp_path = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp_path.write_text(payload, encoding="utf-8")
    temp_path.replace(path)
    return config
