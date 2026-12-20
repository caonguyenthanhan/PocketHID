"""Zero-setup Windows Bluetooth RFCOMM Voice Bridge server (stdlib-only).

Allows a Bluetooth-paired PocketHID Android phone to connect directly to this
Windows PC over RFCOMM SPP without Wi-Fi IP configuration, firewall prompts, or
manual pairing tokens.

Wire protocol (line-delimited UTF-8 JSON, ``\\n``-terminated, max 16 KB/line):
- Incoming (Android -> PC):
    - ``{"cmd": "hello", "device_name": "..."}``
      -> registers phone and replies ``{"cmd": "welcome", "language": ..., "version": "1.4.0"}``
    - ``{"cmd": "ping"}``
      -> refreshes heartbeat and replies ``{"cmd": "pong"}``
    - ``{"cmd": "phone_status", "state": "idle|listening|processing|error|mic_busy", "partial_text": "...", "error": "..."}``
      -> updates live PC floating pill status
    - ``{"cmd": "inject_text", "text": "...", "auto_commands": true}``
      -> injects Vietnamese Unicode text / voice command and replies ``{"cmd": "ack", "ok": true, ...}``
    - ``{"cmd": "inject_command", "command": "..."}``
      -> executes named command and replies ``{"cmd": "ack", "ok": true, ...}``
    - ``{"cmd": "sync_glossary", ...}``
      -> merges portable glossary payload; replies ``{"cmd": "sync_glossary", ...}``
      when local PC glossary is newer (``keep_local``) or ``{"cmd": "ack", "ok": true, ...}``
- Outgoing (PC -> Android, pushed immediately with < 5 ms latency):
    - ``{"cmd": "start_voice", "language": "vi"|"en"|"auto"}``
    - ``{"cmd": "stop_voice"}``
    - ``{"cmd": "sync_glossary", ...}``
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import logging
import socket
import sys
import threading
import time
from typing import Any, Callable, Mapping, Protocol, runtime_checkable
import uuid

from pockethid_desktop import __version__

logger = logging.getLogger(__name__)

VOICE_SERVICE_UUID: str = "a55a1001-e234-4b56-8a78-9abcdef01234"
VOICE_SERVICE_NAME: str = "PocketHID Voice Bridge"
VOICE_SERVICE_COMMENT: str = "PocketHID One-Hand Voice Typing Bridge"

MAX_FRAME_BYTES: int = 32_768
PC_TELEMETRY_PUSH_INTERVAL_SECONDS: float = 30.0
BT_PORT_ANY: int = -1
FALLBACK_RFCOMM_CHANNELS: tuple[int, ...] = tuple(range(4, 30))

# Winsock2 Bluetooth SDP registration constants (<winsock2.h> / <ws2bth.h>)
NS_BTH: int = 16
RNRSERVICE_REGISTER: int = 0
RNRSERVICE_DEREGISTER: int = 1
RNRSERVICE_DELETE: int = 2
AF_BTH: int = 32
BTHPROTO_RFCOMM: int = 3
SOCK_STREAM: int = 1


class GUID(ctypes.Structure):
    """Win32 128-bit GUID structure matching Windows ``GUID`` layout."""

    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SOCKADDR_BTH(ctypes.Structure):
    """Packed 30-byte Winsock2 Bluetooth socket address (``<ws2bth.h>``)."""

    _pack_ = 1
    _fields_ = [
        ("addressFamily", ctypes.c_ushort),
        ("btAddr", ctypes.c_uint64),
        ("serviceClassId", GUID),
        ("port", ctypes.c_uint32),
    ]


class SOCKET_ADDRESS(ctypes.Structure):
    """Win32 ``SOCKET_ADDRESS`` structure."""

    _fields_ = [
        ("lpSockaddr", ctypes.c_void_p),
        ("iSockaddrLength", ctypes.c_int),
    ]


class CSADDR_INFO(ctypes.Structure):
    """Win32 ``CSADDR_INFO`` structure."""

    _fields_ = [
        ("LocalAddr", SOCKET_ADDRESS),
        ("RemoteAddr", SOCKET_ADDRESS),
        ("iSocketType", ctypes.c_int),
        ("iProtocol", ctypes.c_int),
    ]


class WSAQUERYSETW(ctypes.Structure):
    """Win32 ``WSAQUERYSETW`` structure for ``WSASetServiceW`` SDP operations."""

    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("lpszServiceInstanceName", wintypes.LPWSTR),
        ("lpServiceClassId", ctypes.POINTER(GUID)),
        ("lpVersion", ctypes.c_void_p),
        ("lpszComment", wintypes.LPWSTR),
        ("dwNameSpace", wintypes.DWORD),
        ("lpNSProviderId", ctypes.POINTER(GUID)),
        ("lpszContext", wintypes.LPWSTR),
        ("dwNumberOfProtocols", wintypes.DWORD),
        ("lpafpProtocols", ctypes.c_void_p),
        ("lpszQueryString", wintypes.LPWSTR),
        ("dwNumberOfCsAddrs", wintypes.DWORD),
        ("lpcsaBuffer", ctypes.POINTER(CSADDR_INFO)),
        ("dwOutputFlags", wintypes.DWORD),
        ("lpBlob", ctypes.c_void_p),
    ]


def uuid_to_guid(uuid_str: str) -> GUID:
    """Convert a canonical UUID string into a Windows ``GUID`` struct."""
    parsed = uuid.UUID(uuid_str)
    return GUID.from_buffer_copy(parsed.bytes_le)


@runtime_checkable
class BluetoothBridgeTarget(Protocol):
    """Controller interface exposed over the Bluetooth RFCOMM voice bridge."""

    def get_status(self) -> dict[str, Any]:
        """Return current companion status metadata."""
        ...

    def register_phone(
        self,
        device_name: str = "Android Phone",
        *,
        transport: str = "bluetooth",
        send_command_fn: Callable[[str, str], bool] | None = None,
    ) -> dict[str, Any]:
        """Register an active Android phone session with optional push callback."""
        ...

    def unregister_phone(self, *, transport: str | None = None) -> bool:
        """Disconnect the phone session for the given transport."""
        ...

    def update_phone_status(
        self,
        state: str,
        partial_text: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        """Sync live phone voice recognition status onto the PC floating pill."""
        ...

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        """Inject remote Unicode text or interpret voice command on the PC."""
        ...

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        """Execute a named voice command on the PC."""
        ...


def parse_bt_frame(
    raw_line: bytes | bytearray,
    *,
    max_bytes: int = MAX_FRAME_BYTES,
) -> dict[str, Any]:
    """Parse and validate a single ``\\n``-terminated UTF-8 JSON Bluetooth frame.

    Args:
        raw_line: Raw bytes for a single line (with or without trailing ``\\r\\n``).
        max_bytes: Maximum allowed raw line byte length (default 16,384).

    Returns:
        Decoded JSON object guaranteed to contain a non-empty string ``"cmd"`` key.

    Raises:
        TypeError: If ``raw_line`` is not ``bytes`` or ``bytearray``.
        ValueError: If the frame exceeds ``max_bytes``, is empty, is invalid UTF-8
            or JSON, is not a JSON object, or lacks a non-empty string ``"cmd"``.
    """
    if not isinstance(raw_line, (bytes, bytearray)):
        raise TypeError(f"raw_line must be bytes, got {type(raw_line).__name__}.")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive.")
    if len(raw_line) > max_bytes:
        raise ValueError(
            f"Bluetooth frame exceeds max size ({len(raw_line)} > {max_bytes} bytes)."
        )

    stripped = bytes(raw_line).strip()
    if not stripped:
        raise ValueError("Empty Bluetooth frame.")

    try:
        text = stripped.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 in Bluetooth frame: {exc}") from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in Bluetooth frame: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Bluetooth frame JSON must be an object.")

    cmd = parsed.get("cmd")
    if not isinstance(cmd, str) or not cmd.strip():
        raise ValueError("Bluetooth frame must contain a non-empty string 'cmd' field.")

    return parsed


def encode_bt_frame(payload: Mapping[str, Any]) -> bytes:
    """Serialize a JSON mapping into a single newline-delimited UTF-8 frame."""
    return (
        json.dumps(dict(payload), ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        + b"\n"
    )


class Win32BluetoothSdpRegistration:
    """Manages a Winsock2 ``WSASetServiceW`` Bluetooth SDP record lifecycle.

    Keeps strong Python references to every ctypes buffer referenced by
    ``WSAQUERYSETW`` so ``delete()`` can safely deregister the exact record on
    server shutdown.
    """

    def __init__(
        self,
        *,
        sock: socket.socket,
        service_uuid: str = VOICE_SERVICE_UUID,
        service_name: str = VOICE_SERVICE_NAME,
        comment: str = VOICE_SERVICE_COMMENT,
    ) -> None:
        if sys.platform != "win32":
            raise OSError("Windows Bluetooth SDP registration requires Windows.")

        self._ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
        self._ws2.getsockname.argtypes = (
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
        )
        self._ws2.getsockname.restype = ctypes.c_int
        self._ws2.WSASetServiceW.argtypes = (
            ctypes.POINTER(WSAQUERYSETW),
            ctypes.c_int,
            wintypes.DWORD,
        )
        self._ws2.WSASetServiceW.restype = ctypes.c_int
        self._ws2.WSAGetLastError.argtypes = ()
        self._ws2.WSAGetLastError.restype = ctypes.c_int

        self._sockaddr = SOCKADDR_BTH()
        sa_len = ctypes.c_int(ctypes.sizeof(self._sockaddr))
        rc_gn = self._ws2.getsockname(
            sock.fileno(),
            ctypes.byref(self._sockaddr),
            ctypes.byref(sa_len),
        )
        if rc_gn != 0:
            err = self._ws2.WSAGetLastError()
            raise OSError(
                err, f"ws2_32.getsockname failed for RFCOMM socket (WSAError {err})."
            )

        self._svc_guid = uuid_to_guid(service_uuid)
        self._name_buf = ctypes.create_unicode_buffer(service_name)
        self._comment_buf = ctypes.create_unicode_buffer(comment)

        self._csaddr = CSADDR_INFO()
        self._csaddr.LocalAddr.lpSockaddr = ctypes.addressof(self._sockaddr)
        self._csaddr.LocalAddr.iSockaddrLength = sa_len.value
        self._csaddr.RemoteAddr.lpSockaddr = ctypes.addressof(self._sockaddr)
        self._csaddr.RemoteAddr.iSockaddrLength = sa_len.value
        self._csaddr.iSocketType = SOCK_STREAM
        self._csaddr.iProtocol = BTHPROTO_RFCOMM

        self._query_set = WSAQUERYSETW()
        self._query_set.dwSize = ctypes.sizeof(WSAQUERYSETW)
        self._query_set.lpszServiceInstanceName = ctypes.cast(
            self._name_buf, wintypes.LPWSTR
        )
        self._query_set.lpServiceClassId = ctypes.pointer(self._svc_guid)
        self._query_set.lpszComment = ctypes.cast(self._comment_buf, wintypes.LPWSTR)
        self._query_set.dwNameSpace = NS_BTH
        self._query_set.dwNumberOfCsAddrs = 1
        self._query_set.lpcsaBuffer = ctypes.pointer(self._csaddr)

        self.rfcomm_port: int = int(self._sockaddr.port)
        self.register_rc: int = -1
        self.delete_rc: int | None = None
        self._registered: bool = False

    @property
    def is_registered(self) -> bool:
        """Return True while the SDP service record is actively registered."""
        return self._registered

    def register(self) -> int:
        """Publish the RFCOMM SDP record via ``WSASetServiceW(RNRSERVICE_REGISTER)``."""
        rc = int(
            self._ws2.WSASetServiceW(
                ctypes.byref(self._query_set), RNRSERVICE_REGISTER, 0
            )
        )
        self.register_rc = rc
        if rc != 0:
            err = int(self._ws2.WSAGetLastError())
            raise OSError(
                err,
                f"WSASetServiceW(RNRSERVICE_REGISTER) failed (rc={rc}, WSAError={err}).",
            )
        self._registered = True
        return rc

    def delete(self) -> int:
        """Remove the published SDP record via ``WSASetServiceW(RNRSERVICE_DELETE)``."""
        if not self._registered:
            return 0 if self.delete_rc is None else self.delete_rc
        rc = int(
            self._ws2.WSASetServiceW(
                ctypes.byref(self._query_set), RNRSERVICE_DELETE, 0
            )
        )
        self.delete_rc = rc
        self._registered = False
        if rc != 0:
            err = int(self._ws2.WSAGetLastError())
            logger.warning(
                "WSASetServiceW(RNRSERVICE_DELETE) returned rc=%d (WSAError=%d).",
                rc,
                err,
            )
        return rc


def _create_default_rfcomm_server_socket() -> tuple[socket.socket, int]:
    """Bind and listen on a Windows Bluetooth RFCOMM server socket.

    Tries ``BT_PORT_ANY`` (``-1``) first, falling back across channels ``4..29``
    if dynamic port assignment fails.
    """
    if sys.platform != "win32":
        raise OSError("Bluetooth RFCOMM bridge is only supported on Windows.")

    af_bt = getattr(socket, "AF_BLUETOOTH", None)
    proto_rfcomm = getattr(socket, "BTPROTO_RFCOMM", None)
    if af_bt is None or proto_rfcomm is None:
        raise OSError("Python socket module was built without Bluetooth RFCOMM support.")

    last_exc: OSError | None = None
    candidate_ports: tuple[int, ...] = (BT_PORT_ANY, *FALLBACK_RFCOMM_CHANNELS)
    for candidate in candidate_ports:
        sock = socket.socket(af_bt, socket.SOCK_STREAM, proto_rfcomm)
        try:
            sock.bind(("00:00:00:00:00:00", candidate))
            sock.listen(2)
            sock.settimeout(0.5)
            bound_info = sock.getsockname()
            channel = int(bound_info[1]) if len(bound_info) >= 2 else max(candidate, 0)
            return sock, channel
        except OSError as exc:
            last_exc = exc
            try:
                sock.close()
            except OSError:
                pass
            if candidate == BT_PORT_ANY:
                logger.debug(
                    "BT_PORT_ANY bind failed (%s); scanning RFCOMM channels 4..29.",
                    exc,
                )

    assert last_exc is not None
    raise last_exc


class DesktopBluetoothServer:
    """Zero-setup Bluetooth RFCOMM server with instant PC->Phone command push.

    Gracefully disables itself without raising when the PC lacks a Bluetooth
    adapter or Bluetooth is turned off.
    """

    def __init__(
        self,
        *,
        target: BluetoothBridgeTarget,
        service_uuid: str = VOICE_SERVICE_UUID,
        service_name: str = VOICE_SERVICE_NAME,
        max_frame_bytes: int = MAX_FRAME_BYTES,
        server_socket_factory: Callable[[], tuple[socket.socket, int]] | None = None,
        sdp_register_fn: Callable[[socket.socket, str, str], Any] | None = None,
    ) -> None:
        """Initialize the Bluetooth RFCOMM voice bridge server.

        Args:
            target: Companion controller handling phone registration, status updates,
                and text/command injection.
            service_uuid: 128-bit SDP Service Class UUID advertised to Android.
            service_name: Human-readable Bluetooth SDP service name.
            max_frame_bytes: Maximum allowed size per newline-delimited JSON line.
            server_socket_factory: Optional socket factory (for deterministic tests).
            sdp_register_fn: Optional SDP registrar returning an object with
                ``.delete()`` (for deterministic tests).
        """
        if not service_uuid or not service_uuid.strip():
            raise ValueError("service_uuid must not be empty.")
        # Validate UUID format early
        uuid.UUID(service_uuid.strip())
        if not service_name or not service_name.strip():
            raise ValueError("service_name must not be empty.")
        if max_frame_bytes <= 0:
            raise ValueError("max_frame_bytes must be positive.")

        self._target = target
        self._service_uuid = service_uuid.strip().lower()
        self._service_name = service_name.strip()
        self._max_frame_bytes = int(max_frame_bytes)
        self._server_socket_factory = server_socket_factory
        self._sdp_register_fn = sdp_register_fn

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server_sock: socket.socket | None = None
        self._sdp_handle: Any = None
        self._rfcomm_channel: int = 0
        self._accept_thread: threading.Thread | None = None

        self._active_client_sock: socket.socket | None = None
        self._active_send_frame: Callable[[Mapping[str, Any]], bool] | None = None
        self._active_client_thread: threading.Thread | None = None
        self._active_client_seq: int = 0

        self._last_error: str = ""
        self._sdp_register_rc: int | None = None
        self._sdp_delete_rc: int | None = None

    @property
    def service_uuid(self) -> str:
        """Return advertised Bluetooth RFCOMM service UUID."""
        return self._service_uuid

    @property
    def service_name(self) -> str:
        """Return advertised Bluetooth SDP service name."""
        return self._service_name

    @property
    def rfcomm_channel(self) -> int:
        """Return bound RFCOMM channel number (or 0 when not running)."""
        with self._lock:
            return self._rfcomm_channel

    @property
    def is_running(self) -> bool:
        """Return True while the RFCOMM server socket is actively listening."""
        with self._lock:
            return self._server_sock is not None and not self._stop_event.is_set()

    @property
    def is_client_connected(self) -> bool:
        """Return True while an Android phone RFCOMM client socket is connected."""
        with self._lock:
            return self._active_client_sock is not None

    @property
    def last_error(self) -> str:
        """Return the last Bluetooth startup error message, or empty string."""
        with self._lock:
            return self._last_error

    @property
    def sdp_register_rc(self) -> int | None:
        """Return last ``WSASetServiceW(RNRSERVICE_REGISTER)`` status code (0 = OK)."""
        with self._lock:
            return self._sdp_register_rc

    @property
    def sdp_delete_rc(self) -> int | None:
        """Return last ``WSASetServiceW(RNRSERVICE_DELETE)`` status code (0 = OK)."""
        with self._lock:
            return self._sdp_delete_rc

    def start(self) -> bool:
        """Bind RFCOMM socket, register SDP record, and start accepting connections.

        Never raises on missing/disabled Bluetooth hardware: logs a warning and
        returns ``False`` so the rest of the Desktop Companion keeps running.
        """
        with self._lock:
            if self._server_sock is not None:
                return True
            self._stop_event.clear()
            self._last_error = ""
            self._sdp_register_rc = None
            self._sdp_delete_rc = None

        sock: socket.socket | None = None
        sdp_handle: Any = None
        try:
            if self._server_socket_factory is not None:
                sock, channel = self._server_socket_factory()
                if self._sdp_register_fn is not None:
                    sdp_handle = self._sdp_register_fn(
                        sock, self._service_uuid, self._service_name
                    )
                    sdp_rc = getattr(sdp_handle, "register_rc", 0)
                else:
                    sdp_rc = 0
            else:
                sock, channel = _create_default_rfcomm_server_socket()
                if self._sdp_register_fn is not None:
                    sdp_handle = self._sdp_register_fn(
                        sock, self._service_uuid, self._service_name
                    )
                    sdp_rc = getattr(sdp_handle, "register_rc", 0)
                else:
                    sdp = Win32BluetoothSdpRegistration(
                        sock=sock,
                        service_uuid=self._service_uuid,
                        service_name=self._service_name,
                    )
                    sdp_rc = sdp.register()
                    sdp_handle = sdp
                    if sdp.rfcomm_port > 0:
                        channel = sdp.rfcomm_port
        except OSError as exc:
            if sdp_handle is not None:
                try:
                    sdp_handle.delete()
                except Exception:
                    pass
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            with self._lock:
                self._last_error = str(exc)
            logger.warning(
                "Bluetooth Voice Bridge unavailable (%s); continuing with LAN / PC mic.",
                exc,
            )
            return False

        thread = threading.Thread(
            target=self._accept_loop,
            args=(sock,),
            name="pockethid-bt-server",
            daemon=True,
        )
        with self._lock:
            self._server_sock = sock
            self._sdp_handle = sdp_handle
            self._rfcomm_channel = int(channel)
            self._sdp_register_rc = int(sdp_rc)
            self._accept_thread = thread
        thread.start()
        logger.info(
            "Started PocketHID Bluetooth Voice Bridge on RFCOMM channel %d (UUID %s).",
            channel,
            self._service_uuid,
        )
        return True

    def stop(self, *, join_timeout_s: float = 2.0) -> None:
        """Deregister SDP service, disconnect any active phone, and stop listening."""
        with self._lock:
            self._stop_event.set()
            sdp_handle = self._sdp_handle
            server_sock = self._server_sock
            client_sock = self._active_client_sock
            accept_thread = self._accept_thread
            client_thread = self._active_client_thread
            self._sdp_handle = None
            self._server_sock = None
            self._rfcomm_channel = 0
            self._accept_thread = None

        if sdp_handle is not None:
            try:
                rc = sdp_handle.delete()
                with self._lock:
                    self._sdp_delete_rc = int(rc) if isinstance(rc, int) else 0
            except Exception:
                logger.debug("Error deleting Bluetooth SDP record", exc_info=True)

        if client_sock is not None:
            try:
                client_sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                client_sock.close()
            except OSError:
                pass

        if server_sock is not None:
            try:
                server_sock.close()
            except OSError:
                pass

        if accept_thread is not None and accept_thread.is_alive():
            accept_thread.join(timeout=join_timeout_s)
        if client_thread is not None and client_thread.is_alive():
            client_thread.join(timeout=join_timeout_s)

    def _accept_loop(self, server_sock: socket.socket) -> None:
        while not self._stop_event.is_set():
            try:
                client_sock, peer = server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            if self._stop_event.is_set():
                try:
                    client_sock.close()
                except OSError:
                    pass
                break

            peer_label = self._format_peer(peer)
            logger.info("Bluetooth Voice Bridge accepted connection from %s", peer_label)
            with self._lock:
                old_sock = self._active_client_sock
                self._active_client_seq += 1
                new_seq = self._active_client_seq
                self._active_client_sock = client_sock
                self._active_send_frame = None
                client_thread = threading.Thread(
                    target=self.serve_client_socket,
                    args=(client_sock, peer_label),
                    kwargs={"_preassigned_seq": new_seq},
                    name="pockethid-bt-client",
                    daemon=True,
                )
                self._active_client_thread = client_thread
            if old_sock is not None:
                logger.info("Replacing previous Bluetooth phone connection.")
                try:
                    old_sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    old_sock.close()
                except OSError:
                    pass
            client_thread.start()

    @staticmethod
    def _format_peer(peer: Any) -> str:
        if isinstance(peer, tuple) and peer:
            return str(peer[0])
        return str(peer)

    def push_glossary_sync(self, payload: Mapping[str, Any]) -> bool:
        """Push a ``sync_glossary`` frame over the active client socket, if any."""
        with self._lock:
            send_fn = self._active_send_frame
        if send_fn is None:
            return False
        frame = {**payload, "cmd": "sync_glossary"}
        return bool(send_fn(frame))

    def serve_client_socket(
        self,
        client_sock: socket.socket,
        peer_label: str = "Bluetooth Phone",
        *,
        _preassigned_seq: int | None = None,
    ) -> None:
        """Run the line-delimited JSON session loop on a connected client socket.

        Registers the phone immediately with an instant push callback, processes
        incoming commands until EOF/disconnect, and unregisters on exit.
        """
        send_lock = threading.Lock()
        closed_flag = threading.Event()

        with self._lock:
            if _preassigned_seq is not None:
                my_seq = _preassigned_seq
            else:
                self._active_client_seq += 1
                my_seq = self._active_client_seq
                self._active_client_sock = client_sock

        def _send_frame(payload: Mapping[str, Any]) -> bool:
            if closed_flag.is_set():
                return False
            raw = encode_bt_frame(payload)
            with send_lock:
                if closed_flag.is_set():
                    return False
                try:
                    client_sock.sendall(raw)
                    return True
                except OSError as exc:
                    logger.warning(
                        "Bluetooth send failed (%s); closing client socket.", exc
                    )
                    closed_flag.set()
                    try:
                        client_sock.close()
                    except OSError:
                        pass
                    return False

        with self._lock:
            if self._active_client_seq == my_seq:
                self._active_send_frame = _send_frame

        def _push_command(command: str, language: str) -> bool:
            if command == "start_voice":
                return _send_frame({"cmd": "start_voice", "language": language})
            if command == "start_agent":
                return _send_frame(
                    {"cmd": "start_voice", "language": language, "mode": "agent"}
                )
            if command in ("finish_voice", "cancel_voice", "stop_voice"):
                return _send_frame({"cmd": command})
            return _send_frame({"cmd": "stop_voice"})

        def _push_pc_telemetry_if_available() -> None:
            fn = getattr(self._target, "get_pc_telemetry_payload", None)
            if callable(fn):
                try:
                    payload = fn()
                    if isinstance(payload, Mapping) and payload.get("cmd") == "pc_telemetry":
                        _send_frame(payload)
                except Exception:
                    logger.debug("Failed pushing pc_telemetry frame", exc_info=True)

        initial_name = "Bluetooth Phone"
        if peer_label and ":" not in peer_label and peer_label != "127.0.0.1":
            initial_name = peer_label
        self._target.register_phone(
            initial_name,
            transport="bluetooth",
            send_command_fn=_push_command,
        )

        last_pc_telemetry_push = time.monotonic()
        buffer = bytearray()
        try:
            client_sock.settimeout(1.0)
            while not self._stop_event.is_set() and not closed_flag.is_set():
                now_mono = time.monotonic()
                if (now_mono - last_pc_telemetry_push) >= PC_TELEMETRY_PUSH_INTERVAL_SECONDS:
                    last_pc_telemetry_push = now_mono
                    _push_pc_telemetry_if_available()
                try:
                    chunk = client_sock.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break

                if not chunk:
                    break

                buffer.extend(chunk)
                while True:
                    nl_idx = buffer.find(b"\n")
                    if nl_idx == -1:
                        if len(buffer) > self._max_frame_bytes:
                            logger.warning(
                                "Bluetooth client sent unterminated frame > %d bytes; closing.",
                                self._max_frame_bytes,
                            )
                            _send_frame({"cmd": "error", "error": "frame_too_large"})
                            closed_flag.set()
                        break

                    raw_line = bytes(buffer[: nl_idx + 1])
                    del buffer[: nl_idx + 1]

                    if not raw_line.strip():
                        continue

                    if len(raw_line) > self._max_frame_bytes:
                        _send_frame({"cmd": "error", "error": "frame_too_large"})
                        continue

                    self._handle_incoming_line(
                        raw_line,
                        send_frame=_send_frame,
                        push_command=_push_command,
                    )
        finally:
            closed_flag.set()
            try:
                client_sock.close()
            except OSError:
                pass

            should_unregister = False
            with self._lock:
                if self._active_client_seq == my_seq:
                    self._active_client_sock = None
                    self._active_send_frame = None
                    should_unregister = True
            if should_unregister:
                try:
                    self._target.unregister_phone(transport="bluetooth")
                except Exception:
                    logger.debug(
                        "Error unregistering Bluetooth phone on disconnect",
                        exc_info=True,
                    )
            logger.info("Bluetooth Voice Bridge client disconnected (%s).", peer_label)

    def _handle_incoming_line(
        self,
        raw_line: bytes,
        *,
        send_frame: Callable[[Mapping[str, Any]], bool],
        push_command: Callable[[str, str], bool],
    ) -> None:
        try:
            msg = parse_bt_frame(raw_line, max_bytes=self._max_frame_bytes)
        except ValueError as exc:
            logger.debug("Ignoring malformed Bluetooth frame: %s", exc)
            send_frame({"cmd": "error", "error": "invalid_frame", "detail": str(exc)})
            return

        cmd = msg["cmd"].strip().lower()

        if cmd == "hello":
            raw_device = msg.get("device_name", "Android Phone")
            device_name = (
                raw_device.strip()
                if isinstance(raw_device, str) and raw_device.strip()
                else "Android Phone"
            )
            reg_info = self._target.register_phone(
                device_name,
                transport="bluetooth",
                send_command_fn=push_command,
            )
            language = str(
                reg_info.get(
                    "language",
                    self._target.get_status().get("language", "vi"),
                )
            )
            send_frame(
                {
                    "cmd": "welcome",
                    "language": language,
                    "version": __version__,
                }
            )
            pc_tel_fn = getattr(self._target, "get_pc_telemetry_payload", None)
            if callable(pc_tel_fn):
                try:
                    tel_payload = pc_tel_fn()
                    if isinstance(tel_payload, Mapping):
                        send_frame(tel_payload)
                except Exception:
                    logger.debug("Initial pc_telemetry push skipped", exc_info=True)
            glossary_fn = getattr(self._target, "get_glossary_sync_payload", None)
            if callable(glossary_fn):
                try:
                    glossary_payload = glossary_fn()
                    if isinstance(glossary_payload, Mapping):
                        send_frame({**glossary_payload, "cmd": "sync_glossary"})
                except Exception:
                    logger.debug("Initial sync_glossary push skipped", exc_info=True)
            return

        if cmd == "ping":
            refresh_fn = getattr(self._target, "refresh_phone_heartbeat", None)
            if callable(refresh_fn):
                refresh_fn(transport="bluetooth")
            send_frame({"cmd": "pong"})
            return

        if cmd == "phone_status":
            state = msg.get("state")
            partial_text = msg.get("partial_text", "")
            error = msg.get("error", "")
            if not isinstance(state, str) or not state.strip():
                send_frame({"cmd": "error", "error": "field_state_must_be_string"})
                return
            if not isinstance(partial_text, str):
                partial_text = ""
            if not isinstance(error, str):
                error = ""
            raw_sid = msg.get("session_id")
            session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
            try:
                try:
                    self._target.update_phone_status(
                        state=state,
                        partial_text=partial_text,
                        error=error,
                        session_id=session_id,
                    )
                except TypeError:
                    self._target.update_phone_status(
                        state=state,
                        partial_text=partial_text,
                        error=error,
                    )
            except ValueError as exc:
                send_frame(
                    {
                        "cmd": "error",
                        "error": "invalid_phone_state",
                        "detail": str(exc),
                    }
                )
            return

        if cmd == "inject_text":
            text = msg.get("text")
            auto_commands = msg.get("auto_commands", True)
            mode = msg.get("mode")
            if not isinstance(text, str):
                send_frame(
                    {"cmd": "ack", "ok": False, "error": "field_text_must_be_string"}
                )
                return
            if not isinstance(auto_commands, bool):
                send_frame(
                    {
                        "cmd": "ack",
                        "ok": False,
                        "error": "field_auto_commands_must_be_boolean",
                    }
                )
                return
            try:
                raw_sid = msg.get("session_id")
                session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                raw_manual = bool(msg.get("manual", False))
                if isinstance(mode, str) and mode.strip().lower() == "agent":
                    try:
                        result = self._target.execute_agent_utterance(
                            text=text,
                            source="phone",
                            session_id=session_id or None,
                            manual=raw_manual,
                        )
                    except TypeError:
                        result = self._target.execute_agent_utterance(
                            text=text, source="phone"
                        )
                else:
                    try:
                        result = self._target.inject_remote_text(
                            text=text,
                            auto_commands=auto_commands,
                            session_id=session_id or None,
                            manual=raw_manual,
                        )
                    except TypeError:
                        result = self._target.inject_remote_text(
                            text=text, auto_commands=auto_commands
                        )
            except Exception as exc:
                logger.exception("Bluetooth inject_text failed")
                send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
                return
            is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                "stale_ignored",
                "command_skipped",
                "agent_skipped",
                "deferred_recording_active",
            )
            payload = {"cmd": "ack", **result, "ok": is_ok}
            send_frame(payload)
            return

        if cmd == "inject_agent":
            text = msg.get("text")
            if not isinstance(text, str):
                send_frame(
                    {"cmd": "ack", "ok": False, "error": "field_text_must_be_string"}
                )
                return
            exec_fn = getattr(self._target, "execute_agent_utterance", None)
            if not callable(exec_fn):
                send_frame({"cmd": "ack", "ok": False, "error": "agent_unsupported"})
                return
            raw_sid = msg.get("session_id")
            session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
            raw_manual = bool(msg.get("manual", False))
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
                logger.exception("Bluetooth inject_agent failed")
                send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
                return
            is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                "stale_ignored",
                "command_skipped",
                "agent_skipped",
                "deferred_recording_active",
            )
            send_frame({"cmd": "ack", **result, "ok": is_ok})
            return

        if cmd == "inject_command":
            command_name = msg.get("command")
            if not isinstance(command_name, str) or not command_name.strip():
                send_frame(
                    {
                        "cmd": "ack",
                        "ok": False,
                        "error": "field_command_must_be_string",
                    }
                )
                return
            raw_sid = msg.get("session_id")
            session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
            raw_manual = bool(msg.get("manual", False))
            try:
                try:
                    result = self._target.inject_remote_command(
                        command_name,
                        session_id=session_id or None,
                        manual=raw_manual,
                    )
                except TypeError:
                    result = self._target.inject_remote_command(command_name)
            except ValueError as exc:
                send_frame(
                    {
                        "cmd": "ack",
                        "ok": False,
                        "error": "invalid_command",
                        "detail": str(exc),
                    }
                )
                return
            except Exception as exc:
                logger.exception("Bluetooth inject_command failed")
                send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
                return
            is_ok = (result.get("ok", True) is not False) and result.get("action") not in (
                "stale_ignored",
                "command_skipped",
                "agent_skipped",
                "deferred_recording_active",
            )
            send_frame({"cmd": "ack", **result, "ok": is_ok})
            return

        if cmd == "audio_start":
            begin_fn = getattr(self._target, "begin_phone_audio_stream", None)
            if callable(begin_fn):
                sample_rate = msg.get("sample_rate", 16000)
                language = msg.get("language")
                mode = msg.get("mode")
                raw_sid = msg.get("session_id")
                session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                try:
                    try:
                        res = begin_fn(
                            sample_rate=int(sample_rate),
                            language=language if isinstance(language, str) else None,
                            mode=mode if isinstance(mode, str) else None,
                            session_id=session_id,
                        )
                    except TypeError:
                        res = begin_fn(
                            sample_rate=int(sample_rate),
                            language=language if isinstance(language, str) else None,
                            mode=mode if isinstance(mode, str) else None,
                        )
                    send_frame({"cmd": "ack", "ok": True, **res})
                except Exception as exc:
                    send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
            return

        if cmd == "audio_chunk":
            append_fn = getattr(self._target, "append_phone_audio_chunk", None)
            if callable(append_fn):
                append_fn(
                    seq=int(msg.get("seq", 0)),
                    data_b64=str(msg.get("data", "")),
                    predictor=int(msg.get("predictor", 0)),
                    step_index=int(msg.get("step_index", 0)),
                    samples=int(msg.get("samples", 0)),
                )
            return

        if cmd == "audio_end":
            finish_fn = getattr(self._target, "finish_phone_audio_stream", None)
            if callable(finish_fn):
                commit = bool(msg.get("commit", True))
                raw_sid = msg.get("session_id")
                session_id = str(raw_sid).strip() if isinstance(raw_sid, str) else ""
                try:
                    try:
                        new_state = finish_fn(commit=commit, session_id=session_id)
                    except TypeError:
                        new_state = finish_fn(commit=commit)
                    send_frame({"cmd": "ack", "ok": True, "state": new_state})
                except Exception as exc:
                    send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
            return

        if cmd == "phone_telemetry":
            tel_fn = getattr(self._target, "update_phone_telemetry", None)
            if callable(tel_fn):
                try:
                    tel_fn(msg)
                except Exception:
                    logger.debug("Ignoring malformed phone_telemetry", exc_info=True)
            return

        if cmd == "sync_glossary":
            merge_fn = getattr(self._target, "merge_glossary_sync", None)
            if not callable(merge_fn):
                send_frame({"cmd": "ack", "ok": False, "error": "glossary_unsupported"})
                return
            try:
                res = merge_fn(msg)
            except Exception as exc:
                logger.exception("Bluetooth sync_glossary failed")
                send_frame({"cmd": "ack", "ok": False, "error": str(exc)})
                return
            action = res.get("action") if isinstance(res, Mapping) else None
            glossary = res.get("glossary") if isinstance(res, Mapping) else None
            if action == "keep_local" and isinstance(glossary, Mapping):
                send_frame({**glossary, "cmd": "sync_glossary"})
                return
            updated_at = (
                glossary.get("updated_at", 0)
                if isinstance(glossary, Mapping)
                else 0
            )
            send_frame(
                {
                    "cmd": "ack",
                    "ok": True,
                    "action": action or "in_sync",
                    "updated_at": updated_at,
                }
            )
            return

        send_frame({"cmd": "error", "error": "unknown_command", "received": cmd})

    def __enter__(self) -> DesktopBluetoothServer:
        self.start()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.stop()
