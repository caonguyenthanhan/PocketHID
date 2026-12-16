"""Integration tests for DesktopLanServer HTTP endpoints and security guards."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import DesktopLanServer, MAX_BODY_BYTES, TOKEN_HEADER
from pockethid_desktop.voice_commands import VoiceCommand


def _request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, object] | bytes | None = None,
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
        with urllib.request.urlopen(request, timeout=3.0) as resp:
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

        # 1. Missing or invalid token -> 401 on EVERY endpoint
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

        # 2. GET /health
        status, body = _request_json(f"{base_url}/health", headers=auth_headers)
        assert status == 200
        assert body["ok"] is True
        assert body["state"] == "idle"
        assert body["language"] == "vi"
        assert body["backend"] == "fake-stt"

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
        assert injector.texts == ["Xin chào từ micro PC"]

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
        assert body == {"ok": True, "action": "text", "text": vi_text}
        assert injector.texts[-1] == vi_text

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
        assert body == {"ok": True, "action": "text", "text": "xuống dòng"}
        assert injector.texts[-1] == "xuống dòng"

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
