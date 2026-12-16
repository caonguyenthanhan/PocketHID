"""Core thread-safe state machine orchestrating recording, STT, and text injection.

Ties together ``DesktopConfig``, ``AudioRecorder``, ``SpeechToTextEngine``,
``TextInjector``, ``VoiceCommandParser``, and ``PhoneBridgeSession`` with clean
dependency injection and non-blocking asynchronous transcription so hotkeys,
floating pill UI, and bi-directional Android Phone LAN bridge stay instantaneously
responsive.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
import logging
from pathlib import Path
import threading
import time
from typing import Any, Callable

from pockethid_desktop import __version__
from pockethid_desktop.audio_recorder import AudioRecorder
from pockethid_desktop.config import (
    DesktopConfig,
    VALID_LANGUAGES,
    VALID_MIC_SOURCES,
    save_config,
)
from pockethid_desktop.stt_engine import SpeechToTextEngine
from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommandParser,
    parse_command_name,
)
from pockethid_desktop.win32_injector import TextInjector

logger = logging.getLogger(__name__)

PHONE_SESSION_TTL_SECONDS: float = 35.0
MIN_POLL_TIMEOUT_SECONDS: float = 1.0
MAX_POLL_TIMEOUT_SECONDS: float = 25.0
VALID_PHONE_STATES: frozenset[str] = frozenset(
    {"idle", "listening", "processing", "error"}
)
VALID_PHONE_COMMANDS: frozenset[str] = frozenset({"start_voice", "stop_voice"})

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


StateListener = Callable[[ControllerEvent], None]


class PhoneBridgeSession:
    """Thread-safe long-poll session tracker for the armed Android Phone Mic.

    Coordinates instant (< 5ms) command wakeup between the PC UI/hotkey thread
    and the Android phone's HTTP long-poll worker thread via ``threading.Condition``.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = PHONE_SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize an empty phone bridge session.

        Args:
            ttl_seconds: Session liveness timeout in seconds since last phone heartbeat.
            clock: Monotonic clock callable (injectable for deterministic tests).
        """
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._cond = threading.Condition()

        self._registered: bool = False
        self._device_name: str = ""
        self._last_seen: float = 0.0
        self._phone_state: str = "idle"
        self._pending_commands: deque[str] = deque()
        self._generation: int = 0

    @property
    def condition(self) -> threading.Condition:
        """Return the underlying synchronization condition variable."""
        return self._cond

    def _is_connected_locked(self) -> bool:
        return (
            self._registered
            and (self._clock() - self._last_seen) < self._ttl_seconds
        )

    @property
    def device_name(self) -> str:
        """Return registered Android device name when connected, else empty string."""
        with self._cond:
            return self._device_name if self._is_connected_locked() else ""

    @property
    def phone_state(self) -> str:
        """Return current phone mic state when connected, else ``"idle"``."""
        with self._cond:
            return self._phone_state if self._is_connected_locked() else "idle"

    def is_connected(self) -> bool:
        """Return True if an Android phone is registered and recently active."""
        with self._cond:
            return self._is_connected_locked()

    def register(self, device_name: str = "Android Phone") -> dict[str, Any]:
        """Register or refresh an armed Android phone session."""
        clean_name = device_name.strip() if isinstance(device_name, str) else ""
        if not clean_name:
            clean_name = "Android Phone"
        with self._cond:
            self._registered = True
            self._device_name = clean_name
            self._last_seen = self._clock()
            self._phone_state = "idle"
            self._pending_commands.clear()
            self._cond.notify_all()
            return {
                "device_name": self._device_name,
                "connected": True,
                "phone_state": self._phone_state,
            }

    def unregister(self) -> None:
        """Disconnect the phone immediately and wake any blocked long-pollers."""
        with self._cond:
            self._registered = False
            self._device_name = ""
            self._last_seen = 0.0
            self._phone_state = "idle"
            self._pending_commands.clear()
            self._generation += 1
            self._cond.notify_all()

    def wake_all(self) -> None:
        """Wake all blocked long-poll threads with ``"noop"`` (e.g. during shutdown)."""
        with self._cond:
            self._generation += 1
            self._cond.notify_all()

    def enqueue_command(self, command: str) -> None:
        """Queue ``"start_voice"`` or ``"stop_voice"`` and wake the phone immediately."""
        if command not in VALID_PHONE_COMMANDS:
            raise ValueError(
                f"command must be one of {sorted(VALID_PHONE_COMMANDS)}, got {command!r}."
            )
        with self._cond:
            if command == "start_voice":
                self._phone_state = "listening"
                # Deduplicate back-to-back unconsumed start requests
                if not self._pending_commands or self._pending_commands[-1] != "start_voice":
                    self._pending_commands.append("start_voice")
            else:
                self._phone_state = "idle"
                # Drop any unconsumed start_voice superseded by stop_voice
                while self._pending_commands and self._pending_commands[-1] == "start_voice":
                    self._pending_commands.pop()
                self._pending_commands.append("stop_voice")
            self._cond.notify_all()

    def poll(self, timeout_s: float = 20.0, *, clamp: bool = True) -> str:
        """Wait for a pending PC->Phone command or return ``"noop"`` on timeout/unregister."""
        wait_s = float(timeout_s)
        if clamp:
            wait_s = max(MIN_POLL_TIMEOUT_SECONDS, min(MAX_POLL_TIMEOUT_SECONDS, wait_s))
        else:
            wait_s = max(0.01, wait_s)

        with self._cond:
            if not self._registered:
                return "noop"

            self._last_seen = self._clock()
            my_gen = self._generation

            if self._pending_commands:
                return self._pending_commands.popleft()

            deadline = self._clock() + wait_s
            while (
                self._registered
                and self._generation == my_gen
                and not self._pending_commands
            ):
                remaining = deadline - self._clock()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)

            if self._registered:
                self._last_seen = self._clock()

            if (
                self._registered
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
        on_state_change: StateListener | None = None,
        config_path: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the controller with injected components.

        Args:
            config: Validated runtime configuration.
            recorder: Audio capture backend implementing ``AudioRecorder``.
            stt_engine: Speech-to-text backend implementing ``SpeechToTextEngine``.
            injector: OS text/key injector implementing ``TextInjector``.
            parser: Optional voice command parser (created from ``config`` if omitted).
            on_state_change: Optional initial state/toast listener callback.
            config_path: Optional path used when persisting runtime settings changes.
            clock: Optional monotonic clock callable for phone session TTL tracking.
        """
        self.config = config
        self.recorder = recorder
        self.stt_engine = stt_engine
        self.injector = injector
        self.config_path = config_path
        self._parser = parser or VoiceCommandParser(
            enable_commands=config.auto_voice_commands,
            append_trailing_space=config.append_trailing_space,
        )

        self._lock = threading.Lock()
        self._inject_lock = threading.Lock()
        self._idle_event = threading.Event()
        self._idle_event.set()

        self._phone_session = PhoneBridgeSession(clock=clock)
        self._phone_cond = self._phone_session.condition
        self._active_capture_source: str | None = None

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
    ) -> None:
        phone_connected = self.is_phone_connected()
        phone_device = self.phone_device_name
        active_source = self.resolve_active_source()
        with self._lock:
            listeners = list(self._listeners)
            transcript = (
                self._last_transcript if last_transcript is None else last_transcript
            )

        event = ControllerEvent(
            state=state,
            message=message,
            last_transcript=transcript,
            error=error,
            active_source=active_source,
            phone_connected=phone_connected,
            phone_device=phone_device,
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
                "last_transcript": self._last_transcript,
                "version": __version__,
                "phone_connected": phone_connected,
                "phone_device": phone_device,
                "mic_source": mic_source,
                "active_source": active_source,
            }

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
        """Update microphone source preference (``auto``, ``phone``, or ``pc``)."""
        normalized = source.strip().lower()
        if normalized not in VALID_MIC_SOURCES:
            raise ValueError(
                f"mic_source must be one of {sorted(VALID_MIC_SOURCES)}, got {source!r}."
            )
        with self._lock:
            self.config.mic_source = normalized
            current_state = self._state
        if persist:
            save_config(self.config, config_path=self.config_path)
        label = _MIC_SOURCE_LABELS.get(normalized, normalized)
        self._emit(current_state, message=f"Mic: {label}")

    # ------------------------------------------------------------------
    # Bi-directional Android Phone Hands-Free Bridge API
    # ------------------------------------------------------------------

    def register_phone(self, device_name: str = "Android Phone") -> dict[str, Any]:
        """Register an armed Android phone mic for one-hand PC-triggered voice typing."""
        info = self._phone_session.register(device_name)
        with self._lock:
            current_state = self._state
            language = self.config.language
            mic_source = self.config.mic_source
        self._emit(
            current_state,
            message=f"📱 ĐT sẵn sàng: {info['device_name']}",
        )
        return {
            "device_name": info["device_name"],
            "connected": True,
            "language": language,
            "mic_source": mic_source,
        }

    def unregister_phone(self) -> None:
        """Mark the Android phone disconnected and wake any waiting poll immediately."""
        self._phone_session.unregister()
        with self._lock:
            if self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._idle_event.set()
            current_state = self._state
        self._emit(current_state, message="📱 Đã ngắt kết nối Mic ĐT")

    def wake_phone_pollers(self) -> None:
        """Wake any blocked ``/phone/poll`` threads (used during graceful shutdown)."""
        self._phone_session.wake_all()

    def poll_phone_command(self, timeout_s: float = 20.0) -> dict[str, Any]:
        """Long-poll for the next PC->Phone voice command (clamped to 1..25s)."""
        cmd = self._phone_session.poll(timeout_s=timeout_s, clamp=True)
        with self._lock:
            language = self.config.language
        return {"command": cmd, "language": language}

    def update_phone_status(
        self,
        state: str,
        partial_text: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        """Sync live phone voice recognition status onto the PC floating pill."""
        snapshot = self._phone_session.update_status(
            state, partial_text=partial_text, error=error
        )
        phone_state = snapshot["state"]

        if phone_state == "listening":
            with self._lock:
                if self._active_capture_source != "pc":
                    self._state = AppState.RECORDING
                    self._active_capture_source = "phone"
                    self._last_error = ""
                    self._idle_event.clear()
            clean_partial = partial_text.strip()
            msg = f"📱 {clean_partial}" if clean_partial else "📱 Đang nghe (Mic ĐT)..."
            self._emit(AppState.RECORDING, message=msg)
        elif phone_state == "processing":
            with self._lock:
                if self._active_capture_source != "pc":
                    self._state = AppState.TRANSCRIBING
                    self._active_capture_source = "phone"
            self._emit(AppState.TRANSCRIBING, message="📱 Đang nhận diện...")
        elif phone_state == "error":
            err_msg = error.strip() or "Lỗi Mic ĐT"
            with self._lock:
                if self._active_capture_source != "pc":
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._last_error = err_msg
                    self._idle_event.set()
            self._emit(AppState.ERROR, message="Lỗi Mic ĐT", error=err_msg)
        else:
            # "idle"
            with self._lock:
                if self._active_capture_source != "pc":
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._idle_event.set()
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
            self._state = AppState.RECORDING
            self._active_capture_source = "pc"
            self._last_error = ""
            self._idle_event.clear()

        return self._begin_recorder_capture()

    def _begin_recorder_capture(self) -> str:
        try:
            self.recorder.start()
        except Exception as exc:
            logger.exception("Failed to start audio recorder")
            with self._lock:
                self._state = AppState.ERROR
                self._active_capture_source = None
                self._last_error = str(exc)
                self._idle_event.set()
            self._emit(AppState.ERROR, message="Mic error", error=str(exc))
            return AppState.ERROR.value

        self._emit(AppState.RECORDING, message="💻 Đang nghe (Mic PC)...")
        return AppState.RECORDING.value

    def stop_recording(self) -> str:
        """Stop active microphone capture and trigger transcription (or stop phone mic).

        Returns:
            Resulting state string (``"transcribing"``, ``"idle"``, or ``"error"``).
        """
        with self._lock:
            if self._state != AppState.RECORDING:
                return self._state.value
            if self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._idle_event.set()
                stop_phone = True
            else:
                self._state = AppState.TRANSCRIBING
                language = self.config.language
                stop_phone = False

        if stop_phone:
            self._phone_session.enqueue_command("stop_voice")
            self._emit(AppState.IDLE, message="Đang dừng Mic ĐT...")
            return AppState.IDLE.value

        return self._finish_capture_and_spawn_stt(language)

    def _finish_capture_and_spawn_stt(self, language: str) -> str:
        model_not_loaded = getattr(self.stt_engine, "is_loaded", True) is False
        status_msg = (
            "Đang tải model Whisper..." if model_not_loaded else "Đang xử lý..."
        )
        self._emit(AppState.TRANSCRIBING, message=status_msg)

        try:
            wav_bytes = self.recorder.stop()
        except Exception as exc:
            logger.exception("Failed to stop audio recorder")
            with self._lock:
                self._state = AppState.ERROR
                self._active_capture_source = None
                self._last_error = str(exc)
                self._idle_event.set()
            self._emit(AppState.ERROR, message="Stop mic error", error=str(exc))
            return AppState.ERROR.value

        worker = threading.Thread(
            target=self._transcribe_and_inject,
            args=(wav_bytes, language),
            name="pockethid-stt-worker",
            daemon=True,
        )
        with self._lock:
            self._worker_thread = worker
        worker.start()
        return AppState.TRANSCRIBING.value

    def toggle_recording(self) -> str:
        """Atomically toggle dictation using the active mic source (Phone or PC).

        - If an active PC recording is in progress, stops it and transcribes.
        - If ``mic_source == "phone"`` or (``mic_source == "auto"`` and phone is connected),
          dispatches ``start_voice`` / ``stop_voice`` directly to the armed Android phone.
        - Otherwise falls back seamlessly to the local PC microphone + ``faster-whisper``.
        """
        # 1. Preserve in-flight PC recording/transcribing transitions safely.
        with self._lock:
            if (
                self._state == AppState.RECORDING
                and self._active_capture_source == "pc"
            ):
                self._state = AppState.TRANSCRIBING
                language = self.config.language
                pc_action = "stop"
            elif (
                self._state == AppState.TRANSCRIBING
                and self._active_capture_source == "pc"
            ):
                return self._state.value
            else:
                pc_action = ""
                mic_source = self.config.mic_source

        if pc_action == "stop":
            return self._finish_capture_and_spawn_stt(language)

        # 2. Resolve target source (Phone vs PC).
        phone_connected = self.is_phone_connected()
        use_phone = mic_source == "phone" or (mic_source == "auto" and phone_connected)

        if use_phone:
            if not phone_connected:
                err_msg = "Chưa kết nối Mic ĐT — mở PocketHID 1-Tay"
                with self._lock:
                    self._state = AppState.ERROR
                    self._active_capture_source = None
                    self._last_error = err_msg
                    self._idle_event.set()
                self._emit(AppState.ERROR, message=err_msg, error=err_msg)
                return AppState.ERROR.value

            if self._phone_session.phone_state == "listening":
                self._phone_session.enqueue_command("stop_voice")
                with self._lock:
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                    self._idle_event.set()
                self._emit(AppState.IDLE, message="Đang dừng Mic ĐT...")
                return AppState.IDLE.value

            self._phone_session.enqueue_command("start_voice")
            with self._lock:
                self._state = AppState.RECORDING
                self._active_capture_source = "phone"
                self._last_error = ""
                self._idle_event.clear()
            self._emit(AppState.RECORDING, message="📱 Đang nghe (Mic ĐT)...")
            return AppState.RECORDING.value

        # 3. PC Mic path.
        with self._lock:
            if self._state in (AppState.IDLE, AppState.ERROR):
                self._state = AppState.RECORDING
                self._active_capture_source = "pc"
                self._last_error = ""
                self._idle_event.clear()
                action = "start"
            elif self._state == AppState.RECORDING:
                self._state = AppState.TRANSCRIBING
                language = self.config.language
                action = "stop"
            else:
                return self._state.value

        if action == "start":
            return self._begin_recorder_capture()
        return self._finish_capture_and_spawn_stt(language)

    def cancel_recording(self) -> str:
        """Abort an active recording session without transcribing."""
        with self._lock:
            if self._state != AppState.RECORDING:
                return self._state.value
            was_phone = self._active_capture_source == "phone"
            self._state = AppState.IDLE
            self._active_capture_source = None
            self._idle_event.set()

        if was_phone:
            self._phone_session.enqueue_command("stop_voice")
        else:
            try:
                self.recorder.cancel()
            except Exception:
                logger.exception("Error cancelling audio recorder")

        self._emit(AppState.IDLE, message="Đã hủy ghi âm")
        return AppState.IDLE.value

    def _transcribe_and_inject(self, wav_bytes: bytes, language: str) -> None:
        try:
            if not wav_bytes:
                with self._lock:
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                self._emit(AppState.IDLE, message="Không có âm thanh")
                return

            raw_text = self.stt_engine.transcribe(wav_bytes, language=language)
            parsed = self._parser.parse(raw_text)

            if parsed is None:
                with self._lock:
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                self._emit(AppState.IDLE, message="Không nhận diện được lời nói")
                return

            if isinstance(parsed, CommandAction):
                with self._inject_lock:
                    self.injector.execute_command(parsed.command)
                summary = f"[{parsed.command.value}]"
                with self._lock:
                    self._last_transcript = summary
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                self._emit(
                    AppState.IDLE,
                    message=f"Lệnh: {parsed.command.value}",
                    last_transcript=summary,
                )
            elif isinstance(parsed, DictationText):
                with self._inject_lock:
                    self.injector.inject_text(parsed.text)
                with self._lock:
                    self._last_transcript = parsed.text
                    self._state = AppState.IDLE
                    self._active_capture_source = None
                self._emit(
                    AppState.IDLE,
                    message=parsed.text,
                    last_transcript=parsed.text,
                )
        except Exception as exc:
            logger.exception("Speech-to-text or injection pipeline failed")
            with self._lock:
                self._state = AppState.ERROR
                self._active_capture_source = None
                self._last_error = str(exc)
            self._emit(AppState.ERROR, message="Lỗi xử lý giọng nói", error=str(exc))
        finally:
            self._idle_event.set()

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        """Inject Vietnamese Unicode text sent by PocketHID Android over LAN.

        Args:
            text: Recognized text from the phone microphone.
            auto_commands: When True, interpret VI/EN voice commands before typing.

        Returns:
            Dictionary describing the performed action (``"command"``, ``"text"``,
            or ``"noop"``).
        """
        if not isinstance(text, str):
            raise TypeError(f"text must be str, got {type(text).__name__}.")

        parser = VoiceCommandParser(
            enable_commands=auto_commands,
            append_trailing_space=self.config.append_trailing_space,
        )
        parsed = parser.parse(text)
        if parsed is None:
            return {"action": "noop", "text": ""}

        if isinstance(parsed, CommandAction):
            with self._inject_lock:
                self.injector.execute_command(parsed.command)
            summary = f"[{parsed.command.value}]"
            with self._lock:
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
                message=f"📱 Lệnh: {parsed.command.value}",
                last_transcript=summary,
            )
            return {
                "action": "command",
                "command": parsed.command.value,
                "raw_text": text,
            }

        with self._inject_lock:
            self.injector.inject_text(parsed.text)
        with self._lock:
            self._last_transcript = parsed.text
            if self._active_capture_source == "phone":
                self._state = AppState.IDLE
                self._active_capture_source = None
                self._idle_event.set()
            current_state = self._state
        if self.is_phone_connected():
            self._phone_session.update_status("idle")
        self._emit(
            current_state,
            message=parsed.text,
            last_transcript=parsed.text,
        )
        return {"action": "text", "text": parsed.text}

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        """Execute a named voice command sent over LAN."""
        cmd = parse_command_name(command_name)
        with self._inject_lock:
            self.injector.execute_command(cmd)
        summary = f"[{cmd.value}]"
        with self._lock:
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
