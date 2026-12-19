"""Integration tests for DesktopLanServer HTTP endpoints, phone bridge, and UDP discovery."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop import __version__
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import (
    DISCOVERY_PROBE_MESSAGE,
    DesktopLanServer,
    LanDiscoveryResponder,
    MAX_BODY_BYTES,
    TOKEN_HEADER,
)
from pockethid_desktop.voice_commands import VoiceCommand


def _request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, object] | bytes | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, object]]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if isinstance(payload, bytes):
        data = payload
        req_headers.setdefault("Content-Type", "application/json")
    elif payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json; charset=utf-8"

    request = urllib.request.Request(
        url, data=data, headers=req_headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
    except urllib.error.HTTPError as exc:
        body = json.loads(exc.read().decode("utf-8"))
        return exc.code, body


def test_lan_server_rejects_empty_token() -> None:
    controller = DesktopCompanionController(
        config=DesktopConfig(),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    with pytest.raises(ValueError, match="token"):
        DesktopLanServer(host="127.0.0.1", port=0, token="", target=controller)


def test_lan_server_auth_and_endpoints_end_to_end() -> None:
    token = "0123456789abcdef0123456789abcdef"
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="Xin chào từ micro PC")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token),
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
    )

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token, target=controller
    ) as server:
        base_url = f"http://127.0.0.1:{server.port}"
        auth_headers = {TOKEN_HEADER: token}

        # 1. Missing or invalid token -> 401 on EVERY endpoint (existing + /phone/*)
        status, body = _request_json(f"{base_url}/health")
        assert status == 401
        assert body["ok"] is False

        status, body = _request_json(
            f"{base_url}/trigger/toggle",
            method="POST",
            headers={TOKEN_HEADER: "wrong-token"},
        )
        assert status == 401

        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers={TOKEN_HEADER: "wrong-token"},
            payload={"text": "hack"},
        )
        assert status == 401

        for path, method, body_payload in (
            ("/phone/register", "POST", {"device_name": "Evil"}),
            ("/phone/unregister", "POST", None),
            ("/phone/poll?timeout=1", "GET", None),
            ("/phone/status", "POST", {"state": "idle"}),
        ):
            st, res = _request_json(
                f"{base_url}{path}",
                method=method,
                headers={TOKEN_HEADER: "wrong-token"},
                payload=body_payload,
            )
            assert st == 401, f"Expected 401 on {path}, got {st}"
            assert res["ok"] is False

        # 2. GET /health
        status, body = _request_json(f"{base_url}/health", headers=auth_headers)
        assert status == 200
        assert body["ok"] is True
        assert body["state"] == "idle"
        assert body["language"] == "vi"
        assert body["backend"] == "fake-stt"
        assert body["phone_connected"] is False
        assert body["mic_source"] == "auto"
        assert body["active_source"] == "pc"

        # 3. POST /trigger/start -> RECORDING, then /trigger/stop -> TRANSCRIBING -> IDLE
        status, body = _request_json(
            f"{base_url}/trigger/start", method="POST", headers=auth_headers
        )
        assert status == 200
        assert body == {"ok": True, "state": "recording"}

        status, body = _request_json(
            f"{base_url}/trigger/stop", method="POST", headers=auth_headers
        )
        assert status == 200
        assert body == {"ok": True, "state": "transcribing"}
        assert controller.wait_until_idle(timeout=3.0)
        assert injector.texts == ["Xin chào từ micro PC "]

        # 4. POST /trigger/toggle starts and stops cleanly
        status, body = _request_json(
            f"{base_url}/trigger/toggle", method="POST", headers=auth_headers
        )
        assert status == 200
        assert body["state"] == "recording"

        status, body = _request_json(
            f"{base_url}/trigger/toggle", method="POST", headers=auth_headers
        )
        assert status == 200
        assert body["state"] == "transcribing"
        assert controller.wait_until_idle(timeout=3.0)
        assert len(injector.texts) == 2

        # 5. POST /inject/text injects Vietnamese Unicode text directly from phone mic
        vi_text = "Tiếng Việt có dấu ư ơ đ — gửi trực tiếp từ điện thoại!"
        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers=auth_headers,
            payload={"text": vi_text, "auto_commands": True},
        )
        assert status == 200
        assert body == {
            "ok": True,
            "action": "text",
            "text": vi_text + " ",
            "ai_edited": False,
        }
        assert injector.texts[-1] == vi_text + " "

        # 6. POST /inject/text with auto_commands=True triggers voice command
        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers=auth_headers,
            payload={"text": "xuống dòng", "auto_commands": True},
        )
        assert status == 200
        assert body["action"] == "command"
        assert body["command"] == "enter"
        assert injector.commands[-1] == VoiceCommand.ENTER

        # 7. POST /inject/text with auto_commands=False types command phrase literally
        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers=auth_headers,
            payload={"text": "xuống dòng", "auto_commands": False},
        )
        assert status == 200
        assert body == {
            "ok": True,
            "action": "text",
            "text": "xuống dòng ",
            "ai_edited": False,
        }
        assert injector.texts[-1] == "xuống dòng "

        # 8. POST /inject/command valid & invalid
        status, body = _request_json(
            f"{base_url}/inject/command",
            method="POST",
            headers=auth_headers,
            payload={"command": "delete_word"},
        )
        assert status == 200
        assert body == {"ok": True, "action": "command", "command": "delete_word"}
        assert injector.commands[-1] == VoiceCommand.DELETE_WORD

        status, body = _request_json(
            f"{base_url}/inject/command",
            method="POST",
            headers=auth_headers,
            payload={"command": "not_a_real_command"},
        )
        assert status == 400
        assert body["error"] == "invalid_command"

        # 9. Oversized payload (> 16,384 bytes) -> 413 Payload Too Large
        oversized = json.dumps({"text": "x" * (MAX_BODY_BYTES + 200)}).encode("utf-8")
        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers=auth_headers,
            payload=oversized,
        )
        assert status == 413
        assert body["error"] == "payload_too_large"

        # 10. Invalid JSON & unknown route
        status, body = _request_json(
            f"{base_url}/inject/text",
            method="POST",
            headers=auth_headers,
            payload=b"{broken",
        )
        assert status == 400
        assert body["error"] == "invalid_json"

        status, body = _request_json(
            f"{base_url}/does-not-exist", headers=auth_headers
        )
        assert status == 404
        assert body["error"] == "not_found"


def test_lan_server_phone_bridge_endpoints_end_to_end() -> None:
    token = "fedcba9876543210fedcba9876543210"
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token, mic_source="auto"),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token, target=controller
    ) as server:
        base_url = f"http://127.0.0.1:{server.port}"
        headers = {TOKEN_HEADER: token}

        # 1. Register phone
        st, body = _request_json(
            f"{base_url}/phone/register",
            method="POST",
            headers=headers,
            payload={"device_name": "Pixel 9 Pro"},
        )
        assert st == 200
        assert body["ok"] is True
        assert body["language"] == "vi"
        assert body["mic_source"] == "auto"
        assert body["device_name"] == "Pixel 9 Pro"

        # /health reflects connected phone & active_source == "phone"
        st, health = _request_json(f"{base_url}/health", headers=headers)
        assert st == 200
        assert health["phone_connected"] is True
        assert health["phone_device"] == "Pixel 9 Pro"
        assert health["active_source"] == "phone"

        # 2. Start HTTP long-poll in background, wake instantaneously via controller.toggle_recording()
        poll_resp: list[tuple[int, dict[str, object]]] = []

        def _do_poll() -> None:
            poll_resp.append(
                _request_json(
                    f"{base_url}/phone/poll?timeout=15",
                    method="GET",
                    headers=headers,
                    timeout=5.0,
                )
            )

        t = threading.Thread(target=_do_poll, daemon=True)
        t.start()
        time.sleep(0.05)

        t0 = time.perf_counter()
        assert controller.toggle_recording() == "recording"
        t.join(timeout=2.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert len(poll_resp) == 1
        assert poll_resp[0][0] == 200
        assert poll_resp[0][1] == {"ok": True, "command": "start_voice", "language": "vi"}
        assert elapsed_ms < 500.0

        # 3. Live phone status updates
        st, body = _request_json(
            f"{base_url}/phone/status",
            method="POST",
            headers=headers,
            payload={"state": "listening", "partial_text": "Xin chào Việt Nam"},
        )
        assert st == 200
        assert body["ok"] is True
        assert controller.state == AppState.RECORDING

        st, body = _request_json(
            f"{base_url}/phone/status",
            method="POST",
            headers=headers,
            payload={"state": "invalid_state"},
        )
        assert st == 400
        assert body["error"] == "invalid_phone_state"

        # Invalid poll timeout query param -> 400
        st, body = _request_json(
            f"{base_url}/phone/poll?timeout=abc",
            method="GET",
            headers=headers,
        )
        assert st == 400
        assert body["error"] == "invalid_timeout"

        # 4. Unregister wakes any active long-poll immediately with "noop"
        poll_resp.clear()
        t2 = threading.Thread(target=_do_poll, daemon=True)
        t2.start()
        time.sleep(0.05)

        st, body = _request_json(
            f"{base_url}/phone/unregister",
            method="POST",
            headers=headers,
        )
        assert st == 200
        assert body == {"ok": True}
        t2.join(timeout=2.0)

        assert len(poll_resp) == 1
        assert poll_resp[0][0] == 200
        assert poll_resp[0][1]["command"] == "noop"
        assert controller.is_phone_connected() is False


def test_udp_lan_discovery_responder_never_leaks_token() -> None:
    secret_token = "deadbeef01234567deadbeef01234567"
    with LanDiscoveryResponder(
        lan_port=8765,
        discovery_port=0,
        bind_host="127.0.0.1",
        hostname="WORKSTATION-TEST",
    ) as responder:
        assert responder.is_running is True
        assert responder.port > 0

        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.settimeout(2.0)
        try:
            # Junk packet should be ignored cleanly without crashing responder
            client.sendto(b"RANDOM_NOISE", ("127.0.0.1", responder.port))

            # Valid discovery probe gets JSON reply
            client.sendto(DISCOVERY_PROBE_MESSAGE, ("127.0.0.1", responder.port))
            raw_reply, _addr = client.recvfrom(1024)
            text_reply = raw_reply.decode("utf-8")
            parsed = json.loads(text_reply)
        finally:
            client.close()

        assert parsed == {
            "app": "PocketHID-Desktop",
            "name": "WORKSTATION-TEST",
            "port": 8765,
            "version": __version__,
        }
        assert "token" not in text_reply.lower()
        assert secret_token not in text_reply
