"""FastAPI local HTTP + SSE service layer for PocketHID Desktop v3.0.0.

Exposes the frozen REST & SSE contract defined in ``.agent/api-contract.md``
strictly on ``127.0.0.1`` with mandatory ``X-PocketHID-Service-Token`` auth
(constant-time ``hmac.compare_digest``).

Architectural invariants:
- Zero imports of ``tkinter``, ``pystray``, or ``ui_tray``.
- Zero ``sys.exit()`` calls inside route handlers.
- Business errors return clean JSON ``{"ok": false, "error": "..."}``.
- Win32 clipboard copy uses ``ctypes`` directly without Tkinter.
"""

from __future__ import annotations

import asyncio
import base64
from collections import deque
from contextlib import asynccontextmanager
import ctypes
from ctypes import wintypes
import hmac
import io
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any, AsyncIterator, Callable, Mapping

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, StrictBool

from pockethid_desktop import __version__
from pockethid_desktop.app import ControllerEvent, DesktopCompanionController
from pockethid_desktop.audio_recorder import list_input_devices
from pockethid_desktop.config import (
    AUDIO_DUCK_MODES,
    RECOMMENDED_TINY_AI_MODELS,
    RECOMMENDED_WHISPER_MODELS,
    TINY_AI_MODES,
    VALID_LANGUAGES,
    VALID_MIC_SOURCES,
    VALID_STT_BACKENDS,
    default_config_path,
    default_log_path,
    generate_lan_token,
    get_local_lan_ip,
    save_config,
)
from pockethid_desktop.context_glossary import (
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
)
from pockethid_desktop.iphone_pwa import build_iphone_pwa_url
from pockethid_desktop.pairing_qr import (
    build_pairing_uri,
    render_pairing_qr_image,
)
from pockethid_desktop.win32_system import (
    get_local_bluetooth_mac,
    get_pc_display_name,
    is_startup_enabled,
    set_startup_enabled,
)

logger = logging.getLogger(__name__)

SERVICE_TOKEN_HEADER: str = "X-PocketHID-Service-Token"
EVENT_RING_BUFFER_SIZE: int = 200
SSE_HEARTBEAT_INTERVAL_S: float = 10.0
AUDIO_LEVEL_MIN_INTERVAL_S: float = 1.0 / 12.0
QR_TARGET_PX: int = 200
DEFAULT_STATS_CSV_NAME: str = "pockethid_usage_stats.csv"

ALLOWED_CORS_ORIGINS: tuple[str, ...] = (
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
    "http://127.0.0.1",
    "http://localhost",
)
ALLOWED_CORS_ORIGIN_REGEX: str = r"^http://(127\.0\.0\.1|localhost)(:\d+)?$"

_CF_UNICODETEXT: int = 13
_GMEM_MOVEABLE: int = 0x0002

_VALID_PAIRING_MODES: frozenset[str] = frozenset({"android", "iphone"})
_ANDROID_PAIRING_HINT: str = "Mở PocketHID Android → Quét mã QR ghép đôi"
_IPHONE_PAIRING_HINT: str = (
    "Quét bằng Camera iPhone → Safari → Chia sẻ → Thêm vào MH chính (0đ)"
)
_IPHONE_LAN_OFF_HINT: str = "Bật Wi-Fi LAN Bridge để tạo mã QR iPhone Safari"


def copy_text_to_clipboard(text: str) -> bool:
    """Copy Unicode text to the Windows clipboard via Win32 ctypes (no Tkinter).

    Returns ``True`` on success, ``False`` on non-Windows platforms or API errors.
    """
    if sys.platform != "win32" or not isinstance(text, str):
        return False

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = (wintypes.HWND,)
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = ()
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = ()
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
    kernel32.GlobalAlloc.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = (wintypes.HANDLE,)
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = (wintypes.HANDLE,)
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = (wintypes.HANDLE,)
    kernel32.GlobalFree.restype = wintypes.HANDLE

    encoded = text.encode("utf-16-le") + b"\x00\x00"
    opened = False
    for attempt in range(4):
        if user32.OpenClipboard(None):
            opened = True
            break
        if attempt < 3:
            time.sleep(0.02)

    if not opened:
        logger.debug("OpenClipboard failed (WinError %s)", ctypes.get_last_error())
        return False

    h_mem = None
    try:
        if not user32.EmptyClipboard():
            logger.debug("EmptyClipboard failed (WinError %s)", ctypes.get_last_error())
            return False

        h_mem = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(encoded))
        if not h_mem:
            logger.debug("GlobalAlloc failed (WinError %s)", ctypes.get_last_error())
            return False

        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            logger.debug("GlobalLock failed (WinError %s)", ctypes.get_last_error())
            kernel32.GlobalFree(h_mem)
            h_mem = None
            return False

        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            kernel32.GlobalUnlock(h_mem)

        if not user32.SetClipboardData(_CF_UNICODETEXT, h_mem):
            logger.debug("SetClipboardData failed (WinError %s)", ctypes.get_last_error())
            kernel32.GlobalFree(h_mem)
            h_mem = None
            return False

        # Ownership transferred to Windows clipboard on success.
        h_mem = None
        return True
    except Exception:
        logger.debug("Win32 clipboard copy failed", exc_info=True)
        if h_mem:
            try:
                kernel32.GlobalFree(h_mem)
            except Exception:
                pass
        return False
    finally:
        try:
            user32.CloseClipboard()
        except Exception:
            pass


def render_qr_png_base64(uri: str, *, target_px: int = QR_TARGET_PX) -> str:
    """Render a pairing URI to a base64-encoded PNG image (empty if URI empty)."""
    if not uri or not uri.strip():
        return ""
    img = render_pairing_qr_image(uri, target_px=target_px)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def format_sse_frame(seq: int, event_type: str, data: Mapping[str, Any]) -> str:
    """Format a numbered Server-Sent Events frame."""
    encoded = json.dumps(dict(data), ensure_ascii=False)
    return f"id: {seq}\nevent: {event_type}\ndata: {encoded}\n\n"


def _serialize_controller_event(event: ControllerEvent) -> dict[str, Any]:
    return {
        "state": event.state.value,
        "message": event.message,
        "last_transcript": event.last_transcript,
        "error": event.error,
        "active_source": event.active_source,
        "phone_connected": event.phone_connected,
        "phone_device": event.phone_device,
        "phone_transport": event.phone_transport,
        "capture_mode": event.capture_mode,
        "pending_confirm_label": event.pending_confirm_label,
        "pending_confirm_id": event.pending_confirm_id,
        "pending_confirm_source": event.pending_confirm_source,
        "live_caption": event.live_caption,
        "audio_ducked": event.audio_ducked,
        "latest_transcript": event.latest_transcript,
        "ts": time.time(),
    }


class ServiceEventHub:
    """Thread-safe bounded ring buffer and async fan-out hub for SSE streams."""

    def __init__(
        self,
        *,
        max_events: int = EVENT_RING_BUFFER_SIZE,
        audio_min_interval_s: float = AUDIO_LEVEL_MIN_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self._events: deque[tuple[int, str, dict[str, Any]]] = deque(
            maxlen=max(1, int(max_events))
        )
        self._seq: int = 0
        self._audio_min_interval_s: float = max(0.0, float(audio_min_interval_s))
        self._last_audio_ts: float = 0.0
        self._last_audio_level: float = 0.0
        self._clock = clock
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
        self._closed: bool = False
        self._attached_controller: DesktopCompanionController | None = None

    @property
    def latest_seq(self) -> int:
        """Return the highest assigned event sequence number (0 if none yet)."""
        with self._lock:
            return self._seq

    @property
    def closed(self) -> bool:
        """Return True after ``shutdown()`` has been called."""
        with self._lock:
            return self._closed

    def _wake_subscribers_locked(self) -> None:
        for loop, wake_event in list(self._subscribers):
            try:
                loop.call_soon_threadsafe(wake_event.set)
            except RuntimeError:
                # Subscriber event loop already closed; cleanup happens in finally.
                pass

    def publish(self, event_type: str, data: Mapping[str, Any]) -> int:
        """Append an event to the ring buffer and notify active SSE subscribers."""
        payload = dict(data)
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._events.append((seq, event_type, payload))
            self._wake_subscribers_locked()
            return seq

    def publish_controller_event(self, event: ControllerEvent) -> int:
        """Publish a ``ControllerEvent`` as SSE event type ``controller_event``."""
        return self.publish("controller_event", _serialize_controller_event(event))

    def publish_audio_level(self, level: float) -> int | None:
        """Publish a throttled ``audio_level`` event (max ~12 Hz)."""
        try:
            clamped = round(max(0.0, min(1.0, float(level))), 3)
        except (TypeError, ValueError):
            return None

        now = self._clock()
        with self._lock:
            elapsed = now - self._last_audio_ts
            is_drop_to_zero = clamped == 0.0 and self._last_audio_level > 0.0
            if (
                self._last_audio_ts > 0.0
                and elapsed < self._audio_min_interval_s
                and not is_drop_to_zero
            ):
                return None
            self._last_audio_ts = now
            self._last_audio_level = clamped

        return self.publish("audio_level", {"level": clamped, "ts": time.time()})

    def get_events_since(self, last_seq: int) -> list[tuple[int, str, dict[str, Any]]]:
        """Return buffered events with ``seq > last_seq`` in ascending order."""
        cursor = max(0, int(last_seq))
        with self._lock:
            return [entry for entry in self._events if entry[0] > cursor]

    def attach_controller(self, controller: DesktopCompanionController) -> None:
        """Subscribe to controller state notifications (idempotent)."""
        if self._attached_controller is controller:
            return
        if self._attached_controller is not None:
            self._attached_controller.remove_listener(self.publish_controller_event)
        self._attached_controller = controller
        controller.add_listener(self.publish_controller_event)

    def detach_controller(self, controller: DesktopCompanionController | None = None) -> None:
        """Unsubscribe from controller state notifications."""
        target = controller if controller is not None else self._attached_controller
        if target is not None:
            target.remove_listener(self.publish_controller_event)
        if target is self._attached_controller:
            self._attached_controller = None

    def register_subscriber(
        self, loop: asyncio.AbstractEventLoop, wake_event: asyncio.Event
    ) -> None:
        """Register an SSE consumer wake-up signal."""
        with self._lock:
            self._subscribers.append((loop, wake_event))
            if self._closed:
                try:
                    loop.call_soon_threadsafe(wake_event.set)
                except RuntimeError:
                    pass

    def unregister_subscriber(
        self, loop: asyncio.AbstractEventLoop, wake_event: asyncio.Event
    ) -> None:
        """Remove an SSE consumer wake-up signal."""
        with self._lock:
            try:
                self._subscribers.remove((loop, wake_event))
            except ValueError:
                pass

    def shutdown(self) -> None:
        """Signal all active SSE streams to terminate promptly."""
        with self._lock:
            self._closed = True
            self._wake_subscribers_locked()


class LanToggleRequest(BaseModel):
    enabled: StrictBool


class SettingsUpdateRequest(BaseModel):
    mic_source: str | None = None
    language: str | None = None
    live_type_enabled: StrictBool | None = None
    live_type_allow_unverified_apps: StrictBool | None = None
    stt_backend: str | None = None
    streaming_vad_enabled: StrictBool | None = None
    streaming_pause_ms: int | None = None
    streaming_preview_interval_ms: int | None = None
    inline_voice_punctuation: StrictBool | None = None
    append_trailing_space: StrictBool | None = None
    whisper_model: str | None = None
    audio_input_device: str | None = None
    whisper_initial_prompt: str | None = None
    tiny_ai_mode: str | None = None
    tiny_ai_model: str | None = None
    agent_ai_fallback: StrictBool | None = None
    audio_duck_mode: str | None = None
    audio_duck_exclude_headphones: StrictBool | None = None
    eval_logging_enabled: StrictBool | None = None
    startup_enabled: StrictBool | None = None


class EvalFeedbackRequest(BaseModel):
    user_status: str
    user_edited: str = ""
    feedback_reason: str = ""


class GlossaryUpdateRequest(BaseModel):
    glossary_enabled: StrictBool | None = None
    domain_context_enabled: StrictBool | None = None
    enabled_glossary_packs: list[str] | None = None
    custom_glossary_packs: list[dict[str, Any]] | None = None
    user_keywords: list[str] | None = None
    user_aliases: dict[str, str] | None = None


def _default_open_path(path: Path) -> bool:
    if hasattr(os, "startfile"):
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    return False


def _validate_settings_payload(payload: SettingsUpdateRequest) -> dict[str, Any]:
    """Validate partial settings before mutating controller state."""
    validated: dict[str, Any] = {}
    if payload.mic_source is not None:
        norm = payload.mic_source.strip().lower()
        if norm not in VALID_MIC_SOURCES:
            raise ValueError(
                f"mic_source must be one of {sorted(VALID_MIC_SOURCES)}, got {payload.mic_source!r}."
            )
        validated["mic_source"] = norm
    if payload.language is not None:
        norm = payload.language.strip().lower()
        if norm not in VALID_LANGUAGES:
            raise ValueError(
                f"language must be one of {sorted(VALID_LANGUAGES)}, got {payload.language!r}."
            )
        validated["language"] = norm
    if payload.tiny_ai_mode is not None:
        norm = payload.tiny_ai_mode.strip().lower()
        if norm not in TINY_AI_MODES:
            raise ValueError(
                f"tiny_ai_mode must be one of {sorted(TINY_AI_MODES)}, got {payload.tiny_ai_mode!r}."
            )
        validated["tiny_ai_mode"] = norm
    if payload.whisper_model is not None:
        clean = payload.whisper_model.strip()
        if not clean:
            raise ValueError("whisper_model must not be empty.")
        validated["whisper_model"] = clean
    if payload.tiny_ai_model is not None:
        clean = payload.tiny_ai_model.strip()
        if not clean:
            raise ValueError("tiny_ai_model must not be empty.")
        validated["tiny_ai_model"] = clean
    if payload.live_type_enabled is not None:
        validated["live_type_enabled"] = bool(payload.live_type_enabled)
    if payload.live_type_allow_unverified_apps is not None:
        validated["live_type_allow_unverified_apps"] = bool(
            payload.live_type_allow_unverified_apps
        )
    if payload.stt_backend is not None:
        norm_backend = payload.stt_backend.strip().lower()
        if norm_backend not in VALID_STT_BACKENDS:
            raise ValueError(
                f"stt_backend must be one of {sorted(VALID_STT_BACKENDS)}, got {payload.stt_backend!r}."
            )
        validated["stt_backend"] = norm_backend
    if payload.streaming_vad_enabled is not None:
        validated["streaming_vad_enabled"] = bool(payload.streaming_vad_enabled)
    if payload.streaming_pause_ms is not None:
        if not (300 <= int(payload.streaming_pause_ms) <= 2500):
            raise ValueError("streaming_pause_ms must be between 300 and 2500.")
        validated["streaming_pause_ms"] = int(payload.streaming_pause_ms)
    if payload.streaming_preview_interval_ms is not None:
        if not (400 <= int(payload.streaming_preview_interval_ms) <= 5000):
            raise ValueError(
                "streaming_preview_interval_ms must be between 400 and 5000."
            )
        validated["streaming_preview_interval_ms"] = int(
            payload.streaming_preview_interval_ms
        )
    if payload.inline_voice_punctuation is not None:
        validated["inline_voice_punctuation"] = bool(payload.inline_voice_punctuation)
    if payload.append_trailing_space is not None:
        validated["append_trailing_space"] = bool(payload.append_trailing_space)
    if payload.audio_input_device is not None:
        validated["audio_input_device"] = payload.audio_input_device.strip()
    if payload.whisper_initial_prompt is not None:
        validated["whisper_initial_prompt"] = payload.whisper_initial_prompt.strip()
    if payload.agent_ai_fallback is not None:
        validated["agent_ai_fallback"] = bool(payload.agent_ai_fallback)
    if payload.audio_duck_mode is not None:
        norm_duck = payload.audio_duck_mode.strip().lower()
        if norm_duck not in AUDIO_DUCK_MODES:
            raise ValueError(
                f"audio_duck_mode must be one of {sorted(AUDIO_DUCK_MODES)}, got {payload.audio_duck_mode!r}."
            )
        validated["audio_duck_mode"] = norm_duck
    if payload.audio_duck_exclude_headphones is not None:
        validated["audio_duck_exclude_headphones"] = bool(payload.audio_duck_exclude_headphones)
    if payload.eval_logging_enabled is not None:
        validated["eval_logging_enabled"] = bool(payload.eval_logging_enabled)
    if payload.startup_enabled is not None:
        validated["startup_enabled"] = bool(payload.startup_enabled)
    return validated


def create_service_app(
    *,
    controller: DesktopCompanionController,
    service_token: str,
    event_hub: ServiceEventHub | None = None,
    is_lan_running: Callable[[], bool] | None = None,
    get_lan_port: Callable[[], int] | None = None,
    on_toggle_lan: Callable[[bool], bool] | None = None,
    on_rotate_token: Callable[[str], None] | None = None,
    config_path: Path | None = None,
    log_path: Path | None = None,
    stats_export_path: Path | None = None,
    heartbeat_interval_s: float = SSE_HEARTBEAT_INTERVAL_S,
    startup_get_fn: Callable[[], bool] = is_startup_enabled,
    startup_set_fn: Callable[[bool], bool] = set_startup_enabled,
    list_audio_devices_fn: Callable[[], list[tuple[int, str]]] = list_input_devices,
    get_bt_mac_fn: Callable[[], str] = get_local_bluetooth_mac,
    get_lan_ip_fn: Callable[[], str] = get_local_lan_ip,
    get_pc_name_fn: Callable[[], str] = get_pc_display_name,
    open_path_fn: Callable[[Path], bool] | None = None,
    on_ready: Callable[[], None] | None = None,
) -> FastAPI:
    """Create the configured FastAPI local service application."""
    if not isinstance(service_token, str) or not service_token.strip():
        raise ValueError("service_token must be a non-empty string.")
    expected_token_bytes = service_token.strip().encode("utf-8")

    started_at = time.monotonic()
    hub = event_hub if event_hub is not None else ServiceEventHub()
    hub.attach_controller(controller)

    resolved_config_path = (
        Path(config_path)
        if config_path is not None
        else (
            controller.config_path
            if controller.config_path is not None
            else default_config_path()
        )
    )
    resolved_log_path = Path(log_path) if log_path is not None else default_log_path()
    resolved_csv_path = (
        Path(stats_export_path)
        if stats_export_path is not None
        else Path.home() / ".pockethid" / DEFAULT_STATS_CSV_NAME
    )

    def _lan_running() -> bool:
        return bool(is_lan_running()) if is_lan_running is not None else False

    def _lan_port() -> int:
        if get_lan_port is not None:
            return int(get_lan_port())
        return int(controller.config.lan_port)

    def _build_pairing_payload(mode: str = "android") -> dict[str, Any]:
        norm_mode = mode.strip().lower() if isinstance(mode, str) else "android"
        if norm_mode not in _VALID_PAIRING_MODES:
            raise ValueError("mode must be 'android' or 'iphone'.")

        pc_name = get_pc_name_fn()
        bt_mac = get_bt_mac_fn()
        lan_ip = get_lan_ip_fn()
        lan_port = _lan_port()
        lan_active = _lan_running()
        lan_token = controller.config.ensure_lan_token()

        if norm_mode == "iphone":
            uri = (
                build_iphone_pwa_url(
                    lan_ip=lan_ip,
                    lan_port=lan_port,
                    lan_token=lan_token,
                )
                if lan_active
                else ""
            )
            hint = _IPHONE_PAIRING_HINT if uri else _IPHONE_LAN_OFF_HINT
        else:
            uri = build_pairing_uri(
                pc_name=pc_name,
                bt_mac=bt_mac,
                lan_ip=lan_ip if lan_active else "",
                lan_port=lan_port,
                lan_token=lan_token if lan_active else "",
            )
            hint = _ANDROID_PAIRING_HINT

        qr_b64 = render_qr_png_base64(uri, target_px=QR_TARGET_PX) if uri else ""
        return {
            "mode": norm_mode,
            "pc_name": pc_name,
            "bt_mac": bt_mac,
            "lan_ip": lan_ip,
            "lan_port": lan_port,
            "lan_running": lan_active,
            "lan_token": lan_token,
            "uri": uri,
            "qr_png_base64": qr_b64,
            "hint": hint,
        }

    def _build_config_snapshot() -> dict[str, Any]:
        cfg = controller.config.to_safe_dict()
        cfg["startup_enabled"] = bool(startup_get_fn())
        return cfg

    def _build_full_state() -> dict[str, Any]:
        lan_active = _lan_running()
        lan_ip = get_lan_ip_fn()
        lan_port = _lan_port()
        devices = [name for _idx, name in list_audio_devices_fn()]
        return {
            "status": controller.get_status(),
            "config": _build_config_snapshot(),
            "lan": {
                "running": lan_active,
                "ip": lan_ip,
                "port": lan_port,
                "enabled": bool(controller.config.lan_enabled),
                "discovery_port": int(controller.config.discovery_port),
            },
            "pairing": _build_pairing_payload("android"),
            "stats": controller.get_usage_summary(),
            "glossary": controller.get_glossary_state(),
            "history": controller.get_recent_transcripts(),
            "log_path": str(resolved_log_path),
            "log_dir": str(resolved_log_path.parent),
            "audio_devices": devices,
            "models": {
                "whisper": list(RECOMMENDED_WHISPER_MODELS),
                "tiny_ai": list(RECOMMENDED_TINY_AI_MODELS),
            },
        }

    def _open_target(target: Path, *, is_dir: bool) -> JSONResponse:
        try:
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    target.write_text("", encoding="utf-8")
            opener = open_path_fn if open_path_fn is not None else _default_open_path
            opened = bool(opener(target))
            if not opened:
                return JSONResponse(
                    {"ok": False, "error": "os.startfile is unavailable on this platform"},
                    status_code=200,
                )
            return JSONResponse({"ok": True}, status_code=200)
        except Exception as exc:
            logger.exception("Failed to open path: %s", target)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=200)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if on_ready is not None:
            on_ready()
        try:
            yield
        finally:
            hub.shutdown()
            hub.detach_controller(controller)

    app = FastAPI(
        title="PocketHID Desktop Local Service",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.state.event_hub = hub
    app.state.controller = controller

    @app.exception_handler(RequestValidationError)
    async def _validation_exc_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            {"ok": False, "error": str(exc.errors() or exc)},
            status_code=400,
        )

    @app.exception_handler(ValueError)
    async def _value_exc_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    @app.exception_handler(Exception)
    async def _generic_exc_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled service API error")
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    # Registered BEFORE CORSMiddleware so CORS stays outermost and decorates
    # both OPTIONS preflights and 401/error responses cleanly.
    @app.middleware("http")
    async def _require_service_token(request: Request, call_next: Any) -> Any:
        path = request.url.path
        if request.method != "OPTIONS" and (path == "/api" or path.startswith("/api/")):
            provided = request.headers.get(SERVICE_TOKEN_HEADER, "")
            if not hmac.compare_digest(provided.encode("utf-8"), expected_token_bytes):
                return JSONResponse(
                    {"ok": False, "error": "unauthorized"},
                    status_code=401,
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(ALLOWED_CORS_ORIGINS),
        allow_origin_regex=ALLOWED_CORS_ORIGIN_REGEX,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=[SERVICE_TOKEN_HEADER, "Content-Type", "Accept"],
        expose_headers=["Content-Type"],
    )

    @app.get("/api/health")
    async def get_health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "service_pid": os.getpid(),
            "uptime_s": round(max(0.0, time.monotonic() - started_at), 2),
        }

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return _build_full_state()

    @app.get("/api/pairing")
    async def get_pairing(mode: str = Query(default="android")) -> dict[str, Any]:
        return _build_pairing_payload(mode)

    @app.post("/api/pairing/rotate-token")
    async def rotate_pairing_token(
        mode: str = Query(default="android"),
    ) -> dict[str, Any]:
        norm_mode = mode.strip().lower() if isinstance(mode, str) else "android"
        if norm_mode not in _VALID_PAIRING_MODES:
            raise ValueError("mode must be 'android' or 'iphone'.")

        new_token = generate_lan_token()
        controller.config.lan_token = new_token
        save_config(controller.config, config_path=resolved_config_path)
        if on_rotate_token is not None:
            on_rotate_token(new_token)

        payload = _build_pairing_payload(norm_mode)
        hub.publish("status_snapshot", controller.get_status())
        return {"ok": True, **payload}

    @app.post("/api/lan")
    async def toggle_lan(body: LanToggleRequest) -> dict[str, Any]:
        if on_toggle_lan is not None:
            running = bool(on_toggle_lan(bool(body.enabled)))
        else:
            controller.config.set_lan_enabled(bool(body.enabled))
            save_config(controller.config, config_path=resolved_config_path)
            running = _lan_running()
        hub.publish("status_snapshot", controller.get_status())
        return {
            "ok": True,
            "lan_running": running,
            "lan_ip": get_lan_ip_fn(),
            "lan_port": _lan_port(),
        }

    @app.post("/api/action/toggle-record")
    async def action_toggle_record() -> dict[str, Any]:
        state = controller.toggle_recording()
        return {"ok": True, "state": state}

    @app.post("/api/action/toggle-agent")
    async def action_toggle_agent() -> dict[str, Any]:
        state = controller.toggle_agent_recording()
        return {"ok": True, "state": state}

    @app.post("/api/action/cancel")
    async def action_cancel() -> dict[str, Any]:
        state = controller.cancel_recording()
        return {"ok": True, "state": state}

    @app.post("/api/action/switch-source")
    async def action_switch_source() -> dict[str, Any]:
        mic_source = controller.cycle_quick_mic_source()
        return {
            "ok": True,
            "mic_source": mic_source,
            "active_source": controller.resolve_active_source(),
        }

    @app.post("/api/action/confirm-agent")
    async def action_confirm_agent(request: Request) -> JSONResponse:
        plan_id = ""
        source = ""
        try:
            raw_body = await request.body()
            if not raw_body:
                return JSONResponse(
                    {"ok": False, "action": "agent_confirm_rejected", "reason": "missing_plan_id"},
                    status_code=400,
                )
            parsed = json.loads(raw_body.decode("utf-8"))
            if isinstance(parsed, dict):
                raw_pid = parsed.get("plan_id")
                plan_id = str(raw_pid).strip() if raw_pid is not None else ""
                raw_src = parsed.get("source")
                source = str(raw_src).strip().lower() if raw_src is not None else ""
        except Exception:
            return JSONResponse(
                {"ok": False, "action": "agent_confirm_rejected", "reason": "invalid_payload"},
                status_code=400,
            )
        if not plan_id:
            return JSONResponse(
                {"ok": False, "action": "agent_confirm_rejected", "reason": "missing_plan_id"},
                status_code=400,
            )
        if not source:
            return JSONResponse(
                {"ok": False, "action": "agent_confirm_rejected", "reason": "missing_source"},
                status_code=400,
            )
        res = controller.confirm_pending_agent_action(plan_id=plan_id, source=source)
        return JSONResponse({"ok": True, **res})

    @app.post("/api/action/dismiss-agent")
    async def action_dismiss_agent() -> dict[str, Any]:
        dismissed = controller.dismiss_pending_agent_action()
        return {"ok": True, "dismissed": bool(dismissed)}

    @app.post("/api/action/unload-ai")
    async def action_unload_ai() -> dict[str, Any]:
        unloaded = controller.unload_ai_models()
        return {
            "ok": True,
            "unloaded": unloaded,
            "stats": controller.get_usage_summary(),
        }

    @app.post("/api/action/detach-pill")
    async def action_detach_pill(request: Request) -> dict[str, Any]:
        detached: bool | None = None
        try:
            raw_body = await request.body()
            if raw_body:
                parsed = json.loads(raw_body.decode("utf-8"))
                if isinstance(parsed, dict) and isinstance(parsed.get("detached"), bool):
                    detached = parsed["detached"]
        except Exception:
            pass
        target = (not controller.is_pill_detached) if detached is None else detached
        res = controller.set_pill_detached(target)
        return {"ok": True, **res}

    @app.post("/api/action/clear-detached-buffer")
    async def action_clear_detached_buffer() -> dict[str, Any]:
        controller.clear_detached_buffer()
        return {"ok": True, "detached_count": 0, "detached_buffer": ""}

    @app.post("/api/settings")
    async def update_settings(body: SettingsUpdateRequest) -> dict[str, Any]:
        validated = _validate_settings_payload(body)

        persist_needed = False
        if "mic_source" in validated:
            controller.set_mic_source(validated["mic_source"], persist=False)
            persist_needed = True
        if "language" in validated:
            controller.set_language(validated["language"], persist=False)
            persist_needed = True
        if "live_type_enabled" in validated:
            controller.set_live_type_enabled(validated["live_type_enabled"], persist=False)
            persist_needed = True
        if "live_type_allow_unverified_apps" in validated:
            controller.set_live_type_allow_unverified_apps(
                validated["live_type_allow_unverified_apps"], persist=False
            )
            persist_needed = True
        if "stt_backend" in validated:
            controller.set_stt_backend(validated["stt_backend"], persist=False)
            persist_needed = True
        if any(
            k in validated
            for k in (
                "streaming_vad_enabled",
                "streaming_pause_ms",
                "streaming_preview_interval_ms",
            )
        ):
            controller.set_streaming_vad_options(
                enabled=validated.get("streaming_vad_enabled"),
                pause_ms=validated.get("streaming_pause_ms"),
                preview_interval_ms=validated.get("streaming_preview_interval_ms"),
                persist=False,
            )
            persist_needed = True
        if "inline_voice_punctuation" in validated:
            controller.set_inline_voice_punctuation(
                validated["inline_voice_punctuation"], persist=False
            )
            persist_needed = True
        if "append_trailing_space" in validated:
            controller.set_append_trailing_space(
                validated["append_trailing_space"], persist=False
            )
            persist_needed = True
        if "whisper_model" in validated:
            controller.set_whisper_model(validated["whisper_model"], persist=False)
            persist_needed = True
        if "audio_input_device" in validated:
            controller.set_audio_device(validated["audio_input_device"], persist=False)
            persist_needed = True
        if "whisper_initial_prompt" in validated:
            controller.set_whisper_initial_prompt(
                validated["whisper_initial_prompt"], persist=False
            )
            persist_needed = True
        if "tiny_ai_mode" in validated:
            controller.set_tiny_ai_mode(validated["tiny_ai_mode"], persist=False)
            persist_needed = True
        if "tiny_ai_model" in validated:
            controller.set_tiny_ai_model(validated["tiny_ai_model"], persist=False)
            persist_needed = True
        if "agent_ai_fallback" in validated:
            controller.set_agent_ai_fallback(validated["agent_ai_fallback"], persist=False)
            persist_needed = True
        if "audio_duck_mode" in validated:
            controller.set_audio_duck_mode(validated["audio_duck_mode"], persist=False)
            persist_needed = True
        if "audio_duck_exclude_headphones" in validated:
            controller.set_audio_duck_exclude_headphones(
                validated["audio_duck_exclude_headphones"], persist=False
            )
            persist_needed = True
        if "eval_logging_enabled" in validated:
            controller.set_eval_logging_enabled(
                validated["eval_logging_enabled"], persist=False
            )
            persist_needed = True

        if persist_needed:
            save_config(controller.config, config_path=resolved_config_path)

        if "startup_enabled" in validated:
            startup_set_fn(validated["startup_enabled"])

        current_startup = bool(startup_get_fn())
        cfg_dict = controller.config.to_safe_dict()
        cfg_dict["startup_enabled"] = current_startup
        return {
            "ok": True,
            "config": cfg_dict,
            "startup_enabled": current_startup,
        }

    @app.get("/api/audio-devices")
    async def get_audio_devices() -> dict[str, Any]:
        devices = [name for _idx, name in list_audio_devices_fn()]
        return {"ok": True, "devices": devices}

    @app.get("/api/glossary")
    async def get_glossary() -> dict[str, Any]:
        return {"ok": True, **controller.get_glossary_state()}

    @app.post("/api/glossary")
    async def update_glossary(body: GlossaryUpdateRequest) -> dict[str, Any]:
        controller.set_glossary_settings(
            glossary_enabled=body.glossary_enabled,
            domain_context_enabled=body.domain_context_enabled,
            enabled_glossary_packs=body.enabled_glossary_packs,
            custom_glossary_packs=body.custom_glossary_packs,
            user_keywords=body.user_keywords,
            user_aliases=body.user_aliases,
            persist=True,
            push_remote=True,
        )
        return {"ok": True, **controller.get_glossary_state()}

    @app.post("/api/glossary/restore-defaults")
    async def restore_glossary_defaults() -> dict[str, Any]:
        return {
            "ok": True,
            "user_keywords": list(DEFAULT_USER_KEYWORDS),
            "user_aliases": dict(DEFAULT_USER_ALIASES),
        }

    @app.get("/api/history")
    async def get_history() -> dict[str, Any]:
        return {"ok": True, "items": controller.get_recent_transcripts()}

    @app.delete("/api/history")
    async def delete_history() -> dict[str, Any]:
        controller.clear_recent_transcripts()
        return {"ok": True}

    @app.get("/api/eval-traces")
    async def get_eval_traces(
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        return {
            "ok": True,
            "enabled": bool(controller.config.eval_logging_enabled),
            "items": controller.list_eval_traces(limit=limit),
        }

    @app.post("/api/eval-traces/{trace_id}/feedback")
    async def post_eval_feedback(
        trace_id: str, body: EvalFeedbackRequest
    ) -> JSONResponse:
        if not controller.config.eval_logging_enabled:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "Chế độ ghi đối chiếu đang tắt. Hãy bật để lưu đánh giá.",
                },
                status_code=409,
            )
        updated = controller.submit_eval_feedback(
            trace_id,
            user_status=body.user_status,
            user_edited=body.user_edited,
            feedback_reason=body.feedback_reason,
        )
        if not updated:
            return JSONResponse(
                {"ok": False, "error": "Không tìm thấy bản ghi đối chiếu."},
                status_code=404,
            )
        return JSONResponse(
            {
                "ok": True,
                "trace_id": trace_id,
                "user_status": body.user_status.strip().lower(),
                "feedback_reason": body.feedback_reason.strip(),
            }
        )

    @app.delete("/api/eval-traces")
    async def delete_eval_traces() -> dict[str, Any]:
        controller.clear_eval_traces()
        return {"ok": True}

    @app.get("/api/stats")
    async def get_stats() -> dict[str, Any]:
        return controller.get_usage_summary()

    @app.post("/api/stats/export-csv")
    async def export_stats_csv() -> dict[str, Any]:
        out = controller.usage_stats.export_csv(resolved_csv_path)
        return {"ok": True, "path": str(out)}

    @app.post("/api/stats/reset")
    async def reset_stats() -> dict[str, Any]:
        controller.usage_stats.reset()
        return {"ok": True, "stats": controller.get_usage_summary()}

    @app.post("/api/system/open-log")
    async def open_log() -> JSONResponse:
        return _open_target(resolved_log_path, is_dir=False)

    @app.post("/api/system/open-log-dir")
    async def open_log_dir() -> JSONResponse:
        return _open_target(resolved_log_path.parent, is_dir=True)

    @app.get("/api/events")
    async def stream_events(
        request: Request,
        from_seq: int = Query(default=0, alias="from", ge=0),
    ) -> StreamingResponse:
        interval = max(0.05, float(heartbeat_interval_s))

        async def _event_generator() -> AsyncIterator[str]:
            loop = asyncio.get_running_loop()
            wake_event = asyncio.Event()
            cursor = max(0, int(from_seq))
            hub.register_subscriber(loop, wake_event)
            try:
                if cursor == 0:
                    yield format_sse_frame(
                        0,
                        "status_snapshot",
                        controller.get_status(),
                    )

                while not hub.closed:
                    if await request.is_disconnected():
                        break

                    wake_event.clear()
                    pending = hub.get_events_since(cursor)
                    if pending:
                        for seq, ev_type, ev_data in pending:
                            cursor = seq
                            yield format_sse_frame(seq, ev_type, ev_data)
                        continue

                    if hub.closed:
                        break

                    try:
                        await asyncio.wait_for(wake_event.wait(), timeout=interval)
                    except asyncio.TimeoutError:
                        if hub.closed or await request.is_disconnected():
                            break
                        yield format_sse_frame(
                            cursor,
                            "heartbeat",
                            {"ts": int(time.time()), "seq": cursor},
                        )
            except asyncio.CancelledError:
                return
            finally:
                hub.unregister_subscriber(loop, wake_event)

        return StreamingResponse(
            _event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app
