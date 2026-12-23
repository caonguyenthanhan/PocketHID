"""Core thread-safe state machine orchestrating recording, STT, and text injection.

Ties together ``DesktopConfig``, ``AudioRecorder``, ``SpeechToTextEngine``,
``TextInjector``, ``VoiceCommandParser``, and ``PhoneBridgeSession`` with clean
dependency injection and non-blocking asynchronous transcription so hotkeys,
floating pill UI, and bi-directional Android Phone LAN bridge stay instantaneously
responsive.
"""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
from enum import Enum
import logging
from pathlib import Path
import threading
import time
from typing import Any, Callable, Mapping, Sequence
import uuid

from pockethid_desktop import __version__
from pockethid_desktop.agent_engine import (
    AgentCommandEngine,
    AgentPlan,
    AgentSafetyLevel,
)
from pockethid_desktop.audio_codec import decode_ima_adpcm_block
from pockethid_desktop.audio_duck import AudioDuckManager
from pockethid_desktop.audio_recorder import (
    AudioRecorder,
    encode_pcm16_wav,
    enhance_speech_audio,
    resample_audio_to_16k,
)
from pockethid_desktop.config import (
    AUDIO_DUCK_MODES,
    CURRENT_GLOSSARY_MIGRATION_VERSION,
    DesktopConfig,
    TINY_AI_MODES,
    VALID_LANGUAGES,
    VALID_MIC_SOURCES,
    VALID_STT_BACKENDS,
    save_config,
)
from pockethid_desktop.context_glossary import (
    DomainContextWindow,
    PersonalGlossary,
    build_effective_glossary,
    get_builtin_glossary_packs_meta,
    strip_deprecated_default_aliases,
)
from pockethid_desktop.eval_log import EvalTraceLogger
from pockethid_desktop.live_typer import (
    InPlaceLiveTyper,
    compute_lcp_diff,
    is_status_placeholder,
)
from pockethid_desktop.streaming_pipeline import LocalAgreementStabilizer
from pockethid_desktop.stt_engine import (
    AGENT_INITIAL_PROMPT,
    FasterWhisperEngine,
    SpeechToTextEngine,
    build_dictation_prompt,
    is_phowhisper_model,
)
from pockethid_desktop.tiny_ai_editor import TinyAiEditor
from pockethid_desktop.transcript_history import TranscriptHistory
from pockethid_desktop.usage_stats import UsageStatsTracker
from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommand,
    VoiceCommandParser,
    parse_command_name,
)
from pockethid_desktop.win32_injector import TextInjector, VALID_MOUSE_ACTIONS
from pockethid_desktop.win32_system import (
    get_foreground_edit_tail_digest,
    get_foreground_focus_token,
    get_foreground_region_token,
    get_foreground_window_hwnd,
    get_foreground_window_title,
    is_non_text_shell_window,
)

_RAW_WIN32_HWND = get_foreground_window_hwnd
_RAW_WIN32_FOCUS_TOKEN = get_foreground_focus_token

logger = logging.getLogger(__name__)

PHONE_SESSION_TTL_SECONDS: float = 35.0
PHONE_FINISH_TIMEOUT_SECONDS: float = 3.0
YELLOW_CONFIRM_TIMEOUT_SECONDS: float = 8.0
MAX_PHONE_AUDIO_STREAM_SECONDS: int = 120
MIN_POLL_TIMEOUT_SECONDS: float = 1.0
MAX_POLL_TIMEOUT_SECONDS: float = 25.0
VALID_PHONE_STATES: frozenset[str] = frozenset(
    {"idle", "listening", "processing", "error", "mic_busy", "canceled"}
)
PHONE_MIC_BUSY_FALLBACK_WINDOW_SECONDS: float = 2.0
PHONE_MIC_BUSY_TOAST: str = "📵 Mic ĐT đang bận cuộc gọi → Tự chuyển sang Mic PC"
PHONE_SILENT_AUDIO_TOAST: str = (
    "📵 Mic ĐT im lặng (có thể đang gọi) — đổi sang Mic PC nếu cần"
)
VALID_PHONE_COMMANDS: frozenset[str] = frozenset(
    {"start_voice", "start_agent", "stop_voice", "finish_voice", "cancel_voice"}
)
VALID_CAPTURE_MODES: frozenset[str] = frozenset({"dictation", "agent"})
VALID_PHONE_TRANSPORTS: frozenset[str] = frozenset({"bluetooth", "lan"})

PhoneCommandSender = Callable[[str, str], bool]

_MIC_SOURCE_LABELS: dict[str, str] = {
    "auto": "Tự động (Ưu tiên ĐT)",
    "phone": "Chỉ Mic ĐT",
    "pc": "Chỉ Mic PC",
}


class AppState(str, Enum):
    """Lifecycle states of the desktop dictation controller."""

    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    ERROR = "error"


@dataclass(frozen=True)
class ControllerEvent:
    """Immutable notification emitted whenever state, source, or transcript updates."""

    state: AppState
    message: str = ""
    last_transcript: str = ""
    error: str = ""
    active_source: str = "pc"
    phone_connected: bool = False
    phone_device: str = ""
    phone_transport: str = ""
    capture_mode: str = "dictation"
    pending_confirm_label: str = ""
    pending_confirm_id: str = ""
    pending_confirm_source: str = ""
    live_caption: str = ""
    audio_ducked: bool = False
    latest_transcript: str = ""


StateListener = Callable[[ControllerEvent], None]


class PhoneBridgeSession:
    """Thread-safe dual-transport session tracker for the connected Android Phone Mic.

    Supports both:
    - **Bluetooth RFCOMM push** (``transport="bluetooth"``): pushes commands
      immediately (< 5 ms) over the live RFCOMM socket via ``send_command_fn``
      and stays connected for as long as the socket stays open (no 35s TTL drop).
    - **LAN HTTP long-poll** (``transport="lan"``): wakes the Android phone's
      HTTP long-poll worker thread immediately via ``threading.Condition`` with
      a 35-second heartbeat TTL.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = PHONE_SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize an empty phone bridge session.

        Args:
            ttl_seconds: Session liveness timeout in seconds for LAN heartbeats.
            clock: Monotonic clock callable (injectable for deterministic tests).
        """
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._cond = threading.Condition()

        self._registered: bool = False
        self._device_name: str = ""
        self._transport: str = ""
        self._send_command_fn: PhoneCommandSender | None = None
        self._last_seen: float = 0.0
        self._phone_state: str = "idle"
        self._pending_commands: deque[str] = deque()
        self._generation: int = 0

    @property
    def condition(self) -> threading.Condition:
        """Return the underlying synchronization condition variable."""
        return self._cond

    def _is_connected_locked(self) -> bool:
        if not self._registered:
            return False
        if self._transport == "bluetooth":
            return True
        return (self._clock() - self._last_seen) < self._ttl_seconds

    @property
    def device_name(self) -> str:
        """Return registered Android device name when connected, else empty string."""
        with self._cond:
            return self._device_name if self._is_connected_locked() else ""

    @property
    def transport(self) -> str:
        """Return active phone transport (``"bluetooth"``, ``"lan"``, or ``""``)."""
        with self._cond:
            return self._transport if self._is_connected_locked() else ""

    @property
    def phone_state(self) -> str:
        """Return current phone mic state when connected, else ``"idle"``."""
        with self._cond:
            return self._phone_state if self._is_connected_locked() else "idle"

    def is_connected(self) -> bool:
        """Return True if an Android phone is connected over Bluetooth or active LAN."""
        with self._cond:
            return self._is_connected_locked()

    def register(
        self,
        device_name: str = "Android Phone",
        *,
        transport: str = "lan",
        send_command_fn: PhoneCommandSender | None = None,
    ) -> dict[str, Any]:
        """Register or refresh a connected Android phone session."""
        normalized_transport = (
            transport.strip().lower() if isinstance(transport, str) else ""
        )
        if normalized_transport not in VALID_PHONE_TRANSPORTS:
            raise ValueError(
                f"transport must be one of {sorted(VALID_PHONE_TRANSPORTS)}, "
                f"got {transport!r}."
            )
        clean_name = device_name.strip() if isinstance(device_name, str) else ""
        if not clean_name:
            clean_name = "Android Phone"
        with self._cond:
            prev_transport = self._transport
            self._registered = True
            self._device_name = clean_name
            self._transport = normalized_transport
            self._send_command_fn = (
                send_command_fn if normalized_transport == "bluetooth" else None
            )
            self._last_seen = self._clock()
            self._phone_state = "idle"
            self._pending_commands.clear()
            if prev_transport and prev_transport != normalized_transport:
                self._generation += 1
            self._cond.notify_all()
            return {
                "device_name": self._device_name,
                "connected": True,
                "phone_state": self._phone_state,
                "transport": self._transport,
            }

    def unregister(self, *, transport: str | None = None) -> bool:
        """Disconnect the phone immediately and wake any blocked long-pollers.

        When ``transport`` is provided, only unregisters if the active session
        matches that transport (so a stale LAN unregister never tears down an
        active Bluetooth session).
        """
        with self._cond:
            if not self._registered:
                return False
            if transport is not None and self._transport != transport:
                return False
            self._registered = False
            self._device_name = ""
            self._transport = ""
            self._send_command_fn = None
            self._last_seen = 0.0
            self._phone_state = "idle"
            self._pending_commands.clear()
            self._generation += 1
            self._cond.notify_all()
            return True

    def touch(self, *, transport: str | None = None) -> bool:
        """Refresh the heartbeat timestamp for an active session."""
        with self._cond:
            if not self._registered:
                return False
            if transport is not None and self._transport != transport:
                return False
            self._last_seen = self._clock()
            return True

    def wake_all(self) -> None:
        """Wake all blocked long-poll threads with ``"noop"`` (e.g. during shutdown)."""
        with self._cond:
            self._generation += 1
            self._cond.notify_all()

    def enqueue_command(self, command: str) -> None:
        """Queue a PC->Phone voice command and wake LAN pollers immediately."""
        if command not in VALID_PHONE_COMMANDS:
            raise ValueError(
                f"command must be one of {sorted(VALID_PHONE_COMMANDS)}, got {command!r}."
            )
        with self._cond:
            if command in ("start_voice", "start_agent"):
                self._phone_state = "listening"
                # Deduplicate back-to-back unconsumed start requests
                if not self._pending_commands or self._pending_commands[-1] != command:
                    self._pending_commands.append(command)
            else:
                self._phone_state = "processing" if command == "finish_voice" else "idle"
                # Drop any unconsumed start_voice/start_agent superseded by finish/cancel/stop
                while self._pending_commands and self._pending_commands[-1] in (
                    "start_voice",
                    "start_agent",
                ):
                    self._pending_commands.pop()
                self._pending_commands.append(command)
            self._cond.notify_all()

    def send_command(self, command: str, language: str = "vi") -> bool:
        """Deliver ``start_voice`` / ``finish_voice`` / ``cancel_voice`` / ``stop_voice`` via BT or LAN.

        Returns True if the command was delivered/queued, or False if the phone
        was disconnected or the Bluetooth push callback failed (in which case
        the Bluetooth session is cleanly unregistered).
        """
        if command not in VALID_PHONE_COMMANDS:
            raise ValueError(
                f"command must be one of {sorted(VALID_PHONE_COMMANDS)}, got {command!r}."
            )

        push_fn: PhoneCommandSender | None = None
        with self._cond:
            if not self._is_connected_locked():
                return False
            if self._transport == "bluetooth" and self._send_command_fn is not None:
                push_fn = self._send_command_fn
                if command in ("start_voice", "start_agent"):
                    self._phone_state = "listening"
                elif command == "finish_voice":
                    self._phone_state = "processing"
                else:
                    self._phone_state = "idle"
            else:
                if command in ("start_voice", "start_agent"):
                    self._phone_state = "listening"
                    if (
                        not self._pending_commands
                        or self._pending_commands[-1] != command
                    ):
                        self._pending_commands.append(command)
                else:
                    self._phone_state = (
                        "processing" if command == "finish_voice" else "idle"
                    )
                    while (
                        self._pending_commands
                        and self._pending_commands[-1] in ("start_voice", "start_agent")
                    ):
                        self._pending_commands.pop()
                    self._pending_commands.append(command)
                self._cond.notify_all()
                return True

        # Execute Bluetooth socket I/O strictly outside self._cond
        delivered = False
        try:
            delivered = bool(push_fn(command, language))
        except Exception:
            logger.exception("Bluetooth send_command_fn raised an error")
            delivered = False

        if not delivered:
            self.unregister(transport="bluetooth")
            return False
        return True

    def poll(self, timeout_s: float = 20.0, *, clamp: bool = True) -> str:
        """Wait for a pending PC->Phone LAN command or return ``"noop"`` on timeout/unregister."""
        wait_s = float(timeout_s)
        if clamp:
            wait_s = max(MIN_POLL_TIMEOUT_SECONDS, min(MAX_POLL_TIMEOUT_SECONDS, wait_s))
        else:
            wait_s = max(0.01, wait_s)

        with self._cond:
            if not self._registered or self._transport != "lan":
                return "noop"

            self._last_seen = self._clock()
            my_gen = self._generation

            if self._pending_commands:
                return self._pending_commands.popleft()

            deadline = self._clock() + wait_s
            while (
                self._registered
                and self._transport == "lan"
                and self._generation == my_gen
                and not self._pending_commands
            ):
                remaining = deadline - self._clock()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)

            if self._registered and self._transport == "lan":
                self._last_seen = self._clock()

            if (
                self._registered
                and self._transport == "lan"
                and self._generation == my_gen
                and self._pending_commands
            ):
                return self._pending_commands.popleft()

            return "noop"

    def update_status(
        self,
        state: str,
        *,
        partial_text: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        """Record a live status heartbeat from the Android phone."""
        normalized = state.strip().lower() if isinstance(state, str) else ""
        if normalized not in VALID_PHONE_STATES:
            raise ValueError(
                f"state must be one of {sorted(VALID_PHONE_STATES)}, got {state!r}."
            )

        with self._cond:
            if self._registered:
                self._last_seen = self._clock()
                self._phone_state = normalized
            connected = self._is_connected_locked()
            device = self._device_name if connected else ""

        return {
            "state": normalized,
            "partial_text": partial_text,
            "error": error,
            "device_name": device,
            "connected": connected,
        }


class DesktopCompanionController:
    """Thread-safe orchestrator for PC mic dictation and bi-directional Android Phone Bridge."""

    def __init__(
        self,
        *,
        config: DesktopConfig,
        recorder: AudioRecorder,
        stt_engine: SpeechToTextEngine,
        injector: TextInjector,
        parser: VoiceCommandParser | None = None,
        tiny_ai_editor: TinyAiEditor | None = None,
        usage_stats: UsageStatsTracker | None = None,
        transcript_history: TranscriptHistory | None = None,
        on_state_change: StateListener | None = None,
        config_path: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        is_bluetooth_running: Callable[[], bool] | None = None,
        phone_finish_timeout_s: float = PHONE_FINISH_TIMEOUT_SECONDS,
    ) -> None:
        """Initialize the controller with injected components.

        Args:
            config: Validated runtime configuration.
            recorder: Audio capture backend implementing ``AudioRecorder``.
            stt_engine: Speech-to-text backend implementing ``SpeechToTextEngine``.
            injector: OS text/key injector implementing ``TextInjector``.
            parser: Optional voice command parser (created from ``config`` if omitted).
            tiny_ai_editor: Optional offline Tiny AI post-processor.
            usage_stats: Optional usage/telemetry/ROI tracker (in-memory by default).
            on_state_change: Optional initial state/toast listener callback.
            config_path: Optional path used when persisting runtime settings changes.
            clock: Optional monotonic clock callable for phone session TTL tracking.
            is_bluetooth_running: Optional callable returning Bluetooth bridge status.
            phone_finish_timeout_s: Watchdog timeout awaiting phone commit result.
        """
        self.config = config
        self.recorder = recorder
        self.stt_engine = stt_engine
        self.injector = injector
        self.config_path = config_path
        self._clock = clock
        self._phone_finish_timeout_s = max(0.05, float(phone_finish_timeout_s))
        self._is_bluetooth_running = is_bluetooth_running
        self._glossary_push_fn: Callable[[Mapping[str, Any]], bool] | None = None
        self._parser = parser or VoiceCommandParser(
            enable_commands=config.auto_voice_commands,
            append_trailing_space=config.append_trailing_space,
            enable_inline_punctuation=config.inline_voice_punctuation,
        )
        self.tiny_ai_editor: TinyAiEditor = tiny_ai_editor or TinyAiEditor(
            model_name=config.tiny_ai_model
        )
        self.agent_engine: AgentCommandEngine = AgentCommandEngine(
            tiny_ai_editor=self.tiny_ai_editor,
            ai_fallback_enabled=config.agent_ai_fallback,
            macros=config.agent_macros,
        )
        _eff_kws, eff_aliases = build_effective_glossary(
            enabled_packs=config.enabled_glossary_packs,
            custom_packs=config.custom_glossary_packs,
            user_keywords=config.user_keywords,
            user_aliases=config.user_aliases,
        )
        self.glossary: PersonalGlossary = PersonalGlossary(
            aliases=eff_aliases,
            enabled=config.glossary_enabled,
        )
        self.context_window: DomainContextWindow = DomainContextWindow(
            enabled=config.domain_context_enabled,
            clock=clock,
        )
        self.live_typer: InPlaceLiveTyper = InPlaceLiveTyper(
            get_hwnd=self._read_default_hwnd,
            get_region_token=self._read_default_region_token,
            get_tail_digest=self._read_default_tail_digest,
            require_region_proof=True,
        )
        self.usage_stats: UsageStatsTracker = usage_stats or UsageStatsTracker(
            stats_path=None,
            clock=clock,
        )
        self.transcript_history: TranscriptHistory = transcript_history or TranscriptHistory(
            history_path=None
        )
        self.eval_logger: EvalTraceLogger = EvalTraceLogger(
            enabled=config.eval_logging_enabled
        )
        self.audio_duck: AudioDuckManager = AudioDuckManager()
        self.audio_duck.recover_stale_state()
        self._last_inject_skip_reason: str = ""
        self._pill_detached: bool = False
        self._detached_buffer: list[str] = []
        self._partial_stabilizer: LocalAgreementStabilizer = LocalAgreementStabilizer()
        self._stream_preview_lock: threading.Lock = threading.Lock()
        self._stream_preview_busy: bool = False
        self._stream_preview_gen: int = 0
        self._stream_preview_last_at: float = 0.0
        self._pc_stream_chunks: list[Any] = []
        self._pc_stream_samples: int = 0
        self._pc_stream_sr: int = config.sample_rate
        self._stale_partial_guard: tuple[str, tuple[int, int, int, int], float] | None = None
        self._stale_region_snapshot: dict[str, int | bool | str | None] | None = None
        self._session_live_type_enabled: bool | None = None
        self._session_live_type_allow_unverified: bool | None = None
        self._capture_target_token: tuple[int, int, int, int] | None = None
        self._capture_region_token: tuple[int, int, int, int, int, int, int, int] | None = None
        self._capture_target_blocked_reason: str = ""
        self._session_seq: int = 0
        self._active_session_id: str = ""
        self._active_session_is_tagged: bool = False
        self._active_session_ambiguous: bool = False
        self._awaiting_phone_session: bool = False
        self._last_phone_abort_session_id: str = ""
        self._last_phone_abort_is_tagged: bool = False
        self._pending_phone_session_id: str = ""
        self._pending_phone_session_is_tagged: bool = False
        self._pending_phone_ambiguous: bool = False
        self._pending_phone_target_token: tuple[int, int, int, int] | None = None
        self._pending_phone_capture_region_token: tuple[int, int, int, int, int, int, int, int] | None = None
        self._pending_phone_blocked_reason: str = ""
        self._pending_phone_stale_partial: tuple[str, tuple[int, int, int, int], float] | None = None
        self._pending_phone_region_snapshot: dict[str, int | bool | str | None] | None = None
        self._pending_phone_live_type_enabled: bool | None = None
        self._pending_phone_live_type_allow_unverified: bool | None = None
        self._canceled_session_ids: deque[str] = deque(maxlen=128)
        self._completed_session_ids: deque[str] = deque(maxlen=128)
        self._legacy_phone_result_blocked: bool = False
        self._unfocused_fallback_cb: Callable[[str], None] | None = None

        self._lock = threading.Lock()
        self._inject_lock = threading.Lock()
        self._idle_event = threading.Event()
        self._idle_event.set()

        self._phone_session = PhoneBridgeSession(clock=clock)
        self._phone_cond = self._phone_session.condition
        self._active_capture_source: str | None = None
        self._capture_mode: str = "dictation"
        self._pending_yellow_plan: AgentPlan | None = None
        self._pending_yellow_id: str = ""
        self._pending_yellow_hwnd: int = 0
        self._pending_yellow_focus_token: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._pending_yellow_origin: str = "pc"
        self._pending_yellow_gen: int = 0
        self._pending_yellow_timer: threading.Timer | None = None
        self._last_inject_skip_reason: str = ""
        self._phone_finish_generation: int = 0
        self._phone_finish_timer: threading.Timer | None = None
        self._phone_recording_started_at: float | None = None
        self._pc_recording_started_at: float | None = None

        # Lock-screen Tier-2 phone raw audio stream buffer (IMA-ADPCM -> float32)
        self._phone_audio_active: bool = False
        self._phone_audio_chunks: list[Any] = []
        self._phone_audio_samples: int = 0
        self._phone_audio_sample_rate: int = 16000
        self._phone_audio_language: str = config.language
        self._phone_audio_mode: str = "dictation"
        self._phone_audio_started_at: float = 0.0
        self._last_phone_abort_at: float | None = None
        self._last_phone_abort_mode: str = "dictation"
        self._mic_busy_fallback_in_progress: bool = False

        self._state: AppState = AppState.IDLE
        self._last_transcript: str = ""
        self._last_error: str = ""
        self._worker_thread: threading.Thread | None = None
        self._listeners: list[StateListener] = []
        if on_state_change is not None:
            self._listeners.append(on_state_change)

    @property
    def phone_session(self) -> PhoneBridgeSession:
        """Return the active ``PhoneBridgeSession`` tracker."""
        return self._phone_session

    @property
    def phone_device_name(self) -> str:
        """Return connected Android device name, or empty string if disconnected."""
        return self._phone_session.device_name

    @property
    def phone_transport(self) -> str:
        """Return connected Android phone transport (``"bluetooth"``, ``"lan"``, or ``""``)."""
        return self._phone_session.transport

    def set_bluetooth_status_provider(
        self, provider: Callable[[], bool] | None
    ) -> None:
        """Attach a callable reporting whether ``DesktopBluetoothServer`` is running."""
        with self._lock:
            self._is_bluetooth_running = provider

    def set_glossary_push_provider(
        self, provider: Callable[[Mapping[str, Any]], bool] | None
    ) -> None:
        """Attach a callable pushing ``sync_glossary`` updates to connected Bluetooth phone."""
        with self._lock:
            self._glossary_push_fn = provider

    def set_unfocused_dictation_callback(
        self, callback: Callable[[str], None] | None
    ) -> None:
        """Attach optional callback invoked (e.g. copy to clipboard) when Desktop shell has focus."""
        with self._lock:
            self._unfocused_fallback_cb = callback

    def get_recent_transcripts(self) -> list[dict[str, Any]]:
        """Return locally saved recent dictations (newest first)."""
        return self.transcript_history.list_items()

    def get_latest_transcript_text(self) -> str:
        """Return the latest saved dictation text (empty if none)."""
        entry = self.transcript_history.latest()
        return entry.text if entry is not None else ""

    def clear_recent_transcripts(self) -> None:
        """Clear locally saved dictations, context window, eval logs, and notify listeners."""
        self.transcript_history.clear()
        self.context_window.clear()
        self.eval_logger.clear()
        with self._lock:
            current_state = self._state
            self._last_transcript = ""
        self._emit(current_state, message="Đã xóa lịch sử", last_transcript="")

    @staticmethod
    def _read_default_hwnd() -> int:
        """Resolve foreground HWND dynamically so tests can monkeypatch app-level symbol."""
        return int(get_foreground_window_hwnd() or 0)

    @staticmethod
    def _read_default_region_token() -> tuple[int, int, int, int, int, int, int, int]:
        """Resolve foreground region token dynamically so tests can monkeypatch app-level symbol."""
        return get_foreground_region_token()

    @staticmethod
    def _read_default_tail_digest(
        expected_hwnd: int,
        expected_focus: int,
        sel_end_u16: int,
        u16_count: int,
    ) -> str | None:
        """Resolve foreground edit tail digest dynamically so tests can monkeypatch app-level symbol."""
        return get_foreground_edit_tail_digest(
            expected_hwnd, expected_focus, sel_end_u16, u16_count
        )

    def _current_input_region_token(self) -> tuple[int, int, int, int, int, int, int, int]:
        """Read current foreground 8-tuple region token honoring custom test mocks."""
        lt = self.live_typer
        if (
            lt._get_focus_token is not None
            and lt._get_focus_token is not _RAW_WIN32_FOCUS_TOKEN
        ):
            h, f, c, top = lt._resolve_focus_token(None)
            return (h, f, c, top, 0, 0, -1, -1)
        if (
            lt._get_region_token is not None
            and lt._get_region_token is not self._read_default_region_token
        ):
            return lt._resolve_region_token(None)
        if (
            lt._get_hwnd is not self._read_default_hwnd
            and lt._get_hwnd is not _RAW_WIN32_HWND
        ):
            h, f, c, top = lt._resolve_focus_token(None)
            return (h, f, c, top, 0, 0, -1, -1)
        reg = self._read_default_region_token()
        if reg and int(reg[0] or 0) != 0:
            return tuple(int(v) for v in reg[:8])  # type: ignore[return-value]
        h, f, c, top = self._capture_agent_focus_token()
        return (h, f, c, top, 0, 0, -1, -1)

    def _current_input_focus_token(self) -> tuple[int, int, int, int]:
        """Read current foreground ``(top_hwnd, focus_hwnd, caret_hwnd, caret_top)`` for dictation."""
        reg = self._current_input_region_token()
        return (reg[0], reg[1], reg[2], reg[3])

    @staticmethod
    def _region_target_drift_reason(
        bound: tuple[int, int, int, int, int, int, int, int],
        current: tuple[int, int, int, int, int, int, int, int],
    ) -> str:
        """Return non-empty drift reason if caret, selection, focus, or window changed."""
        b_hwnd, b_focus, b_caret, b_top, b_left, b_right, b_sel_s, b_sel_e = bound
        c_hwnd, c_focus, c_caret, c_top, c_left, c_right, c_sel_s, c_sel_e = current
        if b_hwnd == 0:
            return "target_unknown"
        if c_hwnd != b_hwnd:
            return "window_switched"
        if b_focus != 0 and (c_focus == 0 or c_focus != b_focus):
            return "focus_changed"
        if b_caret != 0 and (c_caret == 0 or c_caret != b_caret or c_top != b_top):
            return "focus_changed"
        if c_sel_s >= 0 and c_sel_e >= 0 and c_sel_s != c_sel_e:
            return "selection_changed"
        if b_sel_s >= 0 and b_sel_e >= 0:
            if c_sel_s < 0 or c_sel_e < 0:
                return "region_unverified"
            if c_sel_s != b_sel_s or c_sel_e != b_sel_e:
                return "caret_moved"
        if b_caret != 0 and (b_left != 0 or b_right != 0):
            if c_left != b_left or c_right != b_right:
                return "caret_moved"
        return ""

    @staticmethod
    def _target_drift_reason(
        bound: tuple[int, int, int, int],
        current: tuple[int, int, int, int],
    ) -> str:
        """Return non-empty drift reason if ``current`` no longer matches ``bound``."""
        b_hwnd, b_focus, b_caret, b_top = bound
        c_hwnd, c_focus, c_caret, c_top = current
        if b_hwnd == 0:
            return "target_unknown"
        if c_hwnd != b_hwnd:
            return "window_switched"
        if b_focus != 0 and (c_focus == 0 or c_focus != b_focus):
            return "focus_changed"
        if b_caret != 0 and (c_caret == 0 or c_caret != b_caret or c_top != b_top):
            return "focus_changed"
        return ""

    def _clear_pending_phone_locked(self) -> None:
        self._pending_phone_session_id = ""
        self._pending_phone_session_is_tagged = False
        self._pending_phone_ambiguous = False
        self._pending_phone_target_token = None
        self._pending_phone_capture_region_token = None
        self._pending_phone_blocked_reason = ""
        self._pending_phone_stale_partial = None
        self._pending_phone_region_snapshot = None
        self._pending_phone_live_type_enabled = None
        self._pending_phone_live_type_allow_unverified = None

    def _open_session_locked(self, source: str, external_id: str = "") -> str:
        """Allocate or adopt a recording session ID and supersede any stale pending phone session."""
        clean_ext = str(external_id or "").strip()
        is_tagged = bool(clean_ext)
        pending_was_untagged = bool(
            self._pending_phone_session_id and not self._pending_phone_session_is_tagged
        )
        if self._pending_phone_session_id:
            if self._pending_phone_session_id not in self._canceled_session_ids:
                self._canceled_session_ids.append(self._pending_phone_session_id)
            self._clear_pending_phone_locked()
        if self._active_session_id and self._active_session_id != clean_ext:
            if self._active_session_id not in self._canceled_session_ids:
                self._canceled_session_ids.append(self._active_session_id)
        if is_tagged:
            sid = clean_ext
        else:
            self._session_seq += 1
            sid = f"s{self._session_seq}"
        self._active_session_id = sid
        self._active_session_is_tagged = is_tagged
        self._awaiting_phone_session = False
        self._last_phone_abort_session_id = ""
        self._last_phone_abort_is_tagged = False
        if source == "phone":
            self._active_session_ambiguous = (not is_tagged) and pending_was_untagged
            if is_tagged or not pending_was_untagged:
                self._legacy_phone_result_blocked = False
        else:
            self._active_session_ambiguous = False
        return sid

    def _invalidate_session_locked(
        self, *, source: str, only_if_active: bool = False
    ) -> None:
        """Tombstone active/pending session IDs so delayed results can never mutate a later session."""
        if source == "phone":
            had_phone_session = (
                self._active_capture_source == "phone"
                or bool(self._pending_phone_session_id)
                or self._phone_audio_active
                or self._awaiting_phone_session
            )
            if self._active_session_id and self._active_capture_source == "phone":
                if self._active_session_id not in self._canceled_session_ids:
                    self._canceled_session_ids.append(self._active_session_id)
                self._active_session_id = ""
                self._active_session_is_tagged = False
                self._active_session_ambiguous = False
            self._awaiting_phone_session = False
            if self._pending_phone_session_id:
                if self._pending_phone_session_id not in self._canceled_session_ids:
                    self._canceled_session_ids.append(self._pending_phone_session_id)
                self._clear_pending_phone_locked()
            if not only_if_active or had_phone_session:
                self._legacy_phone_result_blocked = True
        else:
            if self._active_session_id and self._active_capture_source == "pc":
                if self._active_session_id not in self._canceled_session_ids:
                    self._canceled_session_ids.append(self._active_session_id)
                self._active_session_id = ""
                self._active_session_is_tagged = False
                self._active_session_ambiguous = False
        if self._active_capture_source != "pc" or source == "pc":
            self._stale_partial_guard = None
            self._stale_region_snapshot = None
            self._session_live_type_enabled = None
            self._session_live_type_allow_unverified = None
            self._capture_target_token = None
            self._capture_region_token = None
            self._capture_target_blocked_reason = ""

    def _adopt_awaiting_phone_session_locked(self, sid: str) -> bool:
        """Adopt Android's session_id for a Desktop-started start_voice/start_agent.

        Preserves the Desktop-latched ``_capture_target_token`` captured when
        the user clicked Record / pressed the hotkey on PC.
        """
        if not self._awaiting_phone_session or self._active_capture_source != "phone":
            return False
        clean_sid = str(sid or "").strip()
        if clean_sid:
            if (
                clean_sid in self._canceled_session_ids
                or clean_sid in self._completed_session_ids
            ):
                return False
            self._active_session_id = clean_sid
            self._active_session_is_tagged = True
        self._awaiting_phone_session = False
        self._active_session_ambiguous = False
        self._legacy_phone_result_blocked = False
        self._last_phone_abort_at = None
        self._last_phone_abort_session_id = ""
        self._last_phone_abort_is_tagged = False
        return True

    def _has_live_or_pending_partial(self) -> bool:
        """Return True if an active OR pending-after-idle live-typed partial owns editor tail text."""
        if self.live_typer.has_active_text:
            return True
        with self._lock:
            return bool(
                (self._pending_phone_stale_partial and self._pending_phone_stale_partial[0])
                or (self._stale_partial_guard and self._stale_partial_guard[0])
            )

    def _invalidate_live_partial_for_external_edit(self, reason: str) -> None:
        """Prevent any active/pending partial from backspacing after external edit or selection change."""
        self.live_typer.invalidate_session(reason)
        with self._lock:
            if self._stale_partial_guard is not None:
                self._stale_partial_guard = None
                self._capture_target_blocked_reason = reason
            if self._pending_phone_stale_partial is not None:
                self._pending_phone_stale_partial = None
                self._pending_phone_region_snapshot = None
                self._pending_phone_blocked_reason = reason

    @staticmethod
    def _is_target_sensitive_agent_plan(plan: Any) -> bool:
        """Return True when an Agent plan acts on the focused window/input field."""
        global_non_target = frozenset(
            {
                ("win", "d"),
                ("win", "l"),
                ("win", "e"),
                ("win", "i"),
                ("win", "s"),
                ("win", "q"),
                ("win", "r"),
                ("win", "x"),
                ("win", "tab"),
                ("win", "shift", "s"),
                ("win", "v"),
                ("alt", "tab"),
                ("alt", "shift", "tab"),
                ("ctrl", "alt", "tab"),
                ("volume_up",),
                ("volume_down",),
                ("volume_mute",),
                ("media_play_pause",),
                ("media_next",),
                ("media_prev",),
            }
        )
        steps = getattr(plan, "steps", ()) or ()
        for step in steps:
            if getattr(step, "text", ""):
                return True
            raw_keys = getattr(step, "keys", ()) or ()
            norm_keys = tuple(str(k).strip().lower() for k in raw_keys if str(k).strip())
            if norm_keys and norm_keys not in global_non_target:
                return True
        return False

    def _validate_incoming_session(
        self,
        session_id: str | None,
        *,
        source: str,
        manual: bool = False,
    ) -> str:
        """Return empty string if result belongs to a registered valid session, else reject reason."""
        if manual:
            return ""
        sid = str(session_id or "").strip()
        with self._lock:
            if sid:
                if sid in self._completed_session_ids:
                    return "duplicate_session"
                if sid in self._canceled_session_ids:
                    return "session_canceled"
                if self._active_session_id:
                    if sid != self._active_session_id:
                        return "stale_session"
                    return ""
                if self._pending_phone_session_id and source == "phone":
                    if sid != self._pending_phone_session_id:
                        return "stale_session"
                    return ""
                # Fail closed: reject unregistered session_id when Desktop is idle!
                return "unregistered_session"
            # Legacy client without session_id: fail safe whenever destination is ambiguous or tagged.
            if source == "phone":
                if self._legacy_phone_result_blocked:
                    return "session_canceled"
                if self._active_capture_source == "pc":
                    return "stale_session"
                if self._active_session_id and self._active_session_is_tagged:
                    return "missing_session_id"
                if self._active_session_ambiguous:
                    return "ambiguous_session"
                if not self._active_session_id and self._pending_phone_session_id:
                    if self._pending_phone_session_is_tagged:
                        return "missing_session_id"
                    if self._pending_phone_ambiguous:
                        return "ambiguous_session"
            return ""

    def _mark_session_completed_locked(self, sid: str) -> None:
        if sid and sid not in self._completed_session_ids:
            self._completed_session_ids.append(sid)

    def _begin_capture_target_binding(
        self, *, source: str = "pc", session_id: str = ""
    ) -> str:
        """Open a fresh session identity, snapshot Live-Type setting, and latch full region target."""
        self.live_typer.reset()
        reg = self._current_input_region_token()
        tok = (reg[0], reg[1], reg[2], reg[3])
        with self._lock:
            sid = self._open_session_locked(source, external_id=session_id)
            self._stale_partial_guard = None
            self._stale_region_snapshot = None
            self._session_live_type_enabled = bool(self.config.live_type_enabled)
            self._session_live_type_allow_unverified = bool(
                self.config.live_type_allow_unverified_apps
            )
            self._capture_target_token = tok
            self._capture_region_token = reg
            self._capture_target_blocked_reason = "target_unknown" if tok[0] == 0 else ""
            return sid

    def _clear_capture_target_binding(self) -> None:
        self._stale_partial_guard = None
        self._stale_region_snapshot = None
        self._session_live_type_enabled = None
        self._session_live_type_allow_unverified = None
        self._capture_target_token = None
        self._capture_region_token = None
        self._capture_target_blocked_reason = ""

    def _consume_target_state_with_meta(
        self,
        *,
        source: str,
        session_id: str = "",
        use_live_typer: bool = False,
        manual: bool = False,
    ) -> tuple[
        bool,
        str,
        tuple[str, tuple[int, int, int, int], float] | None,
        bool,
        dict[str, int | bool | str | None] | None,
    ]:
        """Validate session target binding atomically and return snapshotted Live-Type metadata."""
        if manual:
            if is_non_text_shell_window():
                return False, "unfocused_shell", None, False, None
            return True, "", None, False, None

        sid = str(session_id or "").strip()
        with self._lock:
            # Never consume tokens or mark completed if session became stale/canceled/unregistered mid-AI.
            if sid:
                if sid in self._completed_session_ids:
                    return False, "duplicate_session", None, False, None
                if sid in self._canceled_session_ids:
                    return False, "session_canceled", None, False, None
                if self._active_session_id:
                    if sid != self._active_session_id:
                        return False, "stale_session", None, False, None
                elif self._pending_phone_session_id and source == "phone":
                    if sid != self._pending_phone_session_id:
                        return False, "stale_session", None, False, None
                else:
                    return False, "unregistered_session", None, False, None
            elif source == "phone":
                if self._legacy_phone_result_blocked:
                    return False, "session_canceled", None, False, None
                if self._active_capture_source == "pc":
                    return False, "stale_session", None, False, None
                if self._active_session_id and self._active_session_is_tagged:
                    return False, "missing_session_id", None, False, None
                if self._active_session_ambiguous:
                    return False, "ambiguous_session", None, False, None
                if not self._active_session_id and self._pending_phone_session_id:
                    if self._pending_phone_session_is_tagged:
                        return False, "missing_session_id", None, False, None
                    if self._pending_phone_ambiguous:
                        return False, "ambiguous_session", None, False, None
            use_pending = (
                source == "phone"
                and not self._active_session_id
                and bool(self._pending_phone_session_id)
            )
            if source == "phone" and not use_pending and self._active_capture_source == "pc":
                return False, "stale_session", None, False, None
            if use_pending:
                bound_token = self._pending_phone_target_token
                bound_region = self._pending_phone_capture_region_token
                latched_reason = self._pending_phone_blocked_reason
                stale_guard = self._pending_phone_stale_partial
                stale_region = self._pending_phone_region_snapshot
                session_live_type = (
                    self._pending_phone_live_type_enabled
                    if self._pending_phone_live_type_enabled is not None
                    else bool(self.config.live_type_enabled)
                )
                consumed_sid = self._pending_phone_session_id
                self._clear_pending_phone_locked()
            else:
                bound_token = self._capture_target_token
                bound_region = self._capture_region_token
                latched_reason = self._capture_target_blocked_reason
                stale_guard = self._stale_partial_guard
                stale_region = self._stale_region_snapshot
                session_live_type = (
                    self._session_live_type_enabled
                    if self._session_live_type_enabled is not None
                    else bool(self.config.live_type_enabled)
                )
                consumed_sid = sid or self._active_session_id
                self._capture_target_token = None
                self._capture_region_token = None
                self._capture_target_blocked_reason = ""
                self._stale_partial_guard = None
                self._stale_region_snapshot = None
                self._session_live_type_enabled = None
                self._session_live_type_allow_unverified = None
                if not sid or sid == self._active_session_id:
                    self._active_session_id = ""
                    self._active_session_is_tagged = False
                    self._active_session_ambiguous = False
                    self._awaiting_phone_session = False
            if consumed_sid:
                self._mark_session_completed_locked(consumed_sid)

        if is_non_text_shell_window():
            return False, "unfocused_shell", None, session_live_type, None
        if latched_reason:
            return False, latched_reason, None, session_live_type, None
        if use_live_typer and self.live_typer.session_blocked_reason:
            return False, self.live_typer.session_blocked_reason, None, session_live_type, None
        has_live_partial = bool(
            use_live_typer
            and session_live_type
            and (
                self.live_typer.has_active_text
                or (stale_guard is not None and bool(stale_guard[0]))
            )
        )
        if not has_live_partial and bound_region is not None:
            cur_reg = self._current_input_region_token()
            reg_drift = self._region_target_drift_reason(bound_region, cur_reg)
            if reg_drift:
                return False, reg_drift, None, session_live_type, None
        elif bound_token is not None:
            cur_tok = self._current_input_focus_token()
            drift = self._target_drift_reason(bound_token, cur_tok)
            if drift:
                return False, drift, None, session_live_type, None
        return True, "", stale_guard, session_live_type, stale_region

    def _consume_target_state_for_result(
        self,
        *,
        source: str,
        session_id: str = "",
        use_live_typer: bool = False,
        manual: bool = False,
    ) -> tuple[
        bool,
        str,
        tuple[str, tuple[int, int, int, int], float] | None,
    ]:
        """Validate session target binding atomically before any text/command side effect."""
        allowed, block_reason, stale_guard, _live_on, _reg = self._consume_target_state_with_meta(
            source=source,
            session_id=session_id,
            use_live_typer=use_live_typer,
            manual=manual,
        )
        return allowed, block_reason, stale_guard

    def _safe_inject_dictation(
        self,
        final_text: str,
        *,
        source: str,
        window_title: str,
        use_live_typer: bool = False,
        session_id: str = "",
        manual: bool = False,
    ) -> bool:
        """Record text to local anti-loss vault, then inject ONLY if target stayed valid.

        Enforces session-scoped target binding & drift latching across BOTH
        Live-Type ON and OFF, including late finals arriving after early ``idle``.
        """
        non_text_shell = is_non_text_shell_window()
        self.transcript_history.record(
            final_text,
            source=source,
            window_title=window_title,
            unfocused_fallback=non_text_shell or self.is_pill_detached,
        )

        if not manual and self.is_pill_detached:
            clean = final_text.strip()
            with self._lock:
                if clean:
                    self._detached_buffer.append(clean)
                buf_count = len(self._detached_buffer)
                current_state = self._state
            if use_live_typer:
                self.live_typer.reset()
                self._partial_stabilizer.reset()
            self._last_inject_skip_reason = "pill_detached"
            self._emit(
                current_state,
                message=f"Đã giữ {buf_count} đoạn trên Pill — bấm Copy tất cả",
            )
            return False

        (
            allowed,
            block_reason,
            stale_guard,
            session_live_type,
            stale_region,
        ) = self._consume_target_state_with_meta(
            source=source,
            session_id=session_id,
            use_live_typer=use_live_typer and not manual,
            manual=manual,
        )

        def _skip_with_fallback(reason: str) -> bool:
            if use_live_typer and not manual:
                self.live_typer.reset()
            self._last_inject_skip_reason = reason
            logger.info(
                "Dictation injection skipped (%s); preserved text in TranscriptHistory",
                reason,
            )
            with self._lock:
                cb = self._unfocused_fallback_cb
            if cb is not None:
                try:
                    cb(final_text)
                except Exception:
                    logger.debug("Skipped dictation fallback callback failed", exc_info=True)
            return False

        if not allowed:
            return _skip_with_fallback(block_reason)

        if manual:
            self._last_inject_skip_reason = ""
            with self._inject_lock:
                self.injector.inject_text(final_text)
            return True

        effective_live = bool(use_live_typer and session_live_type)

        if effective_live and self.live_typer.has_active_text:
            backspaces, insert_text = self.live_typer.plan_commit(final_text)
            skip_reason = self.live_typer.last_commit_skipped_reason
            if skip_reason:
                return _skip_with_fallback(skip_reason)
            self._last_inject_skip_reason = ""
            with self._inject_lock:
                self._apply_live_replace_locked(backspaces, insert_text)
            return True

        if effective_live and stale_guard is not None:
            stale_text, stale_tok, _stale_ts = stale_guard
            if stale_text:
                cur_tok = self._current_input_focus_token()
                drift = self._target_drift_reason(stale_tok, cur_tok)
                if drift:
                    return _skip_with_fallback(drift)
                if stale_region and stale_region.get("has_region"):
                    cur_reg = self.live_typer._resolve_region_token(None)
                    reg_drift = InPlaceLiveTyper.region_drift_reason_for_snapshot(
                        stale_region,
                        cur_reg,
                        active_text=stale_text,
                        get_tail_digest=self.live_typer._get_tail_digest,
                    )
                    if reg_drift:
                        return _skip_with_fallback(reg_drift)
                backspaces, insert_text = compute_lcp_diff(stale_text, final_text)
                if backspaces > self.live_typer._max_backspaces:
                    return _skip_with_fallback("diff_too_large")
                self._last_inject_skip_reason = ""
                with self._inject_lock:
                    self._apply_live_replace_locked(backspaces, insert_text)
                return True

        if use_live_typer:
            self.live_typer.reset()
        self._last_inject_skip_reason = ""
        with self._inject_lock:
            self.injector.inject_text(final_text)
        return True

    def is_bluetooth_bridge_running(self) -> bool:
        """Return True if the Windows Bluetooth RFCOMM bridge is currently listening."""
        with self._lock:
            provider = self._is_bluetooth_running
        if provider is None:
            return False
        try:
            return bool(provider())
        except Exception:
            return False

    @property
    def state(self) -> AppState:
        """Return the current ``AppState`` safely."""
        with self._lock:
            return self._state

    @property
    def last_transcript(self) -> str:
        """Return the most recent transcribed/injected text or command summary."""
        with self._lock:
            return self._last_transcript

    @property
    def last_error(self) -> str:
        """Return the most recent error message (empty if none)."""
        with self._lock:
            return self._last_error

    def is_phone_connected(self) -> bool:
        """Return True if an Android phone is registered and heartbeat is fresh (< 35s)."""
        return self._phone_session.is_connected()

    def resolve_active_source(self) -> str:
        """Resolve which microphone source will be used on the next toggle (``"phone"`` or ``"pc"``)."""
        if self.config.mic_source == "phone":
            return "phone"
        if self.config.mic_source == "pc":
            return "pc"
        return "phone" if self.is_phone_connected() else "pc"

    def add_listener(self, listener: StateListener) -> None:
        """Register an additional state-change listener."""
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def remove_listener(self, listener: StateListener) -> None:
        """Unregister a previously registered listener."""
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _emit(
        self,
        state: AppState,
        *,
        message: str = "",
        last_transcript: str | None = None,
        error: str = "",
        live_caption: str = "",
    ) -> None:
        phone_connected = self.is_phone_connected()
        phone_device = self.phone_device_name
        phone_transport = self.phone_transport
        with self._lock:
            listeners = list(self._listeners)
            transcript = (
                self._last_transcript if last_transcript is None else last_transcript
            )
            active_capture = self._active_capture_source
            capture_mode = self._capture_mode
            pending_label = (
                self._pending_yellow_plan.summary
                if self._pending_yellow_plan is not None
                else ""
            )
            pending_id = (
                self._pending_yellow_id
                if self._pending_yellow_plan is not None
                else ""
            )
            pending_source = (
                self._pending_yellow_origin
                if self._pending_yellow_plan is not None
                else ""
            )
        active_source = active_capture or self.resolve_active_source()

        event = ControllerEvent(
            state=state,
            message=message,
            last_transcript=transcript,
            error=error,
            active_source=active_source,
            phone_connected=phone_connected,
            phone_device=phone_device,
            phone_transport=phone_transport,
            capture_mode=capture_mode,
            pending_confirm_label=pending_label,
            pending_confirm_id=pending_id,
            pending_confirm_source=pending_source,
            live_caption=live_caption,
            audio_ducked=self.audio_duck.is_active,
            latest_transcript=self.get_latest_transcript_text(),
        )
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("Error inside controller state listener")

    def get_status(self) -> dict[str, Any]:
        """Return JSON-serializable controller health and status metadata."""
        phone_connected = self.is_phone_connected()
        phone_device = self.phone_device_name
        phone_transport = self.phone_transport
        bt_running = self.is_bluetooth_bridge_running()
        with self._lock:
            mic_source = self.config.mic_source
            active_source = (
                "phone"
                if (mic_source == "phone" or (mic_source == "auto" and phone_connected))
                else "pc"
            )
            return {
                "state": self._state.value,
                "language": self.config.language,
                "backend": self.stt_engine.name,
                "hotkey": self.config.hotkey,
                "agent_hotkey": self.config.agent_hotkey,
                "agent_ai_fallback": self.config.agent_ai_fallback,
                "capture_mode": self._capture_mode,
                "pending_confirm_label": (
                    self._pending_yellow_plan.summary
                    if self._pending_yellow_plan is not None
                    else ""
                ),
                "pending_confirm_id": (
                    self._pending_yellow_id
                    if self._pending_yellow_plan is not None
                    else ""
                ),
                "pending_confirm_source": (
                    self._pending_yellow_origin
                    if self._pending_yellow_plan is not None
                    else ""
                ),
                "last_transcript": self._last_transcript,
                "latest_transcript": self.get_latest_transcript_text(),
                "audio_ducked": self.audio_duck.is_active,
                "version": __version__,
                "phone_connected": phone_connected,
                "phone_device": phone_device,
                "phone_transport": phone_transport,
                "bluetooth_bridge_running": bt_running,
                "mic_source": mic_source,
                "active_source": active_source,
                "active_capture_source": self._active_capture_source or "",
                "whisper_model": self.config.whisper_model,
                "whisper_initial_prompt": self.config.whisper_initial_prompt,
                "audio_input_device": self.config.audio_input_device,
                "append_trailing_space": self.config.append_trailing_space,
                "inline_voice_punctuation": self.config.inline_voice_punctuation,
                "tiny_ai_mode": self.config.tiny_ai_mode,
                "tiny_ai_model": self.config.tiny_ai_model,
                "tiny_ai_loaded": self.tiny_ai_editor.is_loaded,
                "stt_loaded": bool(getattr(self.stt_engine, "is_loaded", False)),
                "glossary_enabled": self.config.glossary_enabled,
                "domain_context_enabled": self.config.domain_context_enabled,
                "glossary_updated_at": self.config.glossary_updated_at,
                "live_type_enabled": self.config.live_type_enabled,
                "live_type_allow_unverified_apps": self.config.live_type_allow_unverified_apps,
                "stt_backend": self.config.stt_backend,
                "streaming_vad_enabled": self.config.streaming_vad_enabled,
                "streaming_pause_ms": self.config.streaming_pause_ms,
                "streaming_preview_interval_ms": self.config.streaming_preview_interval_ms,
                "pill_detached": self._pill_detached,
                "detached_count": len(self._detached_buffer),
                "detached_buffer": " ".join(self._detached_buffer),
            }

    @property
    def is_pill_detached(self) -> bool:
        """Return True when the user toggled Pill 'Chuyển tab' (no Live-Type/inject into inputs)."""
        with self._lock:
            return self._pill_detached

    def get_detached_buffer_text(self) -> str:
        """Return all collected segments accumulated while Pill detach mode is active."""
        with self._lock:
            return " ".join(self._detached_buffer)

    def clear_detached_buffer(self) -> None:
        """Clear accumulated detached-mode text buffer."""
        with self._lock:
            self._detached_buffer.clear()
            current_state = self._state
        self._emit(current_state, message="Đã xóa bộ đệm tạm trên Pill")

    def set_pill_detached(self, detached: bool) -> dict[str, Any]:
        """Toggle Pill 'Chuyển tab' mode so in-flight and future segments buffer safely on Pill."""
        val = bool(detached)
        with self._lock:
            self._pill_detached = val
            if not val:
                buf_text = " ".join(self._detached_buffer)
                count = len(self._detached_buffer)
            else:
                buf_text = " ".join(self._detached_buffer)
                count = len(self._detached_buffer)
            current_state = self._state
        if val:
            # Never emit backspaces when detaching: leave existing text untouched.
            self.live_typer.reset()
            self._partial_stabilizer.reset()
            msg = "Chế độ Chuyển tab: BẬT — chỉ ghi lên Pill, không gõ vào ô mới"
        else:
            msg = "Chế độ Chuyển tab: TẮT — gõ trực tiếp vào ô đang chọn"
        self._emit(current_state, message=msg)
        return {
            "pill_detached": val,
            "detached_count": count,
            "detached_buffer": buf_text,
        }

    def set_stt_backend(self, backend: str, *, persist: bool = True) -> None:
        """Switch STT backend (``faster_whisper``, ``sherpa_zipformer``, ``openai_compatible``)."""
        norm = backend.strip().lower()
        if norm not in VALID_STT_BACKENDS:
            raise ValueError(
                f"stt_backend must be one of {sorted(VALID_STT_BACKENDS)}, got {backend!r}."
            )
        old_engine = self.stt_engine
        with self._lock:
            self.config.stt_backend = norm
            current_state = self._state
        try:
            from pockethid_desktop.stt_engine import create_stt_engine

            new_engine = create_stt_engine(self.config)
            self.stt_engine = new_engine
            unload_fn = getattr(old_engine, "unload", None)
            if callable(unload_fn) and old_engine is not new_engine:
                try:
                    unload_fn()
                except Exception:
                    pass
        except Exception:
            logger.exception("Failed to instantiate STT backend %r", norm)
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message=f"Bộ nhận diện: {norm}")

    def set_streaming_vad_options(
        self,
        *,
        enabled: bool | None = None,
        pause_ms: int | None = None,
        preview_interval_ms: int | None = None,
        persist: bool = True,
    ) -> None:
        """Update VAD chunking and preview window parameters."""
        with self._lock:
            if enabled is not None:
                self.config.streaming_vad_enabled = bool(enabled)
            if pause_ms is not None:
                if not (300 <= int(pause_ms) <= 2500):
                    raise ValueError("streaming_pause_ms must be between 300 and 2500.")
                self.config.streaming_pause_ms = int(pause_ms)
            if preview_interval_ms is not None:
                if not (400 <= int(preview_interval_ms) <= 5000):
                    raise ValueError(
                        "streaming_preview_interval_ms must be between 400 and 5000."
                    )
                self.config.streaming_preview_interval_ms = int(preview_interval_ms)
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message="Đã cập nhật cấu hình Streaming VAD")

    def set_language(self, language: str, *, persist: bool = False) -> None:
        """Update active transcription language (``vi``, ``en``, or ``auto``)."""
        normalized = language.strip().lower()
        if normalized not in VALID_LANGUAGES:
            raise ValueError(
                f"language must be one of {sorted(VALID_LANGUAGES)}, got {language!r}."
            )
        with self._lock:
            self.config.language = normalized
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message=f"Ngôn ngữ: {normalized.upper()}")

    def set_mic_source(self, source: str, *, persist: bool = True) -> None:
        """Update microphone source preference (``auto``, ``phone``, or ``pc``).

        If a recording session (Phone or PC) is currently active, cleanly cancels it
        first so ``_active_capture_source`` can never desynchronize from
        ``config.mic_source``.
        """
        normalized = source.strip().lower()
        if normalized not in VALID_MIC_SOURCES:
            raise ValueError(
                f"mic_source must be one of {sorted(VALID_MIC_SOURCES)}, got {source!r}."
            )
        if self.state == AppState.RECORDING:
            self.cancel_recording()
        with self._lock:
            self.config.mic_source = normalized
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        label = _MIC_SOURCE_LABELS.get(normalized, normalized)
        self._emit(current_state, message=f"Mic: {label}")
        if normalized == "pc":
            self.prewarm_stt_async()

    def cycle_quick_mic_source(self, persist: bool = True) -> str:
        """1-click toggle between explicit Phone Mic (``"phone"``) and PC Mic (``"pc"``).

        - If the effective active source is currently ``"phone"``, switches to ``"pc"``.
        - Otherwise (currently ``"pc"``), switches to ``"phone"``.

        Returns:
            The newly selected ``mic_source`` (``"phone"`` or ``"pc"``).
        """
        current_effective = self.resolve_active_source()
        target = "pc" if current_effective == "phone" else "phone"
        self.set_mic_source(target, persist=persist)
        return target

    def set_whisper_model(self, model_size: str, *, persist: bool = True) -> None:
        """Update local ``faster-whisper`` model size and hot-reload on next PC dictation."""
        clean = model_size.strip() if isinstance(model_size, str) else ""
        if not clean:
            raise ValueError("model_size must not be empty.")
        with self._lock:
            self.config.whisper_model = clean
            current_state = self._state
        if isinstance(self.stt_engine, FasterWhisperEngine):
            self.stt_engine.set_model_size(clean)
        if persist:
            save_config(self.config, config_path=self.config_path)
        short_label = clean.rsplit("/", 1)[-1]
        self._emit(current_state, message=f"Model PC: {short_label}")
        if self.resolve_active_source() == "pc":
            self.prewarm_stt_async()

    def set_whisper_initial_prompt(
        self, prompt: str, *, persist: bool = True
    ) -> None:
        """Update the custom VI+EN initial prompt for standard Whisper models."""
        if not isinstance(prompt, str):
            raise ValueError("prompt must be a string.")
        clean = prompt.strip()
        with self._lock:
            self.config.whisper_initial_prompt = clean
            current_state = self._state
        if isinstance(self.stt_engine, FasterWhisperEngine):
            self.stt_engine.set_initial_prompt(clean)
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message="Đã cập nhật từ vựng VI+EN")

    def prewarm_stt_async(self) -> None:
        """Pre-load the active FasterWhisper model in a daemon thread ONLY if already cached."""
        engine = self.stt_engine
        if not isinstance(engine, FasterWhisperEngine) or engine.is_loaded:
            return

        def _worker() -> None:
            try:
                engine.prewarm_if_cached()
            except Exception:
                logger.debug("Background STT pre-warm ignored error", exc_info=True)

        threading.Thread(
            target=_worker,
            name="pockethid-stt-prewarm",
            daemon=True,
        ).start()

    def set_audio_device(
        self, device: str | None, *, persist: bool = True
    ) -> None:
        """Update the PC microphone input device live (``None`` or ``""`` = default)."""
        clean = "" if device is None else str(device).strip()
        with self._lock:
            self.config.audio_input_device = clean
            current_state = self._state
        if hasattr(self.recorder, "device"):
            setattr(self.recorder, "device", clean or None)
        if persist:
            save_config(self.config, config_path=self.config_path)
        label = clean if clean else "Mặc định"
        self._emit(current_state, message=f"Micro PC: {label}")

    def set_append_trailing_space(
        self, enabled: bool, *, persist: bool = True
    ) -> None:
        """Toggle automatic trailing space after each dictated utterance."""
        value = bool(enabled)
        with self._lock:
            self.config.append_trailing_space = value
            self._parser.append_trailing_space = value
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(
            current_state,
            message="Tự thêm dấu cách: BẬT" if value else "Tự thêm dấu cách: TẮT",
        )

    def set_inline_voice_punctuation(
        self, enabled: bool, *, persist: bool = True
    ) -> None:
        """Toggle spoken inline punctuation & line-break conversion."""
        value = bool(enabled)
        with self._lock:
            self.config.inline_voice_punctuation = value
            self._parser.enable_inline_punctuation = value
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(
            current_state,
            message="Dấu câu giọng nói: BẬT" if value else "Dấu câu giọng nói: TẮT",
        )

    def set_live_type_allow_unverified_apps(
        self, enabled: bool, *, persist: bool = True
    ) -> None:
        """Opt in/out of Live-Type on apps without Win32 Edit proof (Chrome/VS Code/Zalo/IDE)."""
        value = bool(enabled)
        with self._lock:
            self.config.live_type_allow_unverified_apps = value
            current_state = self._state
            session_active = (
                self._state in (AppState.RECORDING, AppState.TRANSCRIBING)
                or bool(self._active_session_id)
                or bool(self._pending_phone_session_id)
                or self.live_typer.has_active_text
            )
        if persist:
            save_config(self.config, config_path=self.config_path)
        msg = (
            "Live-Type trên Chrome/IDE: BẬT (áp dụng phiên tiếp theo)"
            if value and session_active
            else (
                "Live-Type trên Chrome/IDE: BẬT — cẩn trọng khi dời con trỏ"
                if value
                else (
                    "Live-Type trên Chrome/IDE: TẮT (áp dụng phiên tiếp theo)"
                    if session_active
                    else "Live-Type trên Chrome/IDE: TẮT"
                )
            )
        )
        self._emit(current_state, message=msg)

    def set_live_type_enabled(
        self, enabled: bool, *, persist: bool = True
    ) -> None:
        """Toggle experimental In-Place Live-Type starting from the next recording session."""
        value = bool(enabled)
        with self._lock:
            self.config.live_type_enabled = value
            current_state = self._state
            session_active = (
                self._state in (AppState.RECORDING, AppState.TRANSCRIBING)
                or bool(self._active_session_id)
                or bool(self._pending_phone_session_id)
                or self.live_typer.has_active_text
            )
        if not value and not session_active:
            self.live_typer.reset()
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(
            current_state,
            message="Gõ trực tiếp tại con trỏ: BẬT (áp dụng phiên tiếp theo)"
            if value and session_active
            else ("Gõ trực tiếp tại con trỏ: BẬT" if value else (
                "Gõ trực tiếp tại con trỏ: TẮT (áp dụng phiên tiếp theo)"
                if session_active
                else "Gõ trực tiếp tại con trỏ: TẮT"
            )),
        )

    def _apply_live_replace_locked(self, backspaces: int, text: str) -> None:
        """Atomically apply ``backspaces`` + ``text`` to the active cursor (caller holds ``_inject_lock``)."""
        if backspaces <= 0 and not text:
            return
        replace_fn = getattr(self.injector, "replace_text", None)
        if callable(replace_fn):
            replace_fn(backspaces, text)
            return
        for _ in range(max(0, int(backspaces))):
            self.injector.execute_command(VoiceCommand.BACKSPACE)
        if text:
            self.injector.inject_text(text)

    def inject_remote_mouse(
        self,
        *,
        dx: int = 0,
        dy: int = 0,
        wheel: int = 0,
        action: str = "",
    ) -> dict[str, Any]:
        """Inject a relative mouse move, scroll wheel, or click from iPhone/LAN remote."""
        clean_action = action.strip().lower() if isinstance(action, str) else ""
        if clean_action not in VALID_MOUSE_ACTIONS:
            raise ValueError(
                f"action must be one of {sorted(VALID_MOUSE_ACTIONS)}, got {action!r}."
            )
        mouse_fn = getattr(self.injector, "inject_mouse", None)
        if callable(mouse_fn):
            with self._inject_lock:
                mouse_fn(dx=int(dx), dy=int(dy), wheel=int(wheel), action=clean_action)
        return {
            "action": "mouse",
            "dx": int(dx),
            "dy": int(dy),
            "wheel": int(wheel),
            "mouse_action": clean_action,
        }

    def set_tiny_ai_mode(self, mode: str, *, persist: bool = True) -> None:
        """Update offline Tiny AI editing mode (``"off"``, ``"format"``, or ``"polish"``)."""
        normalized = mode.strip().lower() if isinstance(mode, str) else ""
        if normalized not in TINY_AI_MODES:
            raise ValueError(
                f"tiny_ai_mode must be one of {sorted(TINY_AI_MODES)}, got {mode!r}."
            )
        with self._lock:
            self.config.tiny_ai_mode = normalized
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        labels = {
            "off": "Tắt",
            "format": "Chuẩn hóa & Ngắt dòng",
            "polish": "Biên soạn gọn gàng",
        }
        self._emit(current_state, message=f"Tiny AI: {labels.get(normalized, normalized)}")

    def set_tiny_ai_model(self, model_name: str, *, persist: bool = True) -> None:
        """Switch offline Tiny AI CTranslate2 model repo/path live."""
        clean = model_name.strip() if isinstance(model_name, str) else ""
        if not clean:
            raise ValueError("tiny_ai_model must not be empty.")
        with self._lock:
            self.config.tiny_ai_model = clean
            current_state = self._state
        self.tiny_ai_editor.set_model_name(clean)
        if persist:
            save_config(self.config, config_path=self.config_path)
        short_name = clean.rsplit("/", 1)[-1]
        self._emit(current_state, message=f"Model AI: {short_name}")

    def set_agent_ai_fallback(self, enabled: bool, *, persist: bool = True) -> None:
        """Toggle Tier-2 local Tiny AI Agent fallback for natural-language commands."""
        flag = bool(enabled)
        with self._lock:
            self.config.agent_ai_fallback = flag
            self.agent_engine.ai_fallback_enabled = flag
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(
            current_state,
            message=f"AI Agent Fallback: {'BẬT' if flag else 'TẮT'}",
        )

    def set_audio_duck_mode(self, mode: str, *, persist: bool = True) -> None:
        """Update PC audio ducking/muting mode during active voice capture."""
        norm = str(mode).strip().lower()
        if norm not in AUDIO_DUCK_MODES:
            raise ValueError(f"audio_duck_mode must be one of {sorted(AUDIO_DUCK_MODES)}, got {mode!r}.")
        with self._lock:
            self.config.audio_duck_mode = norm
            current_state = self._state
        if norm == "keep":
            self.audio_duck.release_all()
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message=f"Âm thanh PC khi ghi âm: {norm}")

    def set_audio_duck_exclude_headphones(self, enabled: bool, *, persist: bool = True) -> None:
        """Toggle skipping audio ducking/muting when headphones/headset are active."""
        flag = bool(enabled)
        with self._lock:
            self.config.audio_duck_exclude_headphones = flag
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(current_state, message=f"Loại trừ tai nghe: {'BẬT' if flag else 'TẮT'}")

    def set_eval_logging_enabled(self, enabled: bool, *, persist: bool = True) -> None:
        """Toggle opt-in local 6-stage AI comparison trace logging (default OFF)."""
        flag = bool(enabled)
        with self._lock:
            self.config.eval_logging_enabled = flag
            self.eval_logger.enabled = flag
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        self._emit(
            current_state,
            message=f"Ghi đối chiếu AI cục bộ: {'BẬT' if flag else 'TẮT'}",
        )

    def list_eval_traces(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Return newest-first non-expired local evaluation traces (bounded)."""
        cap = max(1, min(500, int(limit)))
        entries = self.eval_logger.list_entries()
        return list(reversed(entries[-cap:]))

    def submit_eval_feedback(
        self,
        trace_id: str,
        *,
        user_status: str,
        user_edited: str = "",
        feedback_reason: str = "",
    ) -> bool:
        """Attach user review feedback (accepted / rejected_undo / edited) to a trace."""
        return self.eval_logger.record_feedback(
            trace_id,
            user_status=user_status,
            user_edited=user_edited,
            feedback_reason=feedback_reason,
        )

    def clear_eval_traces(self) -> None:
        """Delete all locally saved opt-in evaluation traces immediately."""
        self.eval_logger.clear()

    def set_agent_macros(
        self, macros: Mapping[str, str], *, persist: bool = True
    ) -> None:
        """Update custom spoken macros for Agent mode."""
        clean = {
            str(k).strip().lower(): str(v).strip().lower()
            for k, v in macros.items()
            if str(k).strip() and str(v).strip()
        }
        with self._lock:
            self.config.agent_macros = clean
            self.agent_engine.set_macros(clean)
        if persist:
            save_config(self.config, config_path=self.config_path)

    def _sanitize_glossary_keywords(self, raw_keywords: Sequence[Any]) -> list[str]:
        seen: set[str] = set()
        cleaned_kw: list[str] = []
        for kw in raw_keywords:
            item = " ".join(str(kw).strip().split())[:80]
            if item and item.lower() not in seen:
                seen.add(item.lower())
                cleaned_kw.append(item)
            if len(cleaned_kw) >= 80:
                break
        return cleaned_kw

    def _sanitize_glossary_aliases(self, raw_aliases: Mapping[Any, Any]) -> dict[str, str]:
        cleaned_al: dict[str, str] = {}
        for k, v in raw_aliases.items():
            key = str(k).strip().lower()[:80]
            val = str(v).strip()[:80]
            if key and val:
                cleaned_al[key] = val
            if len(cleaned_al) >= 150:
                break
        return cleaned_al

    def _rebuild_effective_glossary_locked(self) -> None:
        _eff_kws, eff_aliases = build_effective_glossary(
            enabled_packs=self.config.enabled_glossary_packs,
            custom_packs=self.config.custom_glossary_packs,
            user_keywords=self.config.user_keywords,
            user_aliases=self.config.user_aliases,
        )
        self.glossary.set_aliases(eff_aliases, include_defaults=False)

    def set_glossary_settings(
        self,
        *,
        glossary_enabled: bool | None = None,
        domain_context_enabled: bool | None = None,
        enabled_glossary_packs: Sequence[str] | None = None,
        custom_glossary_packs: Sequence[Mapping[str, Any]] | None = None,
        user_keywords: Sequence[str] | None = None,
        user_aliases: Mapping[str, str] | None = None,
        updated_at: int | None = None,
        persist: bool = True,
        push_remote: bool = True,
    ) -> None:
        """Update Personal Glossary Auto-Correct & Domain Context Window live."""
        resolved_ts = (
            max(0, int(updated_at))
            if updated_at is not None and not isinstance(updated_at, bool)
            else int(time.time())
        )
        with self._lock:
            needs_rebuild = False
            if glossary_enabled is not None:
                self.config.glossary_enabled = bool(glossary_enabled)
                self.glossary.enabled = bool(glossary_enabled)
            if domain_context_enabled is not None:
                enabled_dom = bool(domain_context_enabled)
                self.config.domain_context_enabled = enabled_dom
                self.context_window.enabled = enabled_dom
                if not enabled_dom:
                    self.context_window.clear()
            if enabled_glossary_packs is not None:
                self.config.enabled_glossary_packs = list(enabled_glossary_packs)
                needs_rebuild = True
            if custom_glossary_packs is not None:
                self.config.custom_glossary_packs = [
                    dict(p) for p in custom_glossary_packs if isinstance(p, Mapping)
                ]
                needs_rebuild = True
            if user_keywords is not None:
                self.config.user_keywords = self._sanitize_glossary_keywords(user_keywords)
            if user_aliases is not None:
                cleaned_al = self._sanitize_glossary_aliases(user_aliases)
                self.config.user_aliases = cleaned_al
                needs_rebuild = True
            if needs_rebuild:
                self.config.validate()
                self._rebuild_effective_glossary_locked()
            self.config.glossary_updated_at = resolved_ts
            current_state = self._state
            push_fn = self._glossary_push_fn
        if persist:
            save_config(self.config, config_path=self.config_path)
        if push_remote and push_fn is not None:
            try:
                push_fn(self.get_glossary_sync_payload())
            except Exception:
                logger.debug("Failed pushing glossary update to connected phone", exc_info=True)
        self._emit(current_state, message="Đã cập nhật Từ điển & Ngữ cảnh")

    def get_glossary_sync_payload(self) -> dict[str, Any]:
        """Return portable glossary payload for ``1 Phone <-> Multiple PCs`` sync.

        Excludes ephemeral local context (``window_title``, ``recent_sentences``).
        """
        with self._lock:
            return {
                "glossary_enabled": bool(self.config.glossary_enabled),
                "domain_context_enabled": bool(self.config.domain_context_enabled),
                "user_keywords": list(self.config.user_keywords),
                "user_aliases": dict(self.config.user_aliases),
                "updated_at": int(self.config.glossary_updated_at),
                "migration_version": int(self.config.glossary_migration_version),
            }

    def merge_glossary_sync(
        self,
        payload: Mapping[str, Any],
        *,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Merge an incoming portable glossary using strict Last-Write-Wins (``updated_at``)."""
        if not isinstance(payload, Mapping):
            raise ValueError("glossary sync payload must be a JSON object.")

        raw_ts = payload.get("updated_at", 0)
        if isinstance(raw_ts, bool) or not isinstance(raw_ts, (int, float)):
            raise ValueError("field updated_at must be a non-negative integer.")
        incoming_ts = max(0, int(raw_ts))

        with self._lock:
            local_ts = int(self.config.glossary_updated_at)

        if incoming_ts < local_ts:
            return {"action": "keep_local", "glossary": self.get_glossary_sync_payload()}

        raw_g_en = payload.get("glossary_enabled")
        raw_d_en = payload.get("domain_context_enabled")
        raw_kw = payload.get("user_keywords")
        raw_al = payload.get("user_aliases")

        if raw_g_en is not None and not isinstance(raw_g_en, bool):
            raise ValueError("field glossary_enabled must be a boolean.")
        if raw_d_en is not None and not isinstance(raw_d_en, bool):
            raise ValueError("field domain_context_enabled must be a boolean.")
        if raw_kw is not None and not isinstance(raw_kw, list):
            raise ValueError("field user_keywords must be a list of strings.")
        if raw_al is not None and not isinstance(raw_al, Mapping):
            raise ValueError("field user_aliases must be a JSON object.")

        raw_mig = payload.get("migration_version", 0)
        try:
            incoming_mig = int(raw_mig) if not isinstance(raw_mig, bool) else 0
        except (TypeError, ValueError):
            incoming_mig = 0
        removed_aliases: list[str] = []
        if raw_al is not None and incoming_mig < CURRENT_GLOSSARY_MIGRATION_VERSION:
            raw_al, removed_aliases = strip_deprecated_default_aliases(raw_al)

        with self._lock:
            local_g_en = bool(self.config.glossary_enabled)
            local_d_en = bool(self.config.domain_context_enabled)
            local_kw = list(self.config.user_keywords)
            local_al = dict(self.config.user_aliases)
            local_mig = int(self.config.glossary_migration_version)

        if incoming_ts == local_ts:
            same_content = (
                (raw_g_en is None or raw_g_en == local_g_en)
                and (raw_d_en is None or raw_d_en == local_d_en)
                and (raw_kw is None or raw_kw == local_kw)
                and (raw_al is None or dict(raw_al) == local_al)
            )
            if same_content and not removed_aliases and incoming_mig >= local_mig:
                return {"action": "in_sync", "glossary": self.get_glossary_sync_payload()}
            if removed_aliases or incoming_mig < local_mig:
                # Local migrated state is newer semantically; bump timestamp so peer updates.
                self.set_glossary_settings(
                    updated_at=local_ts + 1,
                    persist=persist,
                    push_remote=False,
                )
                return {"action": "migrated", "glossary": self.get_glossary_sync_payload()}
            if not same_content:
                return {"action": "needs_sync", "glossary": self.get_glossary_sync_payload()}
            return {"action": "in_sync", "glossary": self.get_glossary_sync_payload()}

        effective_ts = incoming_ts + 1 if removed_aliases else incoming_ts
        self.set_glossary_settings(
            glossary_enabled=raw_g_en,
            domain_context_enabled=raw_d_en,
            user_keywords=raw_kw,
            user_aliases=raw_al,
            updated_at=effective_ts,
            persist=persist,
            push_remote=False,
        )
        return {
            "action": "migrated" if removed_aliases else "updated",
            "glossary": self.get_glossary_sync_payload(),
        }

    def get_glossary_state(self) -> dict[str, Any]:
        """Return live Personal Glossary & Domain Context Window snapshot for UI."""
        ctx_snap = self.context_window.snapshot()
        with self._lock:
            return {
                "glossary_enabled": self.config.glossary_enabled,
                "domain_context_enabled": self.config.domain_context_enabled,
                "enabled_glossary_packs": list(self.config.enabled_glossary_packs),
                "custom_glossary_packs": [dict(p) for p in self.config.custom_glossary_packs],
                "builtin_glossary_packs": get_builtin_glossary_packs_meta(),
                "user_keywords": list(self.config.user_keywords),
                "user_aliases": dict(self.config.user_aliases),
                "updated_at": int(self.config.glossary_updated_at),
                "window_title": ctx_snap["window_title"],
                "recent_sentences": ctx_snap["recent_sentences"],
            }

    def _apply_personal_glossary(self, text: str) -> str:
        if not text:
            return text
        return self.glossary.apply(text)

    def _effective_dictation_prompt(self) -> str:
        with self._lock:
            base = self.config.whisper_initial_prompt
            keywords = (
                list(self.config.user_keywords)
                if self.config.domain_context_enabled
                else []
            )
        return build_dictation_prompt(base, keywords)

    def _capture_agent_focus_token(self) -> tuple[int, int, int, int]:
        """Return ``(top_hwnd, focus_hwnd, caret_hwnd, caret_top)`` for Agent target binding."""
        hwnd = int(get_foreground_window_hwnd() or 0)
        if hwnd == 0:
            return (0, 0, 0, 0)
        try:
            tok = get_foreground_focus_token()
            if tok and int(tok[0] or 0) == hwnd:
                return (
                    hwnd,
                    int(tok[1] or 0),
                    int(tok[2] or 0),
                    int(tok[3] or 0),
                )
        except Exception:
            logger.debug("Agent focus token lookup failed", exc_info=True)
        return (hwnd, 0, 0, 0)

    def _clear_pending_yellow_locked(self) -> None:
        self._pending_yellow_gen += 1
        self._pending_yellow_plan = None
        self._pending_yellow_id = ""
        self._pending_yellow_hwnd = 0
        self._pending_yellow_focus_token = (0, 0, 0, 0)
        self._pending_yellow_origin = "pc"
        timer = self._pending_yellow_timer
        self._pending_yellow_timer = None
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass

    def _schedule_pending_yellow_expiry(self, generation: int) -> None:
        def _on_expire() -> None:
            expired = False
            with self._lock:
                if (
                    self._pending_yellow_gen == generation
                    and self._pending_yellow_plan is not None
                ):
                    self._pending_yellow_plan = None
                    self._pending_yellow_id = ""
                    self._pending_yellow_hwnd = 0
                    self._pending_yellow_origin = "pc"
                    self._pending_yellow_timer = None
                    expired = True
                    cur_state = self._state
            if expired:
                self._emit(cur_state, message="Đã hủy xác nhận lệnh (hết giờ)")

        timer = threading.Timer(YELLOW_CONFIRM_TIMEOUT_SECONDS, _on_expire)
        timer.daemon = True
        with self._lock:
            if self._pending_yellow_gen == generation:
                self._pending_yellow_timer = timer
                timer.start()

    def _run_agent_plan_steps(self, plan: AgentPlan, *, source: str, duration_s: float) -> None:
        inject_hotkey_fn = getattr(self.injector, "inject_hotkey", None)
        inject_text_fn = getattr(self.injector, "inject_text", None)
        with self._inject_lock:
            for step in plan.steps:
                count = max(1, min(10, int(getattr(step, "repeat", 1))))
                step_text = str(getattr(step, "text", "") or "")
                for idx in range(count):
                    if step_text:
                        if callable(inject_text_fn):
                            inject_text_fn(step_text)
                    elif step.keys and callable(inject_hotkey_fn):
                        inject_hotkey_fn(step.keys)
                    if idx < count - 1:
                        time.sleep(0.025)
                if step.sleep_after_ms > 0:
                    time.sleep(step.sleep_after_ms / 1000.0)
        self.usage_stats.record_command(source=source, recording_seconds=duration_s)

    def execute_agent_utterance(
        self,
        text: str,
        *,
        source: str = "pc",
        duration_s: float = 0.0,
        session_id: str | None = None,
        manual: bool = False,
    ) -> dict[str, Any]:
        """Plan and execute (or confirm/block) a spoken Agent control command."""
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")

        stale_reason = self._validate_incoming_session(
            session_id, source=source, manual=manual
        )
        if stale_reason:
            logger.info(
                "Agent utterance ignored (%s, session=%r, source=%s)",
                stale_reason,
                session_id,
                source,
            )
            return {"action": "stale_ignored", "reason": stale_reason}

        clean_sid = str(session_id or "").strip()
        plan = self.agent_engine.plan(text)

        # P0-06: verify session target binding BEFORE executing any target-sensitive
        # Agent step (including GREEN commands like Ctrl+V, Ctrl+A, Enter, Backspace).
        if (
            plan.safety != AgentSafetyLevel.RED
            and plan.steps
            and self._is_target_sensitive_agent_plan(plan)
        ):
            if manual:
                if is_non_text_shell_window():
                    return {
                        "action": "agent_skipped",
                        "reason": "unfocused_shell",
                        "safety": plan.safety.value,
                        "summary": plan.summary,
                        "raw_text": text,
                    }
                # P0-05: Never mutate, paste, or change selection (e.g. Ctrl+A, Ctrl+F)
                # while an active OR pending live-typed partial owns editor tail text.
                mutating_live = self._has_live_or_pending_partial() and any(
                    bool(getattr(s, "text", ""))
                    or tuple(str(k).strip().lower() for k in (getattr(s, "keys", ()) or ()))
                    != ("ctrl", "c")
                    for s in plan.steps
                )
                if mutating_live:
                    return {
                        "ok": False,
                        "action": "deferred_recording_active",
                        "error": "recording_active",
                        "kept_draft": True,
                        "message": "Đang ghi âm trực tiếp — đã giữ lệnh, hãy gửi sau khi ghi âm xong",
                        "summary": plan.summary,
                        "raw_text": text,
                    }
            else:
                with self._lock:
                    has_bound_target = (
                        self._capture_target_token is not None
                        or bool(self._capture_target_blocked_reason)
                        or (
                            source == "phone"
                            and not self._active_session_id
                            and (
                                self._pending_phone_target_token is not None
                                or bool(self._pending_phone_blocked_reason)
                            )
                        )
                    )
                if has_bound_target:
                    cmd_allowed, cmd_reason, _ = self._consume_target_state_for_result(
                        source=source,
                        session_id=clean_sid,
                        use_live_typer=False,
                        manual=False,
                    )
                    if not cmd_allowed:
                        with self._lock:
                            if clean_sid == self._active_session_id:
                                self._active_session_id = ""
                                self._active_session_is_tagged = False
                                self._active_session_ambiguous = False
                                self._awaiting_phone_session = False
                            self._cancel_phone_finish_timer_locked()
                            if self._active_capture_source == source:
                                self._state = AppState.IDLE
                                self._active_capture_source = None
                                self._capture_mode = "dictation"
                                self._idle_event.set()
                            cur_st = self._state
                        if source == "phone":
                            self._release_phone_audio_duck()
                            if self.is_phone_connected():
                                self._phone_session.update_status("idle")
                        self.live_typer.reset()
                        logger.info(
                            "Agent command skipped (%s, safety=%s, source=%s): %r -> %s",
                            cmd_reason,
                            plan.safety.value,
                            source,
                            text,
                            plan.summary,
                        )
                        self._emit(
                            cur_st,
                            message="Chưa thực thi lệnh — Đích nhập đã thay đổi",
                        )
                        return {
                            "action": "agent_skipped",
                            "reason": cmd_reason,
                            "safety": plan.safety.value,
                            "summary": plan.summary,
                            "raw_text": text,
                        }
                elif (
                    plan.safety == AgentSafetyLevel.GREEN
                    and is_non_text_shell_window()
                ):
                    return {
                        "action": "agent_skipped",
                        "reason": "unfocused_shell",
                        "safety": plan.safety.value,
                        "summary": plan.summary,
                        "raw_text": text,
                    }

        with self._lock:
            is_pc_active = self._active_capture_source == "pc"
            if clean_sid:
                self._mark_session_completed_locked(clean_sid)
                if clean_sid == self._active_session_id:
                    self._active_session_id = ""
                    self._active_session_is_tagged = False
                    self._active_session_ambiguous = False
                    self._awaiting_phone_session = False
                if clean_sid == self._pending_phone_session_id:
                    self._clear_pending_phone_locked()
            if not manual and (source == "pc" or not is_pc_active):
                self._cancel_phone_finish_timer_locked()
            self._clear_pending_yellow_locked()
            # Never clobber an active PC recording when a remote phone Agent command arrives.
            if (not manual and self._active_capture_source == source) or (
                source == "pc" and self._state != AppState.IDLE
            ):
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._idle_event.set()
            current_state = self._state
        if not manual and (source == "pc" or not is_pc_active):
            self.live_typer.reset()

        if source == "phone" and not manual:
            self._release_phone_audio_duck()
            if self.is_phone_connected():
                self._phone_session.update_status("idle")

        if plan.safety == AgentSafetyLevel.RED:
            msg = f"🛑 {plan.blocked_reason}"
            logger.warning("Agent BLOCKED (%s): %r -> %s", source, text, plan.blocked_reason)
            self._emit(current_state, message=msg)
            return {
                "action": "agent_blocked",
                "safety": "red",
                "reason": plan.blocked_reason,
                "raw_text": text,
            }

        if not plan.steps:
            short = text.strip()[:30]
            msg = f"⚡ Chưa hiểu lệnh: {short}" if short else "⚡ Không nghe rõ lệnh"
            logger.info("Agent UNMATCHED (%s): %r", source, text)
            self._emit(current_state, message=msg)
            return {
                "action": "agent_unmatched",
                "safety": "green",
                "raw_text": text,
            }

        if plan.safety == AgentSafetyLevel.YELLOW:
            target_token = self._capture_agent_focus_token()
            target_hwnd = target_token[0]
            plan_id = uuid.uuid4().hex[:12]
            with self._lock:
                self._pending_yellow_gen += 1
                gen = self._pending_yellow_gen
                self._pending_yellow_plan = plan
                self._pending_yellow_id = plan_id
                self._pending_yellow_hwnd = target_hwnd
                self._pending_yellow_focus_token = target_token
                self._pending_yellow_origin = str(source or "pc").strip().lower() or "pc"
            self._schedule_pending_yellow_expiry(gen)
            msg = f"⚠️ Xác nhận bấm {plan.summary}?"
            logger.info(
                "Agent YELLOW confirm (%s, id=%s, hwnd=%s): %r -> %s",
                source,
                plan_id,
                target_hwnd,
                text,
                plan.summary,
            )
            self._emit(current_state, message=msg)
            return {
                "action": "agent_confirm",
                "safety": "yellow",
                "plan_id": plan_id,
                "summary": plan.summary,
                "tier": plan.tier,
                "steps": [list(s.keys) for s in plan.steps],
                "raw_text": text,
            }

        # Defense-in-depth: any selection/editor Agent command invalidates uncommitted partials.
        if (
            self._is_target_sensitive_agent_plan(plan)
            and any(
                bool(getattr(s, "text", ""))
                or tuple(str(k).strip().lower() for k in (getattr(s, "keys", ()) or ()))
                != ("ctrl", "c")
                for s in plan.steps
            )
            and self._has_live_or_pending_partial()
        ):
            self._invalidate_live_partial_for_external_edit("selection_changed")

        self._run_agent_plan_steps(plan, source=source, duration_s=duration_s)
        summary_str = f"⚡ {plan.summary}"
        with self._lock:
            self._last_transcript = summary_str
        logger.info(
            "Agent EXECUTED (%s, %s): %r -> %s",
            source,
            plan.tier,
            text,
            plan.summary,
        )
        self._emit(
            current_state,
            message=f"⚡ Đã bấm {plan.summary}",
            last_transcript=summary_str,
        )
        return {
            "action": "agent_executed",
            "safety": "green",
            "summary": plan.summary,
            "tier": plan.tier,
            "steps": [list(s.keys) for s in plan.steps],
            "raw_text": text,
        }

    def confirm_pending_agent_action(
        self,
        *,
        plan_id: str | None = None,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Execute a Yellow-tier Agent plan ONLY when ID, source, window, and control match.

        Fail-closed P0 contract:
        - Missing, empty, or mismatched ``plan_id`` is rejected without firing keys.
        - Mismatched ``source`` (when provided) is rejected without firing keys.
        - Unknown initial/current target HWND (``0``), switched top-level window,
          switched child focus control, or moved caret control/line aborts safely.
        """
        clean_id = str(plan_id).strip() if plan_id is not None else ""
        if not clean_id:
            return {"action": "agent_confirm_rejected", "reason": "missing_plan_id"}
        clean_src = str(source).strip().lower() if source is not None else ""
        if not clean_src:
            return {"action": "agent_confirm_rejected", "reason": "missing_source"}

        with self._lock:
            plan = self._pending_yellow_plan
            pending_id = self._pending_yellow_id
            pending_hwnd = self._pending_yellow_hwnd
            pending_token = self._pending_yellow_focus_token
            origin_source = (self._pending_yellow_origin or "pc").strip().lower()
            cur_state = self._state
            if plan is None:
                return {"action": "noop"}
            if clean_id != pending_id:
                return {"action": "agent_confirm_mismatch", "reason": "plan_id_mismatch"}
            if clean_src != origin_source:
                return {
                    "action": "agent_confirm_mismatch",
                    "reason": "source_mismatch",
                }
            self._clear_pending_yellow_locked()

        cur_token = self._capture_agent_focus_token()
        cur_hwnd, cur_focus, cur_caret, cur_top = cur_token
        _, pend_focus, pend_caret, pend_top = pending_token
        if pending_hwnd == 0 or cur_hwnd == 0:
            logger.info(
                "Agent YELLOW aborted (id=%s): target hwnd unknown (%s -> %s)",
                pending_id,
                pending_hwnd,
                cur_hwnd,
            )
            self._emit(
                cur_state,
                message="⚠️ Đã hủy xác nhận vì không xác định được cửa sổ đích",
            )
            return {
                "action": "agent_confirm_aborted",
                "reason": "target_unknown",
            }
        if cur_hwnd != pending_hwnd:
            logger.info(
                "Agent YELLOW aborted (id=%s): foreground hwnd changed %s -> %s",
                pending_id,
                pending_hwnd,
                cur_hwnd,
            )
            self._emit(
                cur_state,
                message="⚠️ Đã hủy xác nhận vì cửa sổ đích đã thay đổi",
            )
            return {
                "action": "agent_confirm_aborted",
                "reason": "window_switched",
            }
        if pend_focus != 0 and (cur_focus == 0 or cur_focus != pend_focus):
            logger.info(
                "Agent YELLOW aborted (id=%s): child focus changed %s -> %s",
                pending_id,
                pend_focus,
                cur_focus,
            )
            self._emit(
                cur_state,
                message="⚠️ Đã hủy xác nhận vì ô nhập đích đã thay đổi",
            )
            return {
                "action": "agent_confirm_aborted",
                "reason": "focus_changed",
            }
        if pend_caret != 0 and (
            cur_caret == 0 or cur_caret != pend_caret or cur_top != pend_top
        ):
            logger.info(
                "Agent YELLOW aborted (id=%s): caret control/line changed (%s,%s) -> (%s,%s)",
                pending_id,
                pend_caret,
                pend_top,
                cur_caret,
                cur_top,
            )
            self._emit(
                cur_state,
                message="⚠️ Đã hủy xác nhận vì vị trí con trỏ đã thay đổi",
            )
            return {
                "action": "agent_confirm_aborted",
                "reason": "focus_changed",
            }

        self._run_agent_plan_steps(plan, source=origin_source, duration_s=0.0)
        summary_str = f"⚡ {plan.summary}"
        with self._lock:
            self._last_transcript = summary_str
        logger.info(
            "Agent YELLOW confirmed & executed (origin=%s, id=%s): %s",
            origin_source,
            pending_id,
            plan.summary,
        )
        self._emit(
            cur_state,
            message=f"⚡ Đã bấm {plan.summary}",
            last_transcript=summary_str,
        )
        return {
            "action": "agent_executed",
            "safety": "yellow",
            "summary": plan.summary,
            "steps": [list(s.keys) for s in plan.steps],
        }

    def dismiss_pending_agent_action(self) -> bool:
        """Cancel a pending Yellow-tier Agent confirmation without firing keys."""
        with self._lock:
            had_pending = self._pending_yellow_plan is not None
            self._clear_pending_yellow_locked()
            cur_state = self._state
        if had_pending:
            self._emit(cur_state, message="Đã hủy lệnh")
        return had_pending

    def unload_ai_models(self) -> dict[str, bool]:
        """Release loaded STT and Tiny AI models from RAM on demand."""
        stt_unloaded = False
        if isinstance(self.stt_engine, FasterWhisperEngine):
            stt_unloaded = self.stt_engine.unload()
        elif hasattr(self.stt_engine, "unload") and callable(self.stt_engine.unload):
            stt_unloaded = bool(self.stt_engine.unload())
        tiny_unloaded = self.tiny_ai_editor.unload()
        with self._lock:
            current_state = self._state
        self._emit(current_state, message="Đã giải phóng RAM model AI")
        return {"stt_unloaded": stt_unloaded, "tiny_ai_unloaded": tiny_unloaded}

    def update_phone_telemetry(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Record a live phone RAM/battery/lock-screen telemetry snapshot."""
        return self.usage_stats.update_phone_telemetry(payload)

    def get_usage_summary(self) -> dict[str, Any]:
        """Return aggregated today/7-day/all-time ROI stats and live device telemetry."""
        return self.usage_stats.get_summary(
            phone_connected=self.is_phone_connected(),
            phone_device=self.phone_device_name,
            phone_transport=self.phone_transport,
        )

    def get_pc_telemetry_payload(self) -> dict[str, Any]:
        """Build compact ``pc_telemetry`` frame payload to push to connected Android."""
        summary = self.get_usage_summary()
        laptop = summary["laptop"]
        with self._lock:
            tiny_mode = self.config.tiny_ai_mode
        return {
            "cmd": "pc_telemetry",
            "battery_pct": laptop["battery_pct"],
            "charging": laptop["charging"],
            "app_ram_mb": laptop["app_ram_mb"],
            "sys_ram_used_pct": laptop["sys_ram_used_pct"],
            "tiny_ai_mode": tiny_mode,
        }

    def _cancel_phone_finish_timer_locked(self) -> None:
        self._phone_finish_generation += 1
        timer = self._phone_finish_timer
        self._phone_finish_timer = None
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass

    def _schedule_phone_finish_watchdog(self, generation: int) -> None:
        def _on_timeout() -> None:
            timed_out = False
            with self._lock:
                if (
                    self._phone_finish_generation == generation
                    and self._state == AppState.TRANSCRIBING
                    and self._active_capture_source == "phone"
                    and not self._phone_audio_active
                ):
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._phone_finish_timer = None
                    self._idle_event.set()
                    timed_out = True
            if timed_out:
                self._release_phone_audio_duck()
                if self.is_phone_connected():
                    self._phone_session.update_status("idle")
                self._emit(AppState.IDLE, message="")

        timer = threading.Timer(self._phone_finish_timeout_s, _on_timeout)
        timer.daemon = True
        with self._lock:
            if self._phone_finish_generation == generation:
                self._phone_finish_timer = timer
                timer.start()

    def _consume_phone_recording_duration(self) -> float:
        with self._lock:
            started = self._phone_recording_started_at
            self._phone_recording_started_at = None
        if started is None:
            return 0.0
        return max(0.0, self._clock() - started)

    def _maybe_apply_tiny_ai(
        self,
        text: str,
        language: str,
        *,
        window_title: str = "",
    ) -> tuple[str, bool]:
        with self._lock:
            mode = self.config.tiny_ai_mode
            append_space = self.config.append_trailing_space
            domain_enabled = self.config.domain_context_enabled
            keywords = list(self.config.user_keywords)
        if mode == "off" or not text.strip():
            if hasattr(self.tiny_ai_editor, "last_reject_reason"):
                self.tiny_ai_editor.last_reject_reason = ""
            if hasattr(self.tiny_ai_editor, "last_edit_changed"):
                self.tiny_ai_editor.last_edit_changed = False
            return text, False

        context_hint = ""
        if domain_enabled:
            context_hint = self.context_window.build_prompt_hint(
                window_title=window_title,
                keywords=keywords,
            )

        had_trailing_nl = text.endswith("\n")
        try:
            edited = self.tiny_ai_editor.edit(
                text.strip(),
                mode=mode,
                language=language,
                context_hint=context_hint,
            )
        except TypeError:
            edited = self.tiny_ai_editor.edit(
                text.strip(),
                mode=mode,
                language=language,
            )
        ai_changed = bool(self.tiny_ai_editor.last_edit_changed)
        if had_trailing_nl and not edited.endswith("\n"):
            edited += "\n"
        elif append_space and edited and not edited.endswith((" ", "\n", "\t")):
            edited += " "
        return edited, ai_changed

    # ------------------------------------------------------------------
    # Lock-Screen Tier-2 Phone Raw Audio Stream (IMA-ADPCM -> PC STT)
    # ------------------------------------------------------------------

    def begin_phone_audio_stream(
        self,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        mode: str | None = None,
        session_id: str = "",
    ) -> dict[str, Any]:
        """Begin buffering raw IMA-ADPCM voice frames streamed from locked Android."""
        sr = int(sample_rate) if 8000 <= int(sample_rate) <= 48000 else 16000
        resolved_mode = (
            mode.strip().lower()
            if isinstance(mode, str) and mode.strip().lower() in VALID_CAPTURE_MODES
            else self._capture_mode
        )
        sid = str(session_id or "").strip()
        adopted_awaiting = False
        with self._lock:
            if sid and (
                sid in self._canceled_session_ids
                or sid in self._completed_session_ids
                or (
                    not self._awaiting_phone_session
                    and self._active_capture_source == "phone"
                    and self._active_session_id
                    and sid != self._active_session_id
                )
            ):
                return {"ok": False, "stale_session": True, "error": "stale_session"}
            if self._awaiting_phone_session and self._active_capture_source == "phone":
                adopted_awaiting = self._adopt_awaiting_phone_session_locked(sid)
                opened_sid = self._active_session_id
            self._cancel_phone_finish_timer_locked()
            lang = (
                language.strip().lower()
                if isinstance(language, str) and language.strip().lower() in VALID_LANGUAGES
                else self.config.language
            )
            self._phone_audio_active = True
            self._phone_audio_chunks = []
            self._phone_audio_samples = 0
            self._phone_audio_sample_rate = sr
            self._phone_audio_language = lang
            self._phone_audio_mode = resolved_mode
            self._phone_audio_started_at = self._clock()
            self._phone_recording_started_at = self._phone_audio_started_at
            self._last_phone_abort_at = None
            self._last_phone_abort_session_id = ""
            self._last_phone_abort_is_tagged = False
            self._state = AppState.RECORDING
            self._active_capture_source = "phone"
            self._capture_mode = resolved_mode
            self._last_error = ""
            self._idle_event.clear()
            self._reset_stream_preview_locked()
            self._partial_stabilizer.reset()
        if not adopted_awaiting:
            opened_sid = self._begin_capture_target_binding(source="phone", session_id=sid)
        self.audio_duck.acquire(
            "phone_audio",
            mode=self.config.audio_duck_mode,
            exclude_headphones=self.config.audio_duck_exclude_headphones,
        )

        logger.info(
            "Started lock-screen phone audio stream: sr=%dHz lang=%s mode=%s sid=%s",
            sr,
            lang,
            resolved_mode,
            opened_sid,
        )
        msg = "⏹ ⚡ Lệnh ĐT (khóa)..." if resolved_mode == "agent" else "⏹ ĐT đang nghe (khóa)..."
        self._emit(AppState.RECORDING, message=msg)
        return {
            "ok": True,
            "sample_rate": sr,
            "language": lang,
            "mode": resolved_mode,
            "session_id": opened_sid,
        }

    def append_phone_audio_chunk(
        self,
        *,
        seq: int,
        data_b64: str,
        predictor: int,
        step_index: int,
        samples: int,
    ) -> bool:
        """Decode and buffer a single IMA-ADPCM audio block from Android."""
        _ = seq
        if not isinstance(data_b64, str):
            return False
        try:
            raw_bytes = base64.b64decode(data_b64, validate=False)
            pcm = decode_ima_adpcm_block(
                raw_bytes,
                predictor=int(predictor),
                step_index=int(step_index),
                num_samples=int(samples),
                as_float32=True,
            )
        except Exception:
            logger.debug("Ignoring malformed phone audio_chunk", exc_info=True)
            return False

        with self._lock:
            if not self._phone_audio_active:
                return False
            max_samples = self._phone_audio_sample_rate * MAX_PHONE_AUDIO_STREAM_SECONDS
            if self._phone_audio_samples >= max_samples:
                return False
            self._phone_audio_chunks.append(pcm)
            self._phone_audio_samples += int(pcm.size)
            sr = self._phone_audio_sample_rate
            sid = self._active_session_id
            preview_gen = self._stream_preview_gen
            can_preview = (
                self._should_stream_preview()
                and self._phone_audio_samples >= int(sr * 0.4)
            )
            snapshot_chunks = list(self._phone_audio_chunks) if can_preview else None
        if can_preview and snapshot_chunks:
            self._maybe_trigger_stream_preview(
                snapshot_chunks,
                sample_rate=sr,
                source="phone",
                session_id=sid,
                gen=preview_gen,
            )
        return True

    def handle_pc_audio_chunk(self, chunk: Any, sample_rate: int) -> None:
        """Accept a live float32 PCM chunk from ``SoundDeviceRecorder`` for Live Caption."""
        try:
            sr = int(sample_rate) if 8000 <= int(sample_rate) <= 96000 else self.config.sample_rate
            with self._lock:
                if self._state != AppState.RECORDING or self._active_capture_source != "pc":
                    return
                if not self._should_stream_preview():
                    return
                self._pc_stream_sr = sr
                self._pc_stream_chunks.append(chunk)
                self._pc_stream_samples += int(getattr(chunk, "size", 0))
                max_buf = sr * 16
                while self._pc_stream_samples > max_buf and len(self._pc_stream_chunks) > 1:
                    dropped = self._pc_stream_chunks.pop(0)
                    self._pc_stream_samples -= int(getattr(dropped, "size", 0))
                can_preview = self._pc_stream_samples >= int(sr * 0.4)
                snapshot_chunks = list(self._pc_stream_chunks) if can_preview else None
                sid = self._active_session_id
                preview_gen = self._stream_preview_gen
            if can_preview and snapshot_chunks:
                self._maybe_trigger_stream_preview(
                    snapshot_chunks,
                    sample_rate=sr,
                    source="pc",
                    session_id=sid,
                    gen=preview_gen,
                )
        except Exception:
            logger.debug("Ignoring PC live preview chunk error", exc_info=True)

    def _should_stream_preview(self) -> bool:
        return bool(
            self.config.streaming_vad_enabled
            and callable(getattr(self.stt_engine, "transcribe_pcm_float32", None))
        )

    def _reset_stream_preview_locked(self) -> None:
        self._stream_preview_gen += 1
        self._stream_preview_last_at = 0.0
        self._pc_stream_chunks = []
        self._pc_stream_samples = 0

    def _maybe_trigger_stream_preview(
        self,
        chunks: list[Any],
        *,
        sample_rate: int,
        source: str,
        session_id: str,
        gen: int,
    ) -> None:
        interval_s = max(0.4, min(5.0, float(self.config.streaming_preview_interval_ms) / 1000.0))
        now = self._clock()
        with self._stream_preview_lock:
            if self._stream_preview_busy:
                return
            if self._stream_preview_last_at > 0.0 and (now - self._stream_preview_last_at) < interval_s:
                return
            self._stream_preview_busy = True
            self._stream_preview_last_at = now

        worker = threading.Thread(
            target=self._run_stream_preview,
            args=(chunks, sample_rate, source, session_id, gen),
            name="pockethid-live-preview",
            daemon=True,
        )
        worker.start()

    def _run_stream_preview(
        self,
        chunks: list[Any],
        sample_rate: int,
        source: str,
        session_id: str,
        gen: int,
    ) -> None:
        try:
            import numpy as np

            combined = np.concatenate([np.asarray(c, dtype=np.float32) for c in chunks])
            if combined.size == 0:
                return
            max_samples = int(sample_rate) * 15
            if combined.size > max_samples:
                combined = combined[-max_samples:]
            rms = float(np.sqrt(np.mean(np.square(combined))))
            if rms < 0.006:
                return
            if sample_rate != 16000:
                combined = resample_audio_to_16k(combined, src_rate=sample_rate, dst_rate=16000)

            stt_fn = getattr(self.stt_engine, "transcribe_pcm_float32", None)
            if not callable(stt_fn):
                return
            res = stt_fn(combined, sample_rate=16000, language=self.config.language)
            raw_text = str(res.text if hasattr(res, "text") else (res or "")).strip()
            if not raw_text or is_status_placeholder(raw_text):
                return

            with self._lock:
                if gen != self._stream_preview_gen:
                    return
                if self._state != AppState.RECORDING:
                    return
                if self._active_capture_source != source:
                    return
                if session_id and self._active_session_id and session_id != self._active_session_id:
                    return
                capture_mode = self._capture_mode
                session_live = (
                    self._session_live_type_enabled
                    if self._session_live_type_enabled is not None
                    else bool(self.config.live_type_enabled)
                )
                session_allow_unverified = (
                    self._session_live_type_allow_unverified
                    if self._session_live_type_allow_unverified is not None
                    else bool(self.config.live_type_allow_unverified_apps)
                )
                pill_detached = self._pill_detached

            glossed = self._apply_personal_glossary(raw_text)
            committed, stabilized = self._partial_stabilizer.update(glossed)
            display_text = (stabilized or glossed).strip()
            if not display_text:
                return

            # Optional Live-Type during streaming preview (strictly gated by target safety).
            if (
                session_live
                and not pill_detached
                and capture_mode == "dictation"
                and not self._capture_target_blocked_reason
            ):
                if not self.live_typer.has_active_text and self._capture_region_token is not None:
                    drift = self._region_target_drift_reason(
                        self._capture_region_token,
                        self._current_input_region_token(),
                    )
                elif self._capture_target_token is not None:
                    drift = self._target_drift_reason(
                        self._capture_target_token,
                        self._current_input_focus_token(),
                    )
                else:
                    drift = ""
                if drift:
                    self._capture_target_blocked_reason = drift
                else:
                    if self.live_typer._get_region_token is self._read_default_region_token:
                        self.live_typer.set_require_region_proof(not session_allow_unverified)
                    if committed:
                        self.live_typer.lock_committed_prefix(committed)
                    backspaces, insert_text = self.live_typer.plan_partial(display_text)
                    if self.live_typer.session_blocked_reason:
                        self._capture_target_blocked_reason = self.live_typer.session_blocked_reason
                    elif backspaces > 0 or insert_text:
                        try:
                            with self._inject_lock:
                                self._apply_live_replace_locked(backspaces, insert_text)
                                self.live_typer.record_post_inject()
                        except Exception:
                            logger.debug("Streaming preview Live-Type error", exc_info=True)

            prefix = "ĐT" if source == "phone" else "PC"
            self._emit(
                AppState.RECORDING,
                message=f"{prefix}: {display_text}",
                live_caption=display_text,
            )
        except Exception:
            logger.debug("Streaming preview decode failed", exc_info=True)
        finally:
            with self._stream_preview_lock:
                self._stream_preview_busy = False

    def _release_phone_audio_duck(self) -> bool:
        """Shared phone session cleanup: release all phone-side Audio Duck leases."""
        r1 = self.audio_duck.release("phone_audio")
        r2 = self.audio_duck.release("phone_stt")
        r3 = self.audio_duck.release_handoff()
        return r1 or r2 or r3

    def _on_audio_duck_handoff_expired(self) -> None:
        with self._lock:
            current_state = self._state
        self._emit(current_state, message="")

    def _is_verified_phone_stt_source(self, source: str) -> bool:
        norm = (source or "").strip().lower()
        if norm.startswith("pwa"):
            return False
        if norm == "android":
            return True
        # Legacy clients without explicit source: require a registered non-PWA/non-iOS device.
        if not self.is_phone_connected():
            return False
        dev = (self.phone_device_name or "").strip().lower()
        if any(token in dev for token in ("iphone", "ipad", "safari", "pwa", "ios")):
            return False
        return True

    def _finish_phone_voice(self, *, language: str, gen: int) -> str:
        """Shared helper to finish an active phone voice session across all entrypoints."""
        delivered = self._phone_session.send_command("finish_voice", language=language)
        if delivered:
            self._emit(AppState.TRANSCRIBING, message="⏳ Đang chốt câu ĐT...")
            self._schedule_phone_finish_watchdog(gen)
            return AppState.TRANSCRIBING.value
        with self._lock:
            self._cancel_phone_finish_timer_locked()
            self._state = AppState.IDLE
            self._active_capture_source = None
            self._capture_mode = "dictation"
            self._phone_recording_started_at = None
            self._idle_event.set()
        self._release_phone_audio_duck()
        self._emit(AppState.IDLE, message="")
        return AppState.IDLE.value

    def finish_phone_audio_stream(
        self, *, commit: bool = True, session_id: str = ""
    ) -> str:
        """Complete an active phone raw audio stream (commit -> STT, else discard)."""
        sid = str(session_id or "").strip()
        with self._lock:
            if sid and (
                sid in self._canceled_session_ids
                or sid in self._completed_session_ids
                or (
                    self._active_capture_source == "phone"
                    and self._active_session_id
                    and sid != self._active_session_id
                )
            ):
                return self._state.value
            self._cancel_phone_finish_timer_locked()
            was_active = self._phone_audio_active
            stream_session_id = self._active_session_id if was_active else ""
            chunks = list(self._phone_audio_chunks)
            capture_sr = self._phone_audio_sample_rate
            language = self._phone_audio_language
            capture_mode = self._phone_audio_mode
            started_at = self._phone_audio_started_at
            self._phone_audio_active = False
            self._phone_audio_chunks = []
            self._phone_audio_samples = 0
            self._reset_stream_preview_locked()

            if not commit or not was_active or not chunks:
                if not commit and was_active:
                    aborted_is_tagged = bool(sid) or self._active_session_is_tagged
                    self._invalidate_session_locked(source="phone")
                    self._last_phone_abort_at = self._clock()
                    self._last_phone_abort_mode = capture_mode
                    self._last_phone_abort_session_id = sid or stream_session_id
                    self._last_phone_abort_is_tagged = aborted_is_tagged
                if self._active_capture_source == "phone":
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._idle_event.set()
                current_state = self._state
                active_source_after = self._active_capture_source
                should_transcribe = False
            else:
                self._last_phone_abort_at = None
                self._last_phone_abort_session_id = ""
                self._last_phone_abort_is_tagged = False
                self._state = AppState.TRANSCRIBING
                self._active_capture_source = "phone"
                self._capture_mode = capture_mode
                self._idle_event.clear()
                current_state = self._state
                active_source_after = self._active_capture_source
                should_transcribe = True

        if not commit and was_active:
            # Keep mute/duck briefly in case Android follows audio_end(commit=False) with mic_busy.
            self.audio_duck.hold_handoff(
                timeout_s=PHONE_MIC_BUSY_FALLBACK_WINDOW_SECONDS,
                on_expire=self._on_audio_duck_handoff_expired,
            )
            self.audio_duck.release("phone_audio")
        else:
            self._release_phone_audio_duck()

        if not should_transcribe:
            if not was_active and active_source_after == "pc":
                return current_state.value
            if not commit:
                self._emit(AppState.IDLE, message="Đã hủy ghi âm")
            else:
                self._emit(current_state, message="Không có âm thanh từ ĐT")
            return current_state.value

        import numpy as np

        combined = np.concatenate(chunks)
        if combined.size == 0:
            is_digital_silence = True
        elif np.issubdtype(combined.dtype, np.integer):
            peak_abs = float(np.max(np.abs(combined.astype(np.int32))))
            is_digital_silence = peak_abs <= 2.0
        else:
            peak_abs = float(np.max(np.abs(combined)))
            is_digital_silence = peak_abs <= (2.0 / 32768.0)

        if is_digital_silence:
            logger.info(
                "Skipping STT for digitally silent phone audio stream (%d samples)",
                int(combined.size),
            )
            with self._lock:
                if self._active_capture_source == "phone":
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._idle_event.set()
                current_state = self._state
            self._emit(current_state, message=PHONE_SILENT_AUDIO_TOAST)
            return current_state.value
        resampled = resample_audio_to_16k(
            combined, src_rate=capture_sr, dst_rate=self.config.sample_rate
        )
        enhanced, dsp_stats = enhance_speech_audio(
            resampled,
            sample_rate=self.config.sample_rate,
            capture_rate=capture_sr,
            device_label=f"{self.phone_device_name or 'Phone'} [BT Lock-Screen]",
        )
        wav_bytes = encode_pcm16_wav(enhanced, sample_rate=self.config.sample_rate)
        duration_s = max(dsp_stats.duration_s, max(0.0, self._clock() - started_at))
        logger.info(
            "Phone raw audio stream ready: sr=%d->%dHz dur=%.2fs gain=%.2fx bytes=%d",
            dsp_stats.capture_rate,
            dsp_stats.output_rate,
            dsp_stats.duration_s,
            dsp_stats.gain_applied,
            len(wav_bytes),
        )
        self._emit(AppState.TRANSCRIBING, message="⏳ Đang dịch Mic ĐT...")

        worker = threading.Thread(
            target=self._transcribe_and_inject,
            args=(wav_bytes, language, "phone", duration_s, capture_mode, stream_session_id),
            name="pockethid-phone-stt-worker",
            daemon=True,
        )
        with self._lock:
            self._worker_thread = worker
        worker.start()
        return AppState.TRANSCRIBING.value

    # ------------------------------------------------------------------
    # Bi-directional Android Phone Hands-Free Bridge API
    # ------------------------------------------------------------------

    def register_phone(
        self,
        device_name: str = "Android Phone",
        *,
        transport: str = "lan",
        send_command_fn: PhoneCommandSender | None = None,
    ) -> dict[str, Any]:
        """Register an active Android phone mic over Bluetooth or LAN."""
        info = self._phone_session.register(
            device_name,
            transport=transport,
            send_command_fn=send_command_fn,
        )
        with self._lock:
            current_state = self._state
            language = self.config.language
            mic_source = self.config.mic_source
        tag = "BT" if info["transport"] == "bluetooth" else "LAN"
        self._emit(
            current_state,
            message=f"📱 ĐT sẵn sàng ({tag}): {info['device_name']}",
        )
        return {
            "device_name": info["device_name"],
            "connected": True,
            "transport": info["transport"],
            "language": language,
            "mic_source": mic_source,
        }

    def unregister_phone(self, *, transport: str | None = None) -> bool:
        """Mark the Android phone disconnected and wake any waiting poll immediately."""
        removed = self._phone_session.unregister(transport=transport)
        if not removed:
            return False
        with self._lock:
            self._invalidate_session_locked(source="phone", only_if_active=True)
            self._cancel_phone_finish_timer_locked()
            self._last_phone_abort_at = None
            self._phone_audio_active = False
            self._phone_audio_chunks = []
            self._phone_audio_samples = 0
            self._reset_stream_preview_locked()
            pc_active = self._active_capture_source == "pc"
            if self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._phone_recording_started_at = None
                self._idle_event.set()
            current_state = self._state
        if not pc_active:
            self.live_typer.reset()
        self._release_phone_audio_duck()
        self._emit(current_state, message="📱 Đã ngắt kết nối Mic ĐT")
        return True

    def refresh_phone_heartbeat(self, *, transport: str | None = None) -> bool:
        """Refresh the active phone session heartbeat timestamp (e.g. Bluetooth ping)."""
        return self._phone_session.touch(transport=transport)

    def wake_phone_pollers(self) -> None:
        """Wake any blocked ``/phone/poll`` threads (used during graceful shutdown)."""
        self._phone_session.wake_all()

    def poll_phone_command(self, timeout_s: float = 20.0) -> dict[str, Any]:
        """Long-poll for the next PC->Phone voice command (clamped to 1..25s)."""
        cmd = self._phone_session.poll(timeout_s=timeout_s, clamp=True)
        with self._lock:
            language = self.config.language
        if cmd == "start_agent":
            return {"command": "start_voice", "language": language, "mode": "agent"}
        return {"command": cmd, "language": language}

    def update_phone_status(
        self,
        state: str,
        partial_text: str = "",
        error: str = "",
        source: str = "",
        session_id: str = "",
    ) -> dict[str, Any]:
        """Sync live phone voice recognition status onto the PC floating pill.

        P0-05: ``source="pwa_typing"`` draft/clear events are completely isolated
        from recording sessions — they never change ``AppState``, never touch
        ``_phone_session``, never mutate ``live_typer``, never emit keystrokes or
        erase text, and never acquire/release Audio Duck.
        """
        if str(source or "").strip().lower() == "pwa_typing":
            return {
                "state": "pwa_draft_ignored",
                "isolated_pwa_typing": True,
                "phone_connected": self.is_phone_connected(),
            }

        sid_early = str(session_id or "").strip()
        normalized_state = str(state or "").strip().lower()
        if normalized_state not in ("listening", "processing", "idle", "error", "mic_busy", "canceled"):
            # Let PhoneBridgeSession validate/raise for invalid state strings.
            self._phone_session.update_status(state, partial_text=partial_text, error=error)

        # P0-04: validate session isolation BEFORE mutating _phone_session or any state.
        if normalized_state == "mic_busy":
            with self._lock:
                now_mono = self._clock()
                recent_abort = (
                    self._last_phone_abort_at is not None
                    and (now_mono - self._last_phone_abort_at)
                    <= PHONE_MIC_BUSY_FALLBACK_WINDOW_SECONDS
                    and self._active_capture_source != "pc"
                    and self._state == AppState.IDLE
                )
                if sid_early:
                    matches_active = (
                        sid_early not in self._canceled_session_ids
                        and sid_early not in self._completed_session_ids
                        and bool(self._active_session_id)
                        and sid_early == self._active_session_id
                    )
                    matches_awaiting = (
                        self._awaiting_phone_session
                        and self._active_capture_source == "phone"
                        and sid_early not in self._canceled_session_ids
                        and sid_early not in self._completed_session_ids
                    )
                    matches_abort = (
                        recent_abort
                        and not self._active_session_id
                        and bool(self._last_phone_abort_session_id)
                        and sid_early == self._last_phone_abort_session_id
                    )
                    if not (matches_active or matches_awaiting or matches_abort):
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "stale_session",
                            "fallback_to_pc": False,
                            "phone_connected": self.is_phone_connected(),
                        }
                else:
                    if self._active_session_id and self._active_session_is_tagged:
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "missing_session_id",
                            "fallback_to_pc": False,
                            "phone_connected": self.is_phone_connected(),
                        }
                    if (
                        recent_abort
                        and not self._active_session_id
                        and self._last_phone_abort_is_tagged
                    ):
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "missing_session_id",
                            "fallback_to_pc": False,
                            "phone_connected": self.is_phone_connected(),
                        }
        else:
            with self._lock:
                # Never allow phone events to hijack an active PC session.
                if self._active_capture_source == "pc":
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "reason": "pc_session_active",
                        "phone_connected": self.is_phone_connected(),
                    }
                # P0-04: untagged events must never alter an active/pending tagged session.
                if not sid_early:
                    if self._active_session_id and self._active_session_is_tagged:
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "missing_session_id",
                            "phone_connected": self.is_phone_connected(),
                        }
                    if (
                        normalized_state in ("processing", "error", "idle", "canceled")
                        and not self._active_session_id
                        and self._pending_phone_session_id
                        and self._pending_phone_session_is_tagged
                    ):
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "missing_session_id",
                            "phone_connected": self.is_phone_connected(),
                        }
                elif self._awaiting_phone_session and self._active_capture_source == "phone":
                    if (
                        sid_early in self._canceled_session_ids
                        or sid_early in self._completed_session_ids
                    ):
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "session_canceled"
                            if sid_early in self._canceled_session_ids
                            else "duplicate_session",
                            "phone_connected": self.is_phone_connected(),
                        }
                    # P0-07: adopt Android's session_id while keeping Desktop-latched target token.
                    self._adopt_awaiting_phone_session_locked(sid_early)
                elif normalized_state == "listening":
                    if (
                        sid_early in self._canceled_session_ids
                        or sid_early in self._completed_session_ids
                        or (
                            self._active_capture_source == "phone"
                            and self._active_session_id
                            and sid_early != self._active_session_id
                        )
                    ):
                        return {
                            "state": "ignored_stale",
                            "stale_session": True,
                            "reason": "stale_session",
                            "phone_connected": self.is_phone_connected(),
                        }
            if sid_early and normalized_state in ("processing", "error", "idle", "canceled"):
                stale_reason = self._validate_incoming_session(sid_early, source="phone")
                if stale_reason:
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "reason": stale_reason,
                        "phone_connected": self.is_phone_connected(),
                    }

        snapshot = self._phone_session.update_status(
            state, partial_text=partial_text, error=error
        )
        phone_state = snapshot["state"]

        if phone_state == "mic_busy":
            self.live_typer.reset()
            now_mono = self._clock()
            with self._lock:
                recent_abort = (
                    self._last_phone_abort_at is not None
                    and (now_mono - self._last_phone_abort_at)
                    <= PHONE_MIC_BUSY_FALLBACK_WINDOW_SECONDS
                    and self._active_capture_source != "pc"
                    and self._state == AppState.IDLE
                )
                phone_capture_active = (
                    self._active_capture_source == "phone"
                    or self._phone_audio_active
                    or (
                        self._state == AppState.RECORDING
                        and self._active_capture_source != "pc"
                    )
                    or recent_abort
                )
                if not phone_capture_active or self._mic_busy_fallback_in_progress:
                    should_fallback = False
                    capture_mode = self._capture_mode
                else:
                    if self._phone_audio_active:
                        capture_mode = self._phone_audio_mode
                    elif recent_abort:
                        capture_mode = self._last_phone_abort_mode
                    else:
                        capture_mode = self._capture_mode
                    self._mic_busy_fallback_in_progress = True
                    self._last_phone_abort_at = None
                    self._cancel_phone_finish_timer_locked()
                    self._phone_audio_active = False
                    self._phone_audio_chunks = []
                    self._phone_audio_samples = 0
                    self._phone_recording_started_at = None
                    self._state = AppState.RECORDING
                    self._active_capture_source = "pc"
                    self._capture_mode = capture_mode
                    self._last_error = ""
                    self._idle_event.clear()
                    should_fallback = True

            if not should_fallback:
                return {
                    "state": phone_state,
                    "phone_connected": self.is_phone_connected(),
                    "fallback_to_pc": False,
                }

            logger.info(
                "Phone mic busy (reason=%r); falling back to PC mic in mode=%s (persisted mic_source=%s unchanged)",
                error,
                capture_mode,
                self.config.mic_source,
            )
            try:
                # Acquire "pc" lease inside _begin_recorder_capture before releasing phone leases
                # so PC audio remains smoothly muted/ducked during Mic-busy fallback.
                self._begin_recorder_capture(start_message=PHONE_MIC_BUSY_TOAST)
            finally:
                self._release_phone_audio_duck()
                with self._lock:
                    self._mic_busy_fallback_in_progress = False

            return {
                "state": phone_state,
                "phone_connected": self.is_phone_connected(),
                "fallback_to_pc": True,
            }

        if phone_state == "listening":
            sid = str(session_id or "").strip()
            is_fresh_session = False
            with self._lock:
                if sid and (
                    sid in self._canceled_session_ids
                    or sid in self._completed_session_ids
                    or (
                        self._active_capture_source == "phone"
                        and self._active_session_id
                        and sid != self._active_session_id
                    )
                ):
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "phone_connected": self.is_phone_connected(),
                    }
                self._cancel_phone_finish_timer_locked()
                if self._active_capture_source != "pc":
                    if self._state != AppState.RECORDING or self._active_capture_source != "phone":
                        is_fresh_session = True
                    self._state = AppState.RECORDING
                    self._active_capture_source = "phone"
                    if self._phone_recording_started_at is None:
                        self._phone_recording_started_at = self._clock()
                    self._last_error = ""
                    self._idle_event.clear()
            if is_fresh_session:
                self._partial_stabilizer.reset()
                self._begin_capture_target_binding(source="phone", session_id=sid)
            with self._lock:
                session_live = (
                    self._session_live_type_enabled
                    if self._session_live_type_enabled is not None
                    else bool(self.config.live_type_enabled)
                )
                session_allow_unverified = (
                    self._session_live_type_allow_unverified
                    if self._session_live_type_allow_unverified is not None
                    else bool(self.config.live_type_allow_unverified_apps)
                )
                pill_detached = self._pill_detached
                live_allowed = (
                    session_live
                    and not pill_detached
                    and self._capture_mode == "dictation"
                    and self._active_capture_source != "pc"
                    and not self._phone_audio_active
                )
            clean_partial = partial_text.strip()
            if (
                clean_partial
                and live_allowed
                and not is_status_placeholder(clean_partial)
            ):
                if not self._capture_target_blocked_reason:
                    if not self.live_typer.has_active_text and self._capture_region_token is not None:
                        drift = self._region_target_drift_reason(
                            self._capture_region_token,
                            self._current_input_region_token(),
                        )
                    elif self._capture_target_token is not None:
                        drift = self._target_drift_reason(
                            self._capture_target_token,
                            self._current_input_focus_token(),
                        )
                    else:
                        drift = ""
                    if drift:
                        self._capture_target_blocked_reason = drift
                if not self._capture_target_blocked_reason:
                    if self.live_typer._get_region_token is self._read_default_region_token:
                        self.live_typer.set_require_region_proof(not session_allow_unverified)
                    glossed_partial = self._apply_personal_glossary(clean_partial)
                    committed, stabilized = self._partial_stabilizer.update(glossed_partial)
                    if committed:
                        self.live_typer.lock_committed_prefix(committed)
                    backspaces, insert_text = self.live_typer.plan_partial(stabilized or glossed_partial)
                    if self.live_typer.session_blocked_reason:
                        self._capture_target_blocked_reason = self.live_typer.session_blocked_reason
                    elif backspaces > 0 or insert_text:
                        try:
                            with self._inject_lock:
                                self._apply_live_replace_locked(backspaces, insert_text)
                                self.live_typer.record_post_inject()
                        except Exception:
                            logger.debug("Live-type partial injection ignored error", exc_info=True)
            msg = f"ĐT: {clean_partial}" if clean_partial else "⏹ ĐT đang nghe..."
            if self._is_verified_phone_stt_source(source):
                self.audio_duck.acquire(
                    "phone_stt",
                    mode=self.config.audio_duck_mode,
                    exclude_headphones=self.config.audio_duck_exclude_headphones,
                )
            self._emit(
                AppState.RECORDING,
                message=msg,
                live_caption=clean_partial,
            )
        elif phone_state == "processing":
            sid = str(session_id or "").strip()
            with self._lock:
                if sid and (
                    sid in self._canceled_session_ids
                    or sid in self._completed_session_ids
                    or (
                        self._active_capture_source == "phone"
                        and self._active_session_id
                        and sid != self._active_session_id
                    )
                ):
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "phone_connected": self.is_phone_connected(),
                    }
                if self._active_capture_source != "pc":
                    self._state = AppState.TRANSCRIBING
                    self._active_capture_source = "phone"
            self.audio_duck.release("phone_stt")
            self._emit(AppState.TRANSCRIBING, message="⏳ ĐT đang xử lý...")
        elif phone_state == "error":
            sid = str(session_id or "").strip()
            err_msg = error.strip() or "Lỗi Mic ĐT"
            with self._lock:
                if sid and (
                    sid in self._canceled_session_ids
                    or sid in self._completed_session_ids
                    or (
                        self._active_capture_source == "phone"
                        and self._active_session_id
                        and sid != self._active_session_id
                    )
                ):
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "phone_connected": self.is_phone_connected(),
                    }
                self._invalidate_session_locked(source="phone")
                self._cancel_phone_finish_timer_locked()
                pc_active = self._active_capture_source == "pc"
                if not pc_active:
                    self._capture_target_token = None
                    self._capture_region_token = None
                    self._capture_target_blocked_reason = ""
                    self._stale_partial_guard = None
                    self._stale_region_snapshot = None
                    self._session_live_type_enabled = None
                    self._session_live_type_allow_unverified = None
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._last_error = err_msg
                    self._idle_event.set()
            if not pc_active:
                self.live_typer.reset()
            self._release_phone_audio_duck()
            self._emit(AppState.ERROR, message="Lỗi Mic ĐT", error=err_msg)
        elif phone_state == "canceled":
            sid = str(session_id or "").strip()
            with self._lock:
                if sid and (
                    sid in self._canceled_session_ids
                    or sid in self._completed_session_ids
                ):
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "reason": "session_canceled"
                        if sid in self._canceled_session_ids
                        else "duplicate_session",
                        "phone_connected": self.is_phone_connected(),
                    }
                pc_active = self._active_capture_source == "pc"
                if not pc_active:
                    if sid:
                        if sid not in self._canceled_session_ids:
                            self._canceled_session_ids.append(sid)
                        if sid == self._pending_phone_session_id:
                            self._clear_pending_phone_locked()
                        if sid == self._active_session_id:
                            self._active_session_id = ""
                            self._active_session_is_tagged = False
                            self._active_session_ambiguous = False
                            self._awaiting_phone_session = False
                    else:
                        self._invalidate_session_locked(source="phone")
                    self._capture_target_token = None
                    self._capture_region_token = None
                    self._capture_target_blocked_reason = ""
                    self._stale_partial_guard = None
                    self._stale_region_snapshot = None
                    self._session_live_type_enabled = None
                    self._session_live_type_allow_unverified = None
                    self._cancel_phone_finish_timer_locked()
                    self._phone_audio_active = False
                    self._phone_audio_chunks = []
                    self._phone_audio_samples = 0
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._idle_event.set()
            if not pc_active:
                # Never emit Backspace on remote cancel — editor text ownership may have drifted.
                self.live_typer.reset()
            self._release_phone_audio_duck()
            self._emit(AppState.IDLE, message="Đã hủy ghi âm")
        else:
            sid = str(session_id or "").strip()
            with self._lock:
                if sid and (
                    sid in self._canceled_session_ids
                    or sid in self._completed_session_ids
                    or (
                        self._active_capture_source == "phone"
                        and self._active_session_id
                        and sid != self._active_session_id
                    )
                ):
                    return {
                        "state": "ignored_stale",
                        "stale_session": True,
                        "phone_connected": self.is_phone_connected(),
                    }
                pc_active = self._active_capture_source == "pc"
                if not pc_active:
                    # "idle": promote current phone session to pending phone session until
                    # its late final arrives, is canceled, or is superseded by session B.
                    blocked = self.live_typer.session_blocked_reason or self._capture_target_blocked_reason
                    stale_partial = (
                        (
                            self.live_typer.active_text,
                            self.live_typer.active_focus_token,
                            self._clock(),
                        )
                        if self.live_typer.has_active_text
                        else self._stale_partial_guard
                    )
                    stale_region = (
                        self.live_typer.active_region_snapshot
                        if self.live_typer.has_active_text
                        else self._stale_region_snapshot
                    )
                    if self._active_capture_source == "phone" or self._active_session_id:
                        self._pending_phone_session_id = self._active_session_id or sid
                        self._pending_phone_session_is_tagged = self._active_session_is_tagged
                        self._pending_phone_ambiguous = self._active_session_ambiguous
                        self._pending_phone_target_token = self._capture_target_token
                        self._pending_phone_capture_region_token = self._capture_region_token
                        self._pending_phone_blocked_reason = blocked
                        self._pending_phone_stale_partial = stale_partial
                        self._pending_phone_region_snapshot = stale_region
                        self._pending_phone_live_type_enabled = self._session_live_type_enabled
                        self._pending_phone_live_type_allow_unverified = (
                            self._session_live_type_allow_unverified
                        )
                        self._active_session_id = ""
                        self._active_session_is_tagged = False
                        self._active_session_ambiguous = False
                    elif blocked or stale_partial:
                        self._pending_phone_blocked_reason = blocked
                        self._pending_phone_stale_partial = stale_partial
                        self._pending_phone_region_snapshot = stale_region
                        self._pending_phone_live_type_enabled = self._session_live_type_enabled
                        self._pending_phone_live_type_allow_unverified = (
                            self._session_live_type_allow_unverified
                        )
                    self._capture_target_token = None
                    self._capture_region_token = None
                    self._capture_target_blocked_reason = ""
                    self._stale_partial_guard = None
                    self._stale_region_snapshot = None
                    self._session_live_type_enabled = None
                    self._session_live_type_allow_unverified = None
                    self._cancel_phone_finish_timer_locked()
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._phone_recording_started_at = None
                    self._idle_event.set()
            if not pc_active:
                self.live_typer.reset()
            self._release_phone_audio_duck()
            self._emit(AppState.IDLE, message="")

        return {
            "state": phone_state,
            "phone_connected": self.is_phone_connected(),
        }

    # ------------------------------------------------------------------
    # Recording & Dictation Lifecycle (Phone Mic or PC Mic)
    # ------------------------------------------------------------------

    def start_recording(self) -> str:
        """Start PC microphone capture if currently idle or recovering from error.

        Returns:
            Resulting state string (``"recording"``, ``"transcribing"``, or ``"error"``).
        """
        with self._lock:
            if self._state in (AppState.RECORDING, AppState.TRANSCRIBING):
                return self._state.value
            self._last_phone_abort_at = None
            self._state = AppState.RECORDING
            self._active_capture_source = "pc"
            self._capture_mode = "dictation"
            self._last_error = ""
            self._idle_event.clear()

        return self._begin_recorder_capture()

    def _begin_recorder_capture(self, *, start_message: str | None = None) -> str:
        with self._lock:
            self._pc_recording_started_at = self._clock()
            capture_mode = self._capture_mode
            duck_mode = self.config.audio_duck_mode
            exclude_hp = self.config.audio_duck_exclude_headphones
            self._reset_stream_preview_locked()
            self._partial_stabilizer.reset()
        # Mute/duck BEFORE opening hardware mic so playback never leaks into the start of recording.
        self._begin_capture_target_binding(source="pc")
        self.audio_duck.acquire("pc", mode=duck_mode, exclude_headphones=exclude_hp)
        try:
            self.recorder.start()
        except Exception as exc:
            self.audio_duck.release("pc")
            logger.exception("Failed to start audio recorder")
            with self._lock:
                self._state = AppState.ERROR
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._pc_recording_started_at = None
                self._last_error = str(exc)
                self._idle_event.set()
            self._emit(AppState.ERROR, message="Mic error", error=str(exc))
            return AppState.ERROR.value

        if start_message is not None:
            msg = start_message
        else:
            msg = "⏹ ⚡ Lệnh PC..." if capture_mode == "agent" else "⏹ PC đang nghe..."
        self._emit(AppState.RECORDING, message=msg)
        return AppState.RECORDING.value

    def stop_recording(self) -> str:
        """Finish & commit active capture (PC mic STT or Phone ``finish_voice``).

        Returns:
            Resulting state string (``"transcribing"``, ``"idle"``, or ``"error"``).
        """
        with self._lock:
            if self._state != AppState.RECORDING:
                return self._state.value
            language = self.config.language
            if self._active_capture_source == "pc":
                self._state = AppState.TRANSCRIBING
                finish_phone = False
                gen = 0
            else:
                self._state = AppState.TRANSCRIBING
                self._active_capture_source = "phone"
                self._cancel_phone_finish_timer_locked()
                gen = self._phone_finish_generation
                finish_phone = True

        if finish_phone:
            return self._finish_phone_voice(language=language, gen=gen)

        return self._finish_capture_and_spawn_stt(language)

    def _finish_capture_and_spawn_stt(self, language: str) -> str:
        with self._lock:
            pc_started = self._pc_recording_started_at
            self._pc_recording_started_at = None
            capture_mode = self._capture_mode
            pc_session_id = self._active_session_id
            self._reset_stream_preview_locked()

        model_not_loaded = getattr(self.stt_engine, "is_loaded", True) is False
        if model_not_loaded:
            status_msg = (
                "⏳ Đang tải PhoWhisper..."
                if is_phowhisper_model(self.config.whisper_model)
                else "⏳ Đang tải model Whisper..."
            )
        elif capture_mode == "agent":
            status_msg = "⚡ Đang xử lý lệnh..."
        else:
            status_msg = "⏳ PC đang dịch..."
        self._emit(AppState.TRANSCRIBING, message=status_msg)

        try:
            wav_bytes = self.recorder.stop()
        except Exception as exc:
            # Release BEFORE emitting ERROR so Pill receives audio_ducked=False.
            self.audio_duck.release("pc")
            logger.exception("Failed to stop audio recorder")
            with self._lock:
                self._state = AppState.ERROR
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._last_error = str(exc)
                self._idle_event.set()
            self._emit(AppState.ERROR, message="Stop mic error", error=str(exc))
            return AppState.ERROR.value
        else:
            # Restore PC audio strictly AFTER recorder.stop() finishes capturing.
            self.audio_duck.release("pc")

        dsp_stats = getattr(self.recorder, "last_capture_stats", None)
        duration_s = (
            dsp_stats.duration_s
            if dsp_stats is not None
            else (max(0.0, self._clock() - pc_started) if pc_started is not None else 0.0)
        )
        if dsp_stats is not None:
            logger.info(
                "PC capture ready: device=%r sr=%d->%dHz dur=%.2fs "
                "raw_rms=%.4f(pk=%.3f)->post_rms=%.4f(pk=%.3f) gain=%.2fx bytes=%d",
                dsp_stats.device_label,
                dsp_stats.capture_rate,
                dsp_stats.output_rate,
                dsp_stats.duration_s,
                dsp_stats.raw_rms,
                dsp_stats.raw_peak,
                dsp_stats.post_rms,
                dsp_stats.post_peak,
                dsp_stats.gain_applied,
                len(wav_bytes),
            )

        worker = threading.Thread(
            target=self._transcribe_and_inject,
            args=(wav_bytes, language, "pc", duration_s, capture_mode, pc_session_id),
            name="pockethid-stt-worker",
            daemon=True,
        )
        with self._lock:
            self._worker_thread = worker
        worker.start()
        return AppState.TRANSCRIBING.value

    def toggle_agent_recording(self) -> str:
        """Toggle voice recording in AI Control / Agent mode (``mode="agent"``)."""
        return self.toggle_recording(mode="agent")

    def toggle_recording(self, *, mode: str = "dictation") -> str:
        """Atomically toggle dictation or Agent control using the active mic source.

        - Step 1 checks any in-flight ``RECORDING`` (BOTH ``"pc"`` and ``"phone"``)
          or ``TRANSCRIBING`` state FIRST: stopping an active Phone session sends
          ``"finish_voice"`` (commit & output immediately) and enters
          ``TRANSCRIBING`` with a 3s watchdog!
        - Step 2 dispatches ``start_voice`` / ``start_agent`` to the connected
          Android phone when Phone Mic is active.
        - Step 3 falls back seamlessly to the local PC microphone + ``faster-whisper``.
        """
        target_mode = mode.strip().lower() if isinstance(mode, str) else "dictation"
        if target_mode not in VALID_CAPTURE_MODES:
            target_mode = "dictation"

        # 1. Handle ANY active recording/transcribing state FIRST (both PC and Phone).
        with self._lock:
            if self._state == AppState.RECORDING:
                language = self.config.language
                if self._active_capture_source == "pc":
                    self._state = AppState.TRANSCRIBING
                    active_action = "stop_pc"
                    finish_gen = 0
                else:
                    self._state = AppState.TRANSCRIBING
                    self._active_capture_source = "phone"
                    self._cancel_phone_finish_timer_locked()
                    finish_gen = self._phone_finish_generation
                    active_action = "finish_phone"
            elif self._state == AppState.TRANSCRIBING:
                return self._state.value
            else:
                active_action = ""
                finish_gen = 0
                mic_source = self.config.mic_source

        if active_action == "stop_pc":
            return self._finish_capture_and_spawn_stt(language)
        if active_action == "finish_phone":
            return self._finish_phone_voice(language=language, gen=finish_gen)

        # 2. Resolve target source (Phone vs PC).
        phone_connected = self.is_phone_connected()
        use_phone = mic_source == "phone" or (mic_source == "auto" and phone_connected)

        if use_phone:
            if not phone_connected:
                err_msg = "Chưa kết nối Mic ĐT — mở PocketHID 1-Tay"
                with self._lock:
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._last_error = err_msg
                    self._idle_event.set()
                self._emit(AppState.ERROR, message=err_msg, error=err_msg)
                return AppState.ERROR.value

            with self._lock:
                language = self.config.language

            if self._phone_session.phone_state == "listening":
                with self._lock:
                    self._state = AppState.TRANSCRIBING
                    self._active_capture_source = "phone"
                    self._cancel_phone_finish_timer_locked()
                    gen = self._phone_finish_generation
                return self._finish_phone_voice(language=language, gen=gen)

            # P0-07: Latch target window & mark awaiting BEFORE calling send_command(),
            # so a fast synchronous Android listening(session_id=...) callback adopts
            # its session_id cleanly without being overwritten or tombstoned afterwards.
            with self._lock:
                self._cancel_phone_finish_timer_locked()
                self._state = AppState.RECORDING
                self._active_capture_source = "phone"
                self._capture_mode = target_mode
                self._phone_recording_started_at = self._clock()
                self._last_error = ""
                self._idle_event.clear()
            self._begin_capture_target_binding(source="phone")
            with self._lock:
                self._awaiting_phone_session = True

            start_cmd = "start_agent" if target_mode == "agent" else "start_voice"
            delivered = self._phone_session.send_command(
                start_cmd, language=language
            )
            if delivered:
                with self._lock:
                    cur_state = self._state
                if cur_state == AppState.RECORDING:
                    msg = "⏹ ⚡ Lệnh ĐT..." if target_mode == "agent" else "⏹ ĐT đang nghe..."
                    self._emit(AppState.RECORDING, message=msg)
                return cur_state.value

            # Push failed: roll back the provisional awaiting session cleanly.
            with self._lock:
                self._awaiting_phone_session = False
                self._invalidate_session_locked(source="phone")
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._phone_recording_started_at = None
                self._state = AppState.IDLE
                self._idle_event.set()
            self.live_typer.reset()

            # Push failed (e.g. Bluetooth socket closed remotely): session is already
            # unregistered cleanly. Fall back seamlessly to PC mic in "auto" mode!
            if mic_source == "phone":
                err_msg = "Mất kết nối Mic ĐT — nối lại PocketHID"
                with self._lock:
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._last_error = err_msg
                    self._idle_event.set()
                self._emit(AppState.ERROR, message=err_msg, error=err_msg)
                return AppState.ERROR.value
            logger.warning(
                "Phone push command failed; falling back seamlessly to PC microphone."
            )

        # 3. PC Mic path.
        with self._lock:
            if self._state in (AppState.IDLE, AppState.ERROR):
                self._state = AppState.RECORDING
                self._active_capture_source = "pc"
                self._capture_mode = target_mode
                self._last_error = ""
                self._idle_event.clear()
                action = "start_pc"
                gen = 0
            elif self._state == AppState.RECORDING:
                language = self.config.language
                if self._active_capture_source == "pc":
                    self._state = AppState.TRANSCRIBING
                    action = "stop_pc"
                    gen = 0
                else:
                    self._state = AppState.TRANSCRIBING
                    self._active_capture_source = "phone"
                    self._cancel_phone_finish_timer_locked()
                    gen = self._phone_finish_generation
                    action = "finish_phone"
            else:
                return self._state.value

        if action == "start_pc":
            return self._begin_recorder_capture()
        if action == "finish_phone":
            return self._finish_phone_voice(language=language, gen=gen)
        return self._finish_capture_and_spawn_stt(language)

    def cancel_recording(self) -> str:
        """Abort an active recording, in-flight transcription, or pending phone->PC handoff."""
        with self._lock:
            had_pending_handoff = self._last_phone_abort_at is not None
            was_transcribing = self._state == AppState.TRANSCRIBING
            if self._state not in (AppState.RECORDING, AppState.TRANSCRIBING):
                if had_pending_handoff:
                    self._last_phone_abort_at = None
                    self._last_phone_abort_session_id = ""
                    self._last_phone_abort_is_tagged = False
                    self._cancel_phone_finish_timer_locked()
                    self._invalidate_session_locked(source="phone")
                    self._phone_audio_active = False
                    self._phone_audio_chunks = []
                    self._phone_audio_samples = 0
                    self._phone_recording_started_at = None
                else:
                    return self._state.value
                was_pending_only = True
                was_phone = True
                language = self.config.language
            else:
                was_pending_only = False
                was_phone = self._active_capture_source == "phone"
                language = self.config.language
                self._cancel_phone_finish_timer_locked()
                self._last_phone_abort_at = None
                self._last_phone_abort_session_id = ""
                self._last_phone_abort_is_tagged = False
                self._invalidate_session_locked(source="phone" if was_phone else "pc")
                self._phone_audio_active = False
                self._phone_audio_chunks = []
                self._phone_audio_samples = 0
                self._phone_recording_started_at = None
                self._pc_recording_started_at = None
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._capture_mode = "dictation"
                self._idle_event.set()

        if was_pending_only:
            self._release_phone_audio_duck()
            self._emit(AppState.IDLE, message="Đã hủy chuyển mic")
            return AppState.IDLE.value

        if was_phone:
            self._phone_session.send_command("cancel_voice", language=language)
            self._release_phone_audio_duck()
        else:
            if not was_transcribing:
                try:
                    self.recorder.cancel()
                except Exception:
                    logger.exception("Error cancelling audio recorder")
            self.audio_duck.release("pc")

        # Erase any unfinished in-place live-typed partial so cancel leaves editor clean
        erase_n = self.live_typer.plan_erase()
        if erase_n > 0:
            try:
                with self._inject_lock:
                    self._apply_live_replace_locked(erase_n, "")
            except Exception:
                logger.debug("Cancel erase live partial ignored error", exc_info=True)

        self._emit(AppState.IDLE, message="Đã hủy ghi âm")
        return AppState.IDLE.value

    def _transcribe_and_inject(
        self,
        wav_bytes: bytes,
        language: str,
        source: str = "pc",
        duration_s: float = 0.0,
        capture_mode: str = "dictation",
        session_id: str = "",
    ) -> None:
        try:
            if not wav_bytes:
                stale = self._validate_incoming_session(session_id, source=source)
                if stale:
                    return
                with self._lock:
                    if not session_id or session_id == self._active_session_id:
                        self._active_session_id = ""
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                self._emit(AppState.IDLE, message="Không có âm thanh")
                return

            if capture_mode == "agent":
                try:
                    raw_text = self.stt_engine.transcribe(
                        wav_bytes,
                        language=language,
                        initial_prompt_override=AGENT_INITIAL_PROMPT,
                    )
                except TypeError:
                    raw_text = self.stt_engine.transcribe(wav_bytes, language=language)
                self.execute_agent_utterance(
                    raw_text, source=source, duration_s=duration_s, session_id=session_id
                )
                return

            dictation_prompt = self._effective_dictation_prompt()
            t_pipe0 = time.perf_counter()
            t_stt0 = time.perf_counter()
            try:
                raw_text = self.stt_engine.transcribe(
                    wav_bytes,
                    language=language,
                    initial_prompt_override=dictation_prompt,
                )
            except TypeError:
                raw_text = self.stt_engine.transcribe(wav_bytes, language=language)
            stt_ms = (time.perf_counter() - t_stt0) * 1000.0

            stale_reason = self._validate_incoming_session(session_id, source=source)
            if stale_reason:
                logger.info(
                    "%s STT result ignored (%s, session=%r)",
                    source.upper(),
                    stale_reason,
                    session_id,
                )
                return

            glossed_text = self._apply_personal_glossary(raw_text)
            parsed = self._parser.parse(glossed_text)

            if parsed is None:
                self.eval_logger.record(
                    source=source,
                    capture_mode="dictation",
                    window_title=get_foreground_window_title()
                    if self.config.eval_logging_enabled
                    else "",
                    decision="noop",
                    raw_text=raw_text,
                    after_glossary=glossed_text,
                    stt_model=self.config.whisper_model,
                    stt_elapsed_ms=stt_ms,
                    total_ms=(time.perf_counter() - t_pipe0) * 1000.0,
                )
                with self._lock:
                    if not session_id or session_id == self._active_session_id:
                        self._active_session_id = ""
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                        self._capture_mode = "dictation"
                self._emit(AppState.IDLE, message="Không nhận diện được lời nói")
                return

            if isinstance(parsed, CommandAction):
                cmd_allowed, cmd_reason, _ = self._consume_target_state_for_result(
                    source=source,
                    session_id=session_id,
                    use_live_typer=False,
                    manual=False,
                )
                summary = f"[{parsed.command.value}]"
                if not cmd_allowed:
                    logger.info(
                        "%s dictation command skipped (%s): %s",
                        source.upper(),
                        cmd_reason,
                        parsed.command.value,
                    )
                    self.eval_logger.record(
                        source=source,
                        capture_mode="dictation",
                        window_title=get_foreground_window_title()
                        if self.config.eval_logging_enabled
                        else "",
                        decision=f"command_skipped:{cmd_reason}",
                        raw_text=raw_text,
                        after_glossary=glossed_text,
                        after_punctuation=summary,
                        final_text=summary,
                        stt_model=self.config.whisper_model,
                        stt_elapsed_ms=stt_ms,
                        total_ms=(time.perf_counter() - t_pipe0) * 1000.0,
                    )
                    with self._lock:
                        if not session_id or not self._active_session_id or session_id == self._active_session_id:
                            self._state = AppState.IDLE
                            self._active_capture_source = None
                            self._capture_mode = "dictation"
                            self._idle_event.set()
                    self._emit(
                        AppState.IDLE,
                        message="Chưa thực thi lệnh — Đích nhập đã thay đổi",
                    )
                    return

                with self._inject_lock:
                    self.injector.execute_command(parsed.command)
                self.usage_stats.record_command(
                    source=source, recording_seconds=duration_s
                )
                self.eval_logger.record(
                    source=source,
                    capture_mode="dictation",
                    window_title=get_foreground_window_title()
                    if self.config.eval_logging_enabled
                    else "",
                    decision=f"command:{parsed.command.value}",
                    raw_text=raw_text,
                    after_glossary=glossed_text,
                    final_text=summary,
                    stt_model=self.config.whisper_model,
                    stt_elapsed_ms=stt_ms,
                    total_ms=(time.perf_counter() - t_pipe0) * 1000.0,
                )
                logger.info(
                    "%s dictation action=command cmd=%s",
                    source.upper(),
                    parsed.command.value,
                )
                with self._lock:
                    self._last_transcript = summary
                    if not session_id or not self._active_session_id or session_id == self._active_session_id:
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                        self._capture_mode = "dictation"
                        self._idle_event.set()
                self._emit(
                    AppState.IDLE,
                    message=f"Lệnh: {parsed.command.value}",
                    last_transcript=summary,
                )
            elif isinstance(parsed, DictationText):
                window_title = (
                    get_foreground_window_title()
                    if (self.config.domain_context_enabled or self.config.eval_logging_enabled)
                    else ""
                )
                t_ai0 = time.perf_counter()
                final_text, ai_edited = self._maybe_apply_tiny_ai(
                    parsed.text,
                    language=language,
                    window_title=window_title,
                )
                ai_ms = (time.perf_counter() - t_ai0) * 1000.0
                post_ai_stale = self._validate_incoming_session(session_id, source=source)
                if post_ai_stale:
                    logger.info(
                        "%s STT result ignored post-AI (%s, session=%r)",
                        source.upper(),
                        post_ai_stale,
                        session_id,
                    )
                    return
                injected_ok = self._safe_inject_dictation(
                    final_text,
                    source=source,
                    window_title=window_title,
                    use_live_typer=self.live_typer.has_active_text,
                    session_id=session_id,
                )
                if self.config.domain_context_enabled:
                    self.context_window.record(final_text, window_title=window_title)
                self.usage_stats.record_utterance(
                    source=source,
                    text=final_text,
                    recording_seconds=duration_s,
                    ai_edited=ai_edited,
                )
                self.eval_logger.record(
                    source=source,
                    capture_mode="dictation",
                    window_title=window_title,
                    decision="text" if injected_ok else f"skipped:{self._last_inject_skip_reason or 'unfocused'}",
                    raw_text=raw_text,
                    after_glossary=glossed_text,
                    after_punctuation=parsed.text,
                    after_tiny_ai=final_text if ai_edited else "",
                    final_text=final_text,
                    stt_model=self.config.whisper_model,
                    stt_elapsed_ms=stt_ms,
                    tiny_ai_mode=self.config.tiny_ai_mode,
                    tiny_ai_model=self.config.tiny_ai_model if self.config.tiny_ai_mode != "off" else "",
                    tiny_ai_elapsed_ms=ai_ms if self.config.tiny_ai_mode != "off" else 0.0,
                    tiny_ai_reject_reason=(
                        getattr(self.tiny_ai_editor, "last_reject_reason", "")
                        if self.config.tiny_ai_mode != "off"
                        else ""
                    ),
                    total_ms=(time.perf_counter() - t_pipe0) * 1000.0,
                )
                logger.info(
                    "%s dictation action=text chars=%d ai_edited=%s focused=%s",
                    source.upper(),
                    len(final_text),
                    ai_edited,
                    injected_ok,
                )
                with self._lock:
                    self._last_transcript = final_text
                    if not session_id or not self._active_session_id or session_id == self._active_session_id:
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                self._emit(
                    AppState.IDLE,
                    message=(
                        final_text
                        if injected_ok
                        else "Chưa chèn — Đã lưu lịch sử"
                    ),
                    last_transcript=final_text,
                )
        except Exception as exc:
            logger.exception("Speech-to-text or injection pipeline failed")
            with self._lock:
                if not session_id or not self._active_session_id or session_id == self._active_session_id:
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._capture_mode = "dictation"
                    self._last_error = str(exc)
            self._emit(AppState.ERROR, message="Lỗi xử lý giọng nói", error=str(exc))
        finally:
            with self._lock:
                if not session_id or not self._active_session_id or session_id == self._active_session_id:
                    if self._state != AppState.RECORDING:
                        self._capture_mode = "dictation"
                    self._idle_event.set()

    def inject_remote_text(
        self,
        text: str,
        auto_commands: bool = True,
        *,
        mode: str | None = None,
        session_id: str | None = None,
        manual: bool = False,
    ) -> dict[str, Any]:
        """Inject Vietnamese Unicode text sent by PocketHID Android/PWA over BT/LAN.

        Enforces P0-04 recording session identity (rejecting stale/canceled/
        duplicate STT results without disturbing a newer session B) and P0-03
        target-window safety on ALL ``CommandAction`` and ``DictationText`` paths.
        Manual text submissions (``manual=True``, e.g. iPhone PWA typing) bypass
        recording session matching while still blocking unfocused shells.
        """
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")

        stale_reason = self._validate_incoming_session(
            session_id, source="phone", manual=manual
        )
        if stale_reason:
            logger.info(
                "Phone text ignored (%s, session=%r); active session preserved",
                stale_reason,
                session_id,
            )
            return {
                "action": "stale_ignored",
                "reason": stale_reason,
                "raw_text": text,
            }

        # P0-05: Never interleave manual PWA text into an active OR pending live-typed partial,
        # because a later Android final revision could backspace over the PWA text.
        if manual and self._has_live_or_pending_partial():
            return {
                "ok": False,
                "action": "deferred_recording_active",
                "error": "recording_active",
                "kept_draft": True,
                "message": "Đang ghi âm trực tiếp — đã giữ bản nháp, hãy gửi sau khi ghi âm xong",
            }

        phone_duration_s = 0.0 if manual else self._consume_phone_recording_duration()
        if not manual:
            self._release_phone_audio_duck()
        with self._lock:
            active_mode = self._capture_mode
        effective_mode = (
            mode.strip().lower()
            if isinstance(mode, str) and mode.strip().lower() in VALID_CAPTURE_MODES
            else ("dictation" if manual else active_mode)
        )
        if effective_mode == "agent":
            return self.execute_agent_utterance(
                text,
                source="phone",
                duration_s=phone_duration_s,
                session_id=session_id,
                manual=manual,
            )
        glossed_remote = self._apply_personal_glossary(text)
        parser = VoiceCommandParser(
            enable_commands=auto_commands,
            append_trailing_space=self.config.append_trailing_space,
            enable_inline_punctuation=self.config.inline_voice_punctuation,
        )
        parsed = parser.parse(glossed_remote)
        if parsed is None:
            if not manual:
                with self._lock:
                    pc_active = self._active_capture_source == "pc"
                    if not pc_active:
                        self._capture_target_token = None
                        self._capture_target_blocked_reason = ""
                        self._stale_partial_guard = None
                    sid_clean = str(session_id or "").strip()
                    if sid_clean:
                        self._mark_session_completed_locked(sid_clean)
                        if sid_clean == self._active_session_id:
                            self._active_session_id = ""
                        if sid_clean == self._pending_phone_session_id:
                            self._pending_phone_session_id = ""
                            self._pending_phone_target_token = None
                            self._pending_phone_blocked_reason = ""
                            self._pending_phone_stale_partial = None
                    self._cancel_phone_finish_timer_locked()
                    if self._active_capture_source == "phone":
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                        self._idle_event.set()
                if not pc_active:
                    self.live_typer.reset()
            return {"action": "noop", "text": ""}

        if isinstance(parsed, CommandAction):
            cmd_allowed, cmd_reason, _ = self._consume_target_state_for_result(
                source="phone",
                session_id=str(session_id or ""),
                use_live_typer=not manual,
                manual=manual,
            )
            summary = f"[{parsed.command.value}]"
            if not cmd_allowed:
                if not manual:
                    self.live_typer.reset()
                logger.info(
                    "Phone voice command skipped (%s): %s",
                    cmd_reason,
                    parsed.command.value,
                )
                with self._lock:
                    self._cancel_phone_finish_timer_locked()
                    if not manual and self._active_capture_source == "phone":
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                        self._idle_event.set()
                    current_state = self._state
                if not manual and self.is_phone_connected():
                    self._phone_session.update_status("idle")
                self._emit(
                    current_state,
                    message="Chưa thực thi lệnh — Đích nhập đã thay đổi",
                )
                return {
                    "action": "command_skipped",
                    "reason": cmd_reason,
                    "command": parsed.command.value,
                    "raw_text": text,
                }

            erase_n = 0 if manual else self.live_typer.plan_erase()
            with self._inject_lock:
                if erase_n > 0:
                    self._apply_live_replace_locked(erase_n, "")
                self.injector.execute_command(parsed.command)
            self.usage_stats.record_command(
                source="phone", recording_seconds=phone_duration_s
            )
            with self._lock:
                self._cancel_phone_finish_timer_locked()
                self._last_transcript = summary
                if not manual and self._active_capture_source == "phone":
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._idle_event.set()
                current_state = self._state
            if not manual and self.is_phone_connected():
                self._phone_session.update_status("idle")
            self._emit(
                current_state,
                message=f"📱 Lệnh: {parsed.command.value}",
                last_transcript=summary,
            )
            return {
                "action": "command",
                "command": parsed.command.value,
                "raw_text": text,
            }

        window_title = (
            get_foreground_window_title()
            if (self.config.domain_context_enabled or self.config.eval_logging_enabled)
            else ""
        )
        t_remote0 = time.perf_counter()
        t_ai0 = time.perf_counter()
        final_text, ai_edited = self._maybe_apply_tiny_ai(
            parsed.text,
            language=self.config.language,
            window_title=window_title,
        )
        ai_ms = (time.perf_counter() - t_ai0) * 1000.0
        post_ai_stale = self._validate_incoming_session(
            session_id, source="phone", manual=manual
        )
        if post_ai_stale:
            logger.info(
                "Phone text ignored post-AI (%s, session=%r); active session preserved",
                post_ai_stale,
                session_id,
            )
            return {
                "action": "stale_ignored",
                "reason": post_ai_stale,
                "raw_text": text,
            }
        injected_ok = self._safe_inject_dictation(
            final_text,
            source="phone",
            window_title=window_title,
            use_live_typer=not manual,
            session_id=str(session_id or ""),
            manual=manual,
        )
        skip_reason = "" if injected_ok else self._last_inject_skip_reason
        if self.config.domain_context_enabled:
            self.context_window.record(final_text, window_title=window_title)
        self.usage_stats.record_utterance(
            source="phone",
            text=final_text,
            recording_seconds=phone_duration_s,
            ai_edited=ai_edited,
        )
        self.eval_logger.record(
            source="phone",
            capture_mode="dictation",
            window_title=window_title,
            decision="text" if injected_ok else f"skipped:{skip_reason or 'unfocused'}",
            raw_text=text,
            after_glossary=glossed_remote,
            after_punctuation=parsed.text,
            after_tiny_ai=final_text if ai_edited else "",
            final_text=final_text,
            stt_model=f"phone:{self.phone_transport or 'remote'}",
            tiny_ai_mode=self.config.tiny_ai_mode,
            tiny_ai_model=self.config.tiny_ai_model if self.config.tiny_ai_mode != "off" else "",
            tiny_ai_elapsed_ms=ai_ms if self.config.tiny_ai_mode != "off" else 0.0,
            tiny_ai_reject_reason=(
                getattr(self.tiny_ai_editor, "last_reject_reason", "")
                if self.config.tiny_ai_mode != "off"
                else ""
            ),
            total_ms=(time.perf_counter() - t_remote0) * 1000.0,
        )
        logger.info(
            "Phone dictation (%s): action=text chars=%d ai_edited=%s focused=%s",
            self.phone_transport or "remote",
            len(final_text),
            ai_edited,
            injected_ok,
        )
        with self._lock:
            if not manual:
                self._cancel_phone_finish_timer_locked()
            self._last_transcript = final_text
            if not manual and self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._idle_event.set()
            current_state = self._state
        if not manual and self.is_phone_connected():
            self._phone_session.update_status("idle")
        self._emit(
            current_state,
            message=(
                final_text
                if injected_ok
                else "Chưa chèn — Đã lưu lịch sử"
            ),
            last_transcript=final_text,
        )
        res_payload: dict[str, Any] = {
            "action": "text",
            "text": final_text,
            "ai_edited": ai_edited,
        }
        if not injected_ok:
            res_payload["saved_fallback"] = True
            if skip_reason:
                res_payload["skip_reason"] = skip_reason
        return res_payload

    def inject_remote_command(
        self,
        command_name: str,
        *,
        session_id: str | None = None,
        manual: bool = False,
    ) -> dict[str, Any]:
        """Execute a named voice command sent over BT/LAN with target & session guards."""
        cmd = parse_command_name(command_name)
        stale_reason = self._validate_incoming_session(
            session_id, source="phone", manual=manual
        )
        if stale_reason:
            return {"action": "stale_ignored", "reason": stale_reason, "command": cmd.value}
        cmd_allowed, cmd_reason, _ = self._consume_target_state_for_result(
            source="phone",
            session_id=str(session_id or ""),
            use_live_typer=False,
            manual=manual,
        )
        if not cmd_allowed:
            if not manual:
                self._consume_phone_recording_duration()
                self._release_phone_audio_duck()
                with self._lock:
                    self._cancel_phone_finish_timer_locked()
                    if self._active_capture_source == "phone":
                        self._state = AppState.IDLE
                        self._active_capture_source = None
                        self._idle_event.set()
                    current_state = self._state
                if self.is_phone_connected():
                    self._phone_session.update_status("idle")
                self._emit(
                    current_state,
                    message="Chưa thực thi lệnh — Đích nhập đã thay đổi",
                )
            return {
                "action": "command_skipped",
                "reason": cmd_reason,
                "command": cmd.value,
            }
        phone_duration_s = 0.0 if manual else self._consume_phone_recording_duration()
        if not manual:
            self._release_phone_audio_duck()
        with self._inject_lock:
            self.injector.execute_command(cmd)
        self.usage_stats.record_command(
            source="phone", recording_seconds=phone_duration_s
        )
        summary = f"[{cmd.value}]"
        with self._lock:
            self._cancel_phone_finish_timer_locked()
            self._last_transcript = summary
            if self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._idle_event.set()
            current_state = self._state
        if self.is_phone_connected():
            self._phone_session.update_status("idle")
        self._emit(
            current_state,
            message=f"📱 Lệnh: {cmd.value}",
            last_transcript=summary,
        )
        return {"action": "command", "command": cmd.value}

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        """Block until any active recording/transcription completes (returns True if settled)."""
        return self._idle_event.wait(timeout=timeout)
