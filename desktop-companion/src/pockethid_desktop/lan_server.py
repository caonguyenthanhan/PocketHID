"""Token-authenticated local HTTP/JSON LAN bridge and UDP LAN discovery responder.

Allows PocketHID Android over local Wi-Fi to:
1. Discover this PC's LAN IP & HTTP port via UDP ``POCKETHID_DISCOVER_V1`` on
   port 8766 (NEVER broadcasts the shared authentication token).
2. Arm the Android phone microphone for one-hand PC-triggered dictation via
   ``/phone/register``, ``/phone/unregister``, ``/phone/poll``, and ``/phone/status``.
3. Trigger PC microphone recording remotely (``/trigger/toggle``, ``/trigger/start``,
   ``/trigger/stop``).
4. Inject Vietnamese Unicode text / voice commands captured on the Android phone
   directly into the focused Windows window (``/inject/text``, ``/inject/command``).

Every HTTP endpoint requires a matching ``X-PocketHID-Token`` header validated using
constant-time comparison (``hmac.compare_digest``).
"""

from __future__ import annotations

import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import socket
import threading
from typing import Any, Protocol, runtime_checkable
from urllib.parse import parse_qs, urlsplit

from pockethid_desktop import __version__
from pockethid_desktop.config import DEFAULT_DISCOVERY_PORT
from pockethid_desktop.iphone_pwa import (
    render_iphone_pwa_html,
    render_pwa_icon_png,
    render_pwa_manifest,
    render_pwa_service_worker,
)

logger = logging.getLogger(__name__)

TOKEN_HEADER: str = "X-PocketHID-Token"
MAX_BODY_BYTES: int = 16_384
DISCOVERY_PROBE_MESSAGE: bytes = b"POCKETHID_DISCOVER_V1"
DEFAULT_POLL_TIMEOUT_SECONDS: float = 20.0
MIN_POLL_TIMEOUT_SECONDS: float = 1.0
MAX_POLL_TIMEOUT_SECONDS: float = 25.0


@runtime_checkable
class LanBridgeTarget(Protocol):
    """Controller interface exposed over the local LAN HTTP bridge."""

    def get_status(self) -> dict[str, Any]:
        """Return current companion status metadata."""
        ...

    def toggle_recording(self) -> str:
        """Toggle recording and return the resulting state string."""
        ...

    def start_recording(self) -> str:
        """Start PC microphone recording if idle and return the resulting state string."""
        ...

    def stop_recording(self) -> str:
        """Stop active microphone recording and trigger async transcription."""
        ...

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        """Inject remote Unicode text or interpret voice command on the PC."""
        ...

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        """Execute a named voice command on the PC."""
        ...

    def register_phone(self, device_name: str = "Android Phone") -> dict[str, Any]:
        """Register an armed Android phone mic session."""
        ...

    def unregister_phone(self, *, transport: str | None = None) -> Any:
        """Disconnect the armed Android phone mic session."""
        ...

    def poll_phone_command(self, timeout_s: float = 20.0) -> dict[str, Any]:
        """Long-poll for the next PC->Phone voice command."""
        ...

    def update_phone_status(
        self,
        state: str,
        partial_text: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        """Update live Android phone recognition status on the PC UI."""
        ...


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class DesktopLanServer:
    """Thread-safe local HTTP/JSON bridge server running on a daemon thread."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        token: str,
        target: LanBridgeTarget,
        max_body_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        """Configure the local LAN HTTP server.

        Args:
            host: IP address or hostname to bind (e.g. ``"0.0.0.0"`` or ``"127.0.0.1"``).
            port: TCP port (``1024..65535``, or ``0`` for an OS-assigned ephemeral port).
            token: Non-empty shared secret verified via ``X-PocketHID-Token``.
            target: Companion controller handling health/trigger/inject/phone calls.
            max_body_bytes: Maximum allowed HTTP request body size in bytes.

        Raises:
            ValueError: If ``host`` or ``token`` is empty or ``port`` is invalid.
        """
        if not host or not host.strip():
            raise ValueError("host must not be empty.")
        if not token or not token.strip():
            raise ValueError("token must not be empty; refusing unauthenticated server.")
        if isinstance(port, bool) or not isinstance(port, int):
            raise ValueError("port must be an integer.")
        if port != 0 and not (1024 <= port <= 65535):
            raise ValueError(f"port must be 0 or in 1024..65535, got {port}.")
        if max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be positive.")

        self._host = host.strip()
        self._requested_port = port
        self._token_bytes = token.strip().encode("utf-8")
        self._token_lock = threading.Lock()
        self._target = target
        self._max_body_bytes = max_body_bytes

        self._lock = threading.Lock()
        self._httpd: _ReusableThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def token(self) -> str:
        """Return the currently accepted authentication token."""
        with self._token_lock:
            return self._token_bytes.decode("utf-8")

    def _get_token_bytes(self) -> bytes:
        with self._token_lock:
            return self._token_bytes

    def update_token(self, new_token: str) -> None:
        """Atomically rotate the accepted ``X-PocketHID-Token`` without restarting.

        Args:
            new_token: New non-empty authentication token string.

        Raises:
            ValueError: If ``new_token`` is empty or not a string.
        """
        if not isinstance(new_token, str) or not new_token.strip():
            raise ValueError(
                "new_token must not be empty; refusing unauthenticated server."
            )
        encoded = new_token.strip().encode("utf-8")
        with self._token_lock:
            self._token_bytes = encoded
        logger.info("Rotated PocketHID LAN bridge authentication token live.")

    @property
    def host(self) -> str:
        """Return configured bind host."""
        return self._host

    @property
    def port(self) -> int:
        """Return actual bound TCP port (or requested port before start)."""
        with self._lock:
            if self._httpd is not None:
                return int(self._httpd.server_address[1])
            return self._requested_port

    @property
    def is_running(self) -> bool:
        """Return True while the HTTP server thread is active."""
        with self._lock:
            return self._httpd is not None

    def _build_handler_class(self) -> type[BaseHTTPRequestHandler]:
        get_token_bytes = self._get_token_bytes
        target = self._target
        max_body_bytes = self._max_body_bytes

        class _LanRequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                logger.debug("LAN HTTP %s - " + format, self.address_string(), *args)

            def _send_bytes(
                self,
                status: HTTPStatus,
                raw: bytes,
                *,
                content_type: str,
                cache_control: str = "no-store",
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                try:
                    self.send_response(int(status))
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", cache_control)
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    if extra_headers:
                        for k, v in extra_headers.items():
                            self.send_header(k, v)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    logger.debug("Client disconnected before receiving LAN asset response.")

            def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(int(status))
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    logger.debug("Client disconnected before receiving LAN response.")

            def _drain_small_request_body(self) -> None:
                raw_len = self.headers.get("Content-Length")
                if not raw_len:
                    return
                try:
                    length = int(raw_len)
                except ValueError:
                    return
                if 0 < length <= 4096:
                    try:
                        self.rfile.read(length)
                    except OSError:
                        pass

            def _authenticate(self) -> bool:
                provided = self.headers.get(TOKEN_HEADER)
                if not provided or not hmac.compare_digest(
                    provided.strip().encode("utf-8"), get_token_bytes()
                ):
                    self._drain_small_request_body()
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"ok": False, "error": "unauthorized"},
                    )
                    return False
                return True

            def _read_json_body(
                self, *, required: bool
            ) -> tuple[bool, dict[str, Any] | None]:
                if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                    self._send_json(
                        HTTPStatus.LENGTH_REQUIRED,
                        {"ok": False, "error": "content_length_required"},
                    )
                    return False, None

                raw_length = self.headers.get("Content-Length")
                if raw_length is None or raw_length.strip() == "":
                    if required:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "missing_body"},
                        )
                        return False, None
                    return True, {}

                try:
                    length = int(raw_length.strip())
                except ValueError:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": "invalid_content_length"},
                    )
                    return False, None

                if length < 0:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": "invalid_content_length"},
                    )
                    return False, None

                if length > max_body_bytes:
                    # Drain a bounded chunk so Windows TCP loopback doesn't emit RST (WinError 10053)
                    # before the client reads the HTTP 413 JSON response.
                    drain_left = min(length, 65536)
                    try:
                        while drain_left > 0:
                            chunk = self.rfile.read(min(drain_left, 8192))
                            if not chunk:
                                break
                            drain_left -= len(chunk)
                    except OSError:
                        pass
                    self.close_connection = True
                    self._send_json(
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                        {
                            "ok": False,
                            "error": "payload_too_large",
                            "max_bytes": max_body_bytes,
                        },
                    )
                    return False, None

                if length == 0:
                    if required:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "missing_body"},
                        )
                        return False, None
                    return True, {}

                body_bytes = self.rfile.read(length)
                try:
                    decoded = json.loads(body_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": "invalid_json"},
                    )
                    return False, None

                if not isinstance(decoded, dict):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": "json_object_required"},
                    )
                    return False, None

                return True, decoded

            def _normalized_path(self) -> str:
                raw_path = urlsplit(self.path).path
                stripped = raw_path.rstrip("/")
                return stripped or "/"

            def do_GET(self) -> None:  # noqa: N802
                parsed_url = urlsplit(self.path)
                route = parsed_url.path.rstrip("/") or "/"

                # Unauthenticated static read-only iPhone Safari PWA shell assets
                # (zero secrets, zero user data — all API calls strictly require token).
                if route == "/":
                    self.send_response(int(HTTPStatus.FOUND))
                    self.send_header("Location", "/iphone")
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return

                if route == "/iphone":
                    pc_label = socket.gethostname() or "PocketHID PC"
                    html_bytes = render_iphone_pwa_html(
                        pc_name=pc_label, version=__version__
                    )
                    self._send_bytes(
                        HTTPStatus.OK,
                        html_bytes,
                        content_type="text/html; charset=utf-8",
                        cache_control="no-store",
                        extra_headers={
                            "X-Frame-Options": "DENY",
                            "Content-Security-Policy": (
                                "default-src 'self'; "
                                "script-src 'self' 'unsafe-inline'; "
                                "style-src 'self' 'unsafe-inline'; "
                                "img-src 'self' data:; "
                                "connect-src 'self'"
                            ),
                        },
                    )
                    return

                if route == "/iphone/manifest.webmanifest":
                    self._send_bytes(
                        HTTPStatus.OK,
                        render_pwa_manifest(),
                        content_type="application/manifest+json; charset=utf-8",
                        cache_control="no-cache",
                    )
                    return

                if route == "/iphone/sw.js":
                    self._send_bytes(
                        HTTPStatus.OK,
                        render_pwa_service_worker(),
                        content_type="application/javascript; charset=utf-8",
                        cache_control="no-cache",
                    )
                    return

                if route == "/iphone/icon-192.png":
                    self._send_bytes(
                        HTTPStatus.OK,
                        render_pwa_icon_png(192),
                        content_type="image/png",
                        cache_control="public, max-age=86400",
                    )
                    return

                if route == "/iphone/icon-512.png":
                    self._send_bytes(
                        HTTPStatus.OK,
                        render_pwa_icon_png(512),
                        content_type="image/png",
                        cache_control="public, max-age=86400",
                    )
                    return

                if not self._authenticate():
                    return

                if route == "/health":
                    status_info = target.get_status()
                    self._send_json(HTTPStatus.OK, {"ok": True, **status_info})
                    return

                if route == "/stats":
                    stats_fn = getattr(target, "get_usage_summary", None)
                    if callable(stats_fn):
                        self._send_json(HTTPStatus.OK, {"ok": True, **stats_fn()})
                    else:
                        self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if route == "/glossary":
                    glossary_fn = getattr(target, "get_glossary_sync_payload", None)
                    if not callable(glossary_fn):
                        self._send_json(
                            HTTPStatus.NOT_IMPLEMENTED,
                            {"ok": False, "error": "glossary_unsupported"},
                        )
                        return
                    payload = glossary_fn()
                    self._send_json(HTTPStatus.OK, {"ok": True, **payload})
                    return

                if route == "/phone/poll":
                    query = parse_qs(parsed_url.query)
                    timeout_s = DEFAULT_POLL_TIMEOUT_SECONDS
                    if "timeout" in query and query["timeout"]:
                        raw_timeout = query["timeout"][0].strip()
                        try:
                            parsed_timeout = float(raw_timeout)
                        except ValueError:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "invalid_timeout"},
                            )
                            return
                        if not math.isfinite(parsed_timeout):
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "invalid_timeout"},
                            )
                            return
                        timeout_s = max(
                            MIN_POLL_TIMEOUT_SECONDS,
                            min(MAX_POLL_TIMEOUT_SECONDS, parsed_timeout),
                        )

                    result = target.poll_phone_command(timeout_s=timeout_s)
                    is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                        "stale_ignored",
                        "command_skipped",
                        "agent_skipped",
                        "deferred_recording_active",
                    )
                    payload = dict(result)
                    payload["ok"] = is_ok
                    self._send_json(HTTPStatus.OK, payload)
                    return

                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"ok": False, "error": "not_found"},
                )

            def do_POST(self) -> None:  # noqa: N802
                if not self._authenticate():
                    return

                route = self._normalized_path()
                if route == "/trigger/toggle":
                    ok, _body = self._read_json_body(required=False)
                    if not ok:
                        return
                    state = target.toggle_recording()
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": state})
                    return

                if route == "/trigger/start":
                    ok, _body = self._read_json_body(required=False)
                    if not ok:
                        return
                    state = target.start_recording()
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": state})
                    return

                if route == "/trigger/stop":
                    ok, _body = self._read_json_body(required=False)
                    if not ok:
                        return
                    state = target.stop_recording()
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": state})
                    return

                if route == "/phone/register":
                    ok, body = self._read_json_body(required=False)
                    if not ok or body is None:
                        return
                    device_name = body.get("device_name", "Android Phone")
                    if not isinstance(device_name, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_device_name_must_be_string"},
                        )
                        return
                    result = target.register_phone(device_name=device_name)
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
                    return

                if route == "/phone/unregister":
                    ok, _body = self._read_json_body(required=False)
                    if not ok:
                        return
                    target.unregister_phone(transport="lan")
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if route == "/phone/telemetry":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    tel_fn = getattr(target, "update_phone_telemetry", None)
                    if callable(tel_fn):
                        try:
                            snap = tel_fn(body)
                            self._send_json(HTTPStatus.OK, {"ok": True, "telemetry": snap})
                            return
                        except Exception as exc:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": str(exc)},
                            )
                            return
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if route == "/phone/status":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    state = body.get("state")
                    partial_text = body.get("partial_text", "")
                    error = body.get("error", "")
                    if not isinstance(state, str) or not state.strip():
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_state_must_be_string"},
                        )
                        return
                    if not isinstance(partial_text, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_partial_text_must_be_string"},
                        )
                        return
                    if not isinstance(error, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_error_must_be_string"},
                        )
                        return
                    source = body.get("source", "")
                    if not isinstance(source, str):
                        source = ""
                    raw_sid = body.get("session_id")
                    session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                    try:
                        try:
                            result = target.update_phone_status(
                                state=state,
                                partial_text=partial_text,
                                error=error,
                                source=source,
                                session_id=session_id,
                            )
                        except TypeError:
                            result = target.update_phone_status(
                                state=state,
                                partial_text=partial_text,
                                error=error,
                            )
                    except ValueError as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "ok": False,
                                "error": "invalid_phone_state",
                                "detail": str(exc),
                            },
                        )
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
                    return

                if route == "/inject/text":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    text = body.get("text")
                    auto_commands = body.get("auto_commands", True)
                    if not isinstance(text, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_text_must_be_string"},
                        )
                        return
                    if not isinstance(auto_commands, bool):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "ok": False,
                                "error": "field_auto_commands_must_be_boolean",
                            },
                        )
                        return
                    raw_sid = body.get("session_id")
                    session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                    raw_manual = body.get("manual", False)
                    if not isinstance(raw_manual, bool):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_manual_must_be_boolean"},
                        )
                        return
                    try:
                        try:
                            result = target.inject_remote_text(
                                text=text,
                                auto_commands=auto_commands,
                                session_id=session_id or None,
                                manual=raw_manual,
                            )
                        except TypeError:
                            result = target.inject_remote_text(
                                text=text, auto_commands=auto_commands
                            )
                    except Exception as exc:
                        logger.exception("Failed to inject remote text")
                        self._send_json(
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                            {"ok": False, "error": "inject_failed", "detail": str(exc)},
                        )
                        return
                    is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                        "stale_ignored",
                        "command_skipped",
                        "agent_skipped",
                        "deferred_recording_active",
                    )
                    status = (
                        HTTPStatus.CONFLICT
                        if result.get("action") == "deferred_recording_active"
                        else HTTPStatus.OK
                    )
                    payload = dict(result)
                    payload["ok"] = is_ok
                    self._send_json(status, payload)
                    return

                if route == "/trigger/agent":
                    agent_fn = getattr(target, "toggle_agent_recording", None)
                    if not callable(agent_fn):
                        self._send_json(
                            HTTPStatus.NOT_IMPLEMENTED,
                            {"ok": False, "error": "agent_unsupported"},
                        )
                        return
                    state = agent_fn()
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": state})
                    return

                if route == "/agent/execute":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    text = body.get("text")
                    if not isinstance(text, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_text_must_be_string"},
                        )
                        return
                    exec_fn = getattr(target, "execute_agent_utterance", None)
                    if not callable(exec_fn):
                        self._send_json(
                            HTTPStatus.NOT_IMPLEMENTED,
                            {"ok": False, "error": "agent_unsupported"},
                        )
                        return
                    raw_sid = body.get("session_id")
                    session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                    raw_manual = body.get("manual", False)
                    if not isinstance(raw_manual, bool):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_manual_must_be_boolean"},
                        )
                        return
                    try:
                        try:
                            result = exec_fn(
                                text=text,
                                source="phone",
                                session_id=session_id or None,
                                manual=raw_manual,
                            )
                        except TypeError:
                            result = exec_fn(text=text, source="phone")
                    except Exception as exc:
                        logger.exception("Failed to execute agent utterance")
                        self._send_json(
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                            {"ok": False, "error": "agent_failed", "detail": str(exc)},
                        )
                        return
                    is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                        "stale_ignored",
                        "command_skipped",
                        "agent_skipped",
                        "deferred_recording_active",
                    )
                    status = (
                        HTTPStatus.CONFLICT
                        if result.get("action") == "deferred_recording_active"
                        else HTTPStatus.OK
                    )
                    payload = dict(result)
                    payload["ok"] = is_ok
                    self._send_json(status, payload)
                    return

                if route == "/agent/confirm":
                    ok, body = self._read_json_body(required=True)
                    if not ok:
                        return
                    plan_id = ""
                    source = ""
                    if isinstance(body, dict):
                        if body.get("plan_id") is not None:
                            plan_id = str(body.get("plan_id")).strip()
                        if body.get("source") is not None:
                            source = str(body.get("source")).strip().lower()
                    if not plan_id:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "action": "agent_confirm_rejected", "reason": "missing_plan_id"},
                        )
                        return
                    if not source:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "action": "agent_confirm_rejected", "reason": "missing_source"},
                        )
                        return
                    confirm_fn = getattr(target, "confirm_pending_agent_action", None)
                    if callable(confirm_fn):
                        res = confirm_fn(plan_id=plan_id, source=source)
                    else:
                        res = {"action": "noop"}
                    self._send_json(HTTPStatus.OK, {"ok": True, **res})
                    return

                if route == "/agent/dismiss":
                    dismiss_fn = getattr(target, "dismiss_pending_agent_action", None)
                    dismissed = bool(dismiss_fn()) if callable(dismiss_fn) else False
                    self._send_json(HTTPStatus.OK, {"ok": True, "dismissed": dismissed})
                    return

                if route == "/glossary":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    merge_fn = getattr(target, "merge_glossary_sync", None)
                    if not callable(merge_fn):
                        self._send_json(
                            HTTPStatus.NOT_IMPLEMENTED,
                            {"ok": False, "error": "glossary_unsupported"},
                        )
                        return
                    try:
                        result = merge_fn(body)
                    except (ValueError, TypeError) as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "ok": False,
                                "error": "invalid_glossary",
                                "detail": str(exc),
                            },
                        )
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
                    return

                if route == "/mouse":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    raw_dx = body.get("dx", 0)
                    raw_dy = body.get("dy", 0)
                    raw_wheel = body.get("wheel", 0)
                    raw_action = body.get("action", "")
                    if (
                        isinstance(raw_dx, bool)
                        or not isinstance(raw_dx, int)
                        or isinstance(raw_dy, bool)
                        or not isinstance(raw_dy, int)
                        or isinstance(raw_wheel, bool)
                        or not isinstance(raw_wheel, int)
                    ):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "mouse_coords_must_be_integers"},
                        )
                        return
                    if not isinstance(raw_action, str):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_action_must_be_string"},
                        )
                        return
                    mouse_fn = getattr(target, "inject_remote_mouse", None)
                    if not callable(mouse_fn):
                        self._send_json(
                            HTTPStatus.NOT_IMPLEMENTED,
                            {"ok": False, "error": "mouse_unsupported"},
                        )
                        return
                    try:
                        result = mouse_fn(
                            dx=raw_dx,
                            dy=raw_dy,
                            wheel=raw_wheel,
                            action=raw_action.strip().lower(),
                        )
                    except ValueError as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "invalid_mouse_action", "detail": str(exc)},
                        )
                        return
                    except Exception as exc:
                        logger.exception("Failed to inject remote mouse event")
                        self._send_json(
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                            {"ok": False, "error": "mouse_failed", "detail": str(exc)},
                        )
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
                    return

                if route == "/inject/command":
                    ok, body = self._read_json_body(required=True)
                    if not ok or body is None:
                        return
                    command_name = body.get("command")
                    if not isinstance(command_name, str) or not command_name.strip():
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_command_must_be_string"},
                        )
                        return
                    raw_sid = body.get("session_id")
                    session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                    raw_manual = body.get("manual", False)
                    if not isinstance(raw_manual, bool):
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "field_manual_must_be_boolean"},
                        )
                        return
                    try:
                        try:
                            result = target.inject_remote_command(
                                command_name,
                                session_id=session_id or None,
                                manual=raw_manual,
                            )
                        except TypeError:
                            result = target.inject_remote_command(command_name)
                    except ValueError as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "ok": False,
                                "error": "invalid_command",
                                "detail": str(exc),
                            },
                        )
                        return
                    except Exception as exc:
                        logger.exception("Failed to execute remote command")
                        self._send_json(
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                            {
                                "ok": False,
                                "error": "command_failed",
                                "detail": str(exc),
                            },
                        )
                        return
                    is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                        "stale_ignored",
                        "command_skipped",
                        "agent_skipped",
                        "deferred_recording_active",
                    )
                    payload = dict(result)
                    payload["ok"] = is_ok
                    self._send_json(HTTPStatus.OK, payload)
                    return

                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"ok": False, "error": "not_found"},
                )

        return _LanRequestHandler

    def start(self) -> None:
        """Bind socket and start serving LAN bridge requests on a daemon thread."""
        with self._lock:
            if self._httpd is not None:
                return
            handler_cls = self._build_handler_class()
            httpd = _ReusableThreadingHTTPServer(
                (self._host, self._requested_port), handler_cls
            )
            thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.2},
                name="pockethid-lan-server",
                daemon=True,
            )
            self._httpd = httpd
            self._thread = thread
            thread.start()
            bound_port = httpd.server_address[1]
            logger.info(
                "Started PocketHID LAN bridge on http://%s:%s", self._host, bound_port
            )

    def stop(self, *, join_timeout_s: float = 2.0) -> None:
        """Gracefully shut down the HTTP server and release the bound port."""
        with self._lock:
            httpd = self._httpd
            thread = self._thread
            self._httpd = None
            self._thread = None

        wake_fn = getattr(self._target, "wake_phone_pollers", None)
        if callable(wake_fn):
            try:
                wake_fn()
            except Exception:
                logger.debug("Error waking phone pollers during shutdown", exc_info=True)

        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=join_timeout_s)
            logger.info("Stopped PocketHID LAN bridge.")

    def __enter__(self) -> DesktopLanServer:
        self.start()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.stop()


class LanDiscoveryResponder:
    """Lightweight UDP local-LAN discovery responder (port 8766 by default).

    Listens for ``POCKETHID_DISCOVER_V1`` datagrams and replies with the PC hostname
    and HTTP bridge port so PocketHID Android can auto-find this PC in one tap.
    NEVER includes ``lan_token`` or any authentication secret in discovery replies.
    """

    def __init__(
        self,
        *,
        lan_port: int,
        discovery_port: int = DEFAULT_DISCOVERY_PORT,
        bind_host: str = "0.0.0.0",
        hostname: str | None = None,
    ) -> None:
        """Configure the UDP LAN discovery responder.

        Args:
            lan_port: TCP port of the running ``DesktopLanServer`` (1024..65535).
            discovery_port: UDP port to listen on (``1024..65535``, or ``0`` for ephemeral).
            bind_host: Interface IP to bind (default ``"0.0.0.0"``).
            hostname: Optional PC display name override (defaults to ``socket.gethostname()``).
        """
        if isinstance(lan_port, bool) or not isinstance(lan_port, int) or not (1024 <= lan_port <= 65535):
            raise ValueError(f"lan_port must be in 1024..65535, got {lan_port}.")
        if isinstance(discovery_port, bool) or not isinstance(discovery_port, int):
            raise ValueError("discovery_port must be an integer.")
        if discovery_port != 0 and not (1024 <= discovery_port <= 65535):
            raise ValueError(
                f"discovery_port must be 0 or in 1024..65535, got {discovery_port}."
            )
        if not bind_host or not bind_host.strip():
            raise ValueError("bind_host must not be empty.")

        self._lan_port = lan_port
        self._requested_port = discovery_port
        self._bind_host = bind_host.strip()
        self._hostname = (hostname.strip() if hostname else "") or socket.gethostname()

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        """Return actual bound UDP port (or requested port before start)."""
        with self._lock:
            if self._sock is not None:
                return int(self._sock.getsockname()[1])
            return self._requested_port

    @property
    def is_running(self) -> bool:
        """Return True while the UDP responder socket and thread are active."""
        with self._lock:
            return self._sock is not None and not self._stop_event.is_set()

    def build_reply_payload(self) -> dict[str, Any]:
        """Build the unauthenticated discovery reply payload (strictly token-free)."""
        return {
            "app": "PocketHID-Desktop",
            "name": self._hostname,
            "port": self._lan_port,
            "version": __version__,
        }

    def start(self) -> None:
        """Bind UDP socket and start replying to LAN discovery probes."""
        with self._lock:
            if self._sock is not None:
                return
            self._stop_event.clear()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except OSError:
                pass
            sock.bind((self._bind_host, self._requested_port))
            sock.settimeout(0.5)
            thread = threading.Thread(
                target=self._serve_loop,
                args=(sock,),
                name="pockethid-lan-discovery",
                daemon=True,
            )
            self._sock = sock
            self._thread = thread
            thread.start()
            bound_port = sock.getsockname()[1]
            logger.info(
                "Started PocketHID UDP LAN discovery on %s:%s (HTTP port=%s)",
                self._bind_host,
                bound_port,
                self._lan_port,
            )

    def _serve_loop(self, sock: socket.socket) -> None:
        reply_bytes = json.dumps(
            self.build_reply_payload(), ensure_ascii=False
        ).encode("utf-8")

        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break

            if data.strip() == DISCOVERY_PROBE_MESSAGE:
                try:
                    sock.sendto(reply_bytes, addr)
                except OSError:
                    logger.debug("Failed to send UDP discovery reply to %s", addr)

    def stop(self, *, join_timeout_s: float = 2.0) -> None:
        """Stop the UDP discovery responder and close its socket."""
        with self._lock:
            self._stop_event.set()
            sock = self._sock
            thread = self._thread
            self._sock = None
            self._thread = None

        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=join_timeout_s)
            logger.info("Stopped PocketHID UDP LAN discovery.")

    def __enter__(self) -> LanDiscoveryResponder:
        self.start()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.stop()
