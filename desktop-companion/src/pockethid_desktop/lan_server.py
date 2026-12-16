"""Optional token-authenticated local HTTP/JSON LAN bridge.

Allows PocketHID Android over local Wi-Fi to either:
1. Trigger PC microphone recording remotely (``/trigger/toggle``, ``/trigger/start``,
   ``/trigger/stop``), or
2. Send Vietnamese Unicode text / voice commands captured on the Android phone mic
   directly into the focused Windows window (``/inject/text``, ``/inject/command``).

Every endpoint requires a matching ``X-PocketHID-Token`` header validated using
constant-time comparison (``hmac.compare_digest``).
"""

from __future__ import annotations

import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import threading
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

TOKEN_HEADER: str = "X-PocketHID-Token"
MAX_BODY_BYTES: int = 16_384


@runtime_checkable
class LanBridgeTarget(Protocol):
    """Controller interface exposed over the local LAN HTTP bridge."""

    def get_status(self) -> dict[str, Any]:
        """Return current companion status metadata."""
        ...

    def toggle_recording(self) -> str:
        """Toggle PC microphone recording and return the resulting state string."""
        ...

    def start_recording(self) -> str:
        """Start PC microphone recording if idle and return the resulting state string."""
        ...

    def stop_recording(self) -> str:
        """Stop PC microphone recording and trigger async transcription."""
        ...

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        """Inject remote Unicode text or interpret voice command on the PC."""
        ...

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        """Execute a named voice command on the PC."""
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
            target: Companion controller handling health/trigger/inject calls.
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
        self._target = target
        self._max_body_bytes = max_body_bytes

        self._lock = threading.Lock()
        self._httpd: _ReusableThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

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
        token_bytes = self._token_bytes
        target = self._target
        max_body_bytes = self._max_body_bytes

        class _LanRequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                logger.debug("LAN HTTP %s - " + format, self.address_string(), *args)

            def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(int(status))
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _authenticate(self) -> bool:
                provided = self.headers.get(TOKEN_HEADER)
                if not provided:
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"ok": False, "error": "unauthorized"},
                    )
                    return False
                if not hmac.compare_digest(
                    provided.strip().encode("utf-8"), token_bytes
                ):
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
                if not self._authenticate():
                    return

                route = self._normalized_path()
                if route == "/health":
                    status_info = target.get_status()
                    self._send_json(HTTPStatus.OK, {"ok": True, **status_info})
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
                    try:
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
                    try:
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
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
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
