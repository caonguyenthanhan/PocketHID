"""Unit & integration tests for DesktopBluetoothServer RFCOMM voice bridge."""

from __future__ import annotations

import ctypes
import json
import socket
import threading
import time
import uuid

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop import __version__
from pockethid_desktop.app import AppState, ControllerEvent, DesktopCompanionController
from pockethid_desktop.bt_server import (
    DesktopBluetoothServer,
    MAX_FRAME_BYTES,
    SOCKADDR_BTH,
    VOICE_SERVICE_UUID,
    encode_bt_frame,
    parse_bt_frame,
    uuid_to_guid,
)
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.voice_commands import VoiceCommand


class _FakeSdpHandle:
    """In-memory test double for ``Win32BluetoothSdpRegistration``."""

    def __init__(self) -> None:
        self.register_rc = 0
        self.delete_calls = 0

    def delete(self) -> int:
        self.delete_calls += 1
        return 0


def _read_json_line(sock: socket.socket, timeout: float = 3.0) -> dict[str, object]:
    sock.settimeout(timeout)
    buf = bytearray()
    while True:
        chunk = sock.recv(1)
        if not chunk:
            raise EOFError("Socket closed before newline")
        if chunk == b"\n":
            return json.loads(buf.decode("utf-8"))
        buf.extend(chunk)


def test_parse_and_encode_bt_frame_valid_and_invalid() -> None:
    encoded = encode_bt_frame(
        {"cmd": "inject_text", "text": "Tiếng Việt có dấu ư ơ đ", "auto_commands": True}
    )
    assert encoded.endswith(b"\n")
    parsed = parse_bt_frame(encoded)
    assert parsed == {
        "cmd": "inject_text",
        "text": "Tiếng Việt có dấu ư ơ đ",
        "auto_commands": True,
    }

    # Trailing CRLF and whitespace handled cleanly
    assert parse_bt_frame(b'  {"cmd": "ping"} \r\n') == {"cmd": "ping"}

    with pytest.raises(TypeError, match="bytes"):
        parse_bt_frame("not-bytes")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Empty"):
        parse_bt_frame(b"   \r\n")

    with pytest.raises(ValueError, match="exceeds max size"):
        parse_bt_frame(b"x" * (MAX_FRAME_BYTES + 1))

    with pytest.raises(ValueError, match="Invalid UTF-8"):
        parse_bt_frame(b"\xff\xfe\n")

    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_bt_frame(b"{broken\n")

    with pytest.raises(ValueError, match="object"):
        parse_bt_frame(b'["not", "an", "object"]\n')

    with pytest.raises(ValueError, match="'cmd'"):
        parse_bt_frame(b'{"text": "missing cmd"}\n')

    with pytest.raises(ValueError, match="'cmd'"):
        parse_bt_frame(b'{"cmd": "   "}\n')


def test_uuid_to_guid_and_sockaddr_bth_abi_sizes() -> None:
    guid = uuid_to_guid(VOICE_SERVICE_UUID)
    assert ctypes.sizeof(guid) == 16
    assert bytes(guid) == uuid.UUID(VOICE_SERVICE_UUID).bytes_le
    assert ctypes.sizeof(SOCKADDR_BTH) == 30


def test_bt_server_graceful_disable_when_adapter_unavailable() -> None:
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )

    def _failing_factory() -> tuple[socket.socket, int]:
        raise OSError("Bluetooth adapter is powered off")

    server = DesktopBluetoothServer(
        target=controller,
        server_socket_factory=_failing_factory,
    )
    assert server.start() is False
    assert server.is_running is False
    assert server.rfcomm_channel == 0
    assert "powered off" in server.last_error
    server.stop()  # idempotent no-op


def test_bt_server_end_to_end_framing_push_and_disconnect() -> None:
    events: list[ControllerEvent] = []
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine()
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto"),
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        on_state_change=events.append,
    )

    loopback_port_holder: list[int] = []
    fake_sdp = _FakeSdpHandle()

    def _tcp_server_factory() -> tuple[socket.socket, int]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        s.listen(2)
        s.settimeout(0.5)
        bound_port = int(s.getsockname()[1])
        loopback_port_holder.append(bound_port)
        return s, 7  # simulated RFCOMM channel 7

    server = DesktopBluetoothServer(
        target=controller,
        server_socket_factory=_tcp_server_factory,
        sdp_register_fn=lambda _sock, _uuid, _name: fake_sdp,
    )
    controller.set_bluetooth_status_provider(lambda: server.is_running)

    assert server.start() is True
    assert server.is_running is True
    assert server.rfcomm_channel == 7
    assert controller.get_status()["bluetooth_bridge_running"] is True

    phone = socket.create_connection(("127.0.0.1", loopback_port_holder[0]), timeout=3.0)
    try:
        # 1. hello -> welcome
        phone.sendall(
            encode_bt_frame({"cmd": "hello", "device_name": "Samsung Galaxy S24"})
        )
        welcome = _read_json_line(phone)
        assert welcome == {
            "cmd": "welcome",
            "language": "vi",
            "version": __version__,
        }
        initial_telem = _read_json_line(phone)
        assert initial_telem["cmd"] == "pc_telemetry"
        assert "app_ram_mb" in initial_telem
        initial_glossary = _read_json_line(phone)
        assert initial_glossary["cmd"] == "sync_glossary"
        assert "user_keywords" in initial_glossary
        assert "user_aliases" in initial_glossary
        assert "updated_at" in initial_glossary
        st = controller.get_status()
        assert st["phone_connected"] is True
        assert st["phone_transport"] == "bluetooth"
        assert st["phone_device"] == "Samsung Galaxy S24"
        assert st["active_source"] == "phone"

        # 2. ping -> pong
        phone.sendall(encode_bt_frame({"cmd": "ping"}))
        assert _read_json_line(phone) == {"cmd": "pong"}

        # 3. PC triggers toggle_recording -> phone receives start_voice IMMEDIATELY (< 50ms)
        t0 = time.perf_counter()
        assert controller.toggle_recording() == "recording"
        pushed = _read_json_line(phone)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert pushed == {"cmd": "start_voice", "language": "vi"}
        assert elapsed_ms < 50.0, f"Expected instant BT push < 50ms, got {elapsed_ms:.1f}ms"
        assert recorder.start_calls == 0

        # 4. phone_status streams live partial text to controller
        phone.sendall(
            encode_bt_frame(
                {
                    "cmd": "phone_status",
                    "state": "listening",
                    "partial_text": "xem xét lại cái mạng lan",
                }
            )
        )
        # Wait briefly for async processing via ping barrier
        phone.sendall(encode_bt_frame({"cmd": "ping"}))
        assert _read_json_line(phone) == {"cmd": "pong"}
        assert controller.state == AppState.RECORDING
        assert any("xem xét lại cái mạng lan" in e.message for e in events)

        # 5. Consecutive inject_text calls preserve trailing space so words NEVER glue!
        phone.sendall(
            encode_bt_frame(
                {
                    "cmd": "inject_text",
                    "text": "xem xét lại cái mạng lan",
                    "auto_commands": True,
                }
            )
        )
        ack1 = _read_json_line(phone)
        assert ack1["cmd"] == "ack"
        assert ack1["ok"] is True
        assert ack1["text"] == "xem xét lại cái mạng lan "

        phone.sendall(
            encode_bt_frame(
                {
                    "cmd": "inject_text",
                    "text": "vì người dùng hay quên mật khẩu",
                    "auto_commands": True,
                }
            )
        )
        ack2 = _read_json_line(phone)
        assert ack2["cmd"] == "ack"
        assert ack2["ok"] is True
        assert "".join(injector.texts) == (
            "xem xét lại cái mạng lan vì người dùng hay quên mật khẩu "
        )

        # 6. Voice command via inject_text does NOT inject a trailing space
        phone.sendall(
            encode_bt_frame(
                {"cmd": "inject_text", "text": "xuống dòng", "auto_commands": True}
            )
        )
        ack_cmd = _read_json_line(phone)
        assert ack_cmd["cmd"] == "ack"
        assert ack_cmd["ok"] is True
        assert ack_cmd["action"] == "command"
        assert ack_cmd["command"] == "enter"
        assert injector.commands[-1] == VoiceCommand.ENTER

        # 7. Explicit inject_command
        phone.sendall(
            encode_bt_frame({"cmd": "inject_command", "command": "delete_word"})
        )
        ack_cmd2 = _read_json_line(phone)
        assert ack_cmd2["cmd"] == "ack"
        assert ack_cmd2["ok"] is True
        assert ack_cmd2["command"] == "delete_word"
        assert injector.commands[-1] == VoiceCommand.DELETE_WORD

        # 8. Start then stop pushes start_voice then finish_voice; cancel pushes cancel_voice
        assert controller.toggle_recording() == "recording"
        assert _read_json_line(phone) == {"cmd": "start_voice", "language": "vi"}
        assert controller.toggle_recording() == "transcribing"
        assert _read_json_line(phone) == {"cmd": "finish_voice"}
        controller.update_phone_status("idle")

        assert controller.toggle_recording() == "recording"
        assert _read_json_line(phone) == {"cmd": "start_voice", "language": "vi"}
        assert controller.cancel_recording() == "idle"
        assert _read_json_line(phone) == {"cmd": "cancel_voice"}

        # 9. Malformed JSON returns error frame without killing session
        phone.sendall(b"{broken-json\n")
        err_frame = _read_json_line(phone)
        assert err_frame["cmd"] == "error"
        assert err_frame["error"] == "invalid_frame"
        assert controller.is_phone_connected() is True
    finally:
        phone.close()

    # 10. Disconnect unregisters BT phone cleanly and flips active_source back to PC
    deadline = time.monotonic() + 2.0
    while controller.is_phone_connected() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert controller.is_phone_connected() is False
    assert controller.phone_transport == ""
    assert controller.get_status()["active_source"] == "pc"

    server.stop()
    assert server.is_running is False
    assert fake_sdp.delete_calls == 1


def test_bt_serve_client_socketpair_disconnect_cleanup() -> None:
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    server = DesktopBluetoothServer(target=controller)
    srv_sock, cli_sock = socket.socketpair()
    worker = threading.Thread(
        target=server.serve_client_socket,
        args=(srv_sock, "SocketPairPhone"),
        daemon=True,
    )
    worker.start()
    try:
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Pixel 9"}))
        resp = _read_json_line(cli_sock)
        assert resp["cmd"] == "welcome"
        assert controller.is_phone_connected() is True
        assert controller.phone_transport == "bluetooth"
        assert controller.phone_device_name == "Pixel 9"
    finally:
        cli_sock.close()

    worker.join(timeout=2.0)
    assert not worker.is_alive()
    assert controller.is_phone_connected() is False


def test_bt_phone_session_persists_past_35s_ttl_and_handles_push_failure() -> None:
    now = [100.0]
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Dự phòng PC")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto"),
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        clock=lambda: now[0],
    )

    pushed: list[tuple[str, str]] = []
    should_fail = [False]

    def _push(cmd: str, lang: str) -> bool:
        if should_fail[0]:
            return False
        pushed.append((cmd, lang))
        return True

    controller.register_phone(
        "Xiaomi BT", transport="bluetooth", send_command_fn=_push
    )
    assert controller.is_phone_connected() is True
    assert controller.phone_transport == "bluetooth"

    # Advance clock by 1 full hour (way past 35s LAN TTL): BT MUST remain connected!
    now[0] += 3600.0
    assert controller.is_phone_connected() is True
    assert controller.phone_device_name == "Xiaomi BT"

    # Stale LAN unregister must NOT tear down an active Bluetooth phone!
    assert controller.unregister_phone(transport="lan") is False
    assert controller.is_phone_connected() is True

    # Simulate Bluetooth link dropping right on push -> auto mode falls back seamlessly to PC mic!
    should_fail[0] = True
    state = controller.toggle_recording()
    assert controller.is_phone_connected() is False
    assert controller.phone_transport == ""
    assert state == "recording"
    assert recorder.start_calls == 1
    assert controller.cancel_recording() == "idle"

    # In explicit mic_source="phone", push failure enters ERROR cleanly
    controller.set_mic_source("phone", persist=False)
    controller.register_phone(
        "Xiaomi BT", transport="bluetooth", send_command_fn=_push
    )
    assert controller.toggle_recording() == "error"
    assert controller.is_phone_connected() is False
    assert "Mất kết nối" in controller.last_error


def test_bt_server_live_windows_rfcomm_sdp_lifecycle() -> None:
    """Exercise real Windows Winsock RFCOMM bind + WSASetServiceW register/delete."""
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    server = DesktopBluetoothServer(target=controller)
    started = server.start()
    if started:
        try:
            assert server.is_running is True
            assert server.rfcomm_channel > 0
            assert server.sdp_register_rc == 0
        finally:
            server.stop()
        assert server.is_running is False
        assert server.sdp_delete_rc == 0
    else:
        assert server.is_running is False
