"""Core thread-safe state machine orchestrating recording, STT, and text injection.

Ties together ``DesktopConfig``, ``AudioRecorder``, ``SpeechToTextEngine``,
``TextInjector``, and ``VoiceCommandParser`` with clean dependency injection and
non-blocking asynchronous transcription so hotkeys, tray UI, and LAN requests stay
instantaneously responsive.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import logging
from pathlib import Path
import threading
from typing import Any, Callable

from pockethid_desktop import __version__
from pockethid_desktop.audio_recorder import AudioRecorder
from pockethid_desktop.config import DesktopConfig, VALID_LANGUAGES, save_config
from pockethid_desktop.stt_engine import SpeechToTextEngine
from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommandParser,
    parse_command_name,
)
from pockethid_desktop.win32_injector import TextInjector

logger = logging.getLogger(__name__)


class AppState(str, Enum):
    """Lifecycle states of the desktop dictation controller."""

    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    ERROR = "error"


@dataclass(frozen=True)
class ControllerEvent:
    """Immutable notification emitted whenever state or transcript updates."""

    state: AppState
    message: str = ""
    last_transcript: str = ""
    error: str = ""


StateListener = Callable[[ControllerEvent], None]


class DesktopCompanionController:
    """Thread-safe orchestrator for PC mic dictation and remote LAN text injection."""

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

        self._state: AppState = AppState.IDLE
        self._last_transcript: str = ""
        self._last_error: str = ""
        self._worker_thread: threading.Thread | None = None
        self._listeners: list[StateListener] = []
        if on_state_change is not None:
            self._listeners.append(on_state_change)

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
        )
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("Error inside controller state listener")

    def get_status(self) -> dict[str, Any]:
        """Return JSON-serializable controller health and status metadata."""
        with self._lock:
            return {
                "state": self._state.value,
                "language": self.config.language,
                "backend": self.stt_engine.name,
                "hotkey": self.config.hotkey,
                "last_transcript": self._last_transcript,
                "version": __version__,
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
        self._emit(current_state, message=f"Language: {normalized.upper()}")

    def start_recording(self) -> str:
        """Start PC microphone capture if currently idle or recovering from error.

        Returns:
            Resulting state string (``"recording"``, ``"transcribing"``, or ``"error"``).
        """
        with self._lock:
            if self._state in (AppState.RECORDING, AppState.TRANSCRIBING):
                return self._state.value
            self._state = AppState.RECORDING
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
                self._last_error = str(exc)
                self._idle_event.set()
            self._emit(AppState.ERROR, message="Mic error", error=str(exc))
            return AppState.ERROR.value

        self._emit(AppState.RECORDING, message="Đang nghe...")
        return AppState.RECORDING.value

    def stop_recording(self) -> str:
        """Stop active microphone capture and start asynchronous transcription.

        Returns:
            Resulting state string (``"transcribing"``, ``"idle"``, or ``"error"``).
        """
        with self._lock:
            if self._state != AppState.RECORDING:
                return self._state.value
            self._state = AppState.TRANSCRIBING
            language = self.config.language

        return self._finish_capture_and_spawn_stt(language)

    def _finish_capture_and_spawn_stt(self, language: str) -> str:
        self._emit(AppState.TRANSCRIBING, message="Đang xử lý...")

        try:
            wav_bytes = self.recorder.stop()
        except Exception as exc:
            logger.exception("Failed to stop audio recorder")
            with self._lock:
                self._state = AppState.ERROR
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
        """Atomically toggle between ``IDLE``/``ERROR`` -> ``RECORDING`` -> ``TRANSCRIBING``.

        Ignores toggles while transcription is already running to prevent race
        conditions or double-starting the microphone.
        """
        action: str
        language: str = self.config.language
        with self._lock:
            if self._state in (AppState.IDLE, AppState.ERROR):
                self._state = AppState.RECORDING
                self._last_error = ""
                self._idle_event.clear()
                action = "start"
            elif self._state == AppState.RECORDING:
                self._state = AppState.TRANSCRIBING
                language = self.config.language
                action = "stop"
            else:
                # Currently TRANSCRIBING: ignore re-entrant trigger safely
                return self._state.value

        if action == "start":
            return self._begin_recorder_capture()
        return self._finish_capture_and_spawn_stt(language)

    def cancel_recording(self) -> str:
        """Abort an active recording session without transcribing."""
        with self._lock:
            if self._state != AppState.RECORDING:
                return self._state.value
            self._state = AppState.IDLE
            self._idle_event.set()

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
                self._emit(AppState.IDLE, message="Không có âm thanh")
                return

            raw_text = self.stt_engine.transcribe(wav_bytes, language=language)
            parsed = self._parser.parse(raw_text)

            if parsed is None:
                with self._lock:
                    self._state = AppState.IDLE
                self._emit(AppState.IDLE, message="Không nhận diện được lời nói")
                return

            if isinstance(parsed, CommandAction):
                with self._inject_lock:
                    self.injector.execute_command(parsed.command)
                summary = f"[{parsed.command.value}]"
                with self._lock:
                    self._last_transcript = summary
                    self._state = AppState.IDLE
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
                self._emit(
                    AppState.IDLE,
                    message=parsed.text,
                    last_transcript=parsed.text,
                )
        except Exception as exc:
            logger.exception("Speech-to-text or injection pipeline failed")
            with self._lock:
                self._state = AppState.ERROR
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
                current_state = self._state
            self._emit(
                current_state,
                message=f"Phone cmd: {parsed.command.value}",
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
            current_state = self._state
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
            current_state = self._state
        self._emit(
            current_state,
            message=f"Phone cmd: {cmd.value}",
            last_transcript=summary,
        )
        return {"action": "command", "command": cmd.value}

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        """Block until any active recording/transcription completes (returns True if settled)."""
        return self._idle_event.wait(timeout=timeout)
