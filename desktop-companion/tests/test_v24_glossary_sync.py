"""Unit & integration tests for v2.4.0 Portable Glossary Sync (BT + LAN) & iPhone PWA."""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from typing import Any, Callable, Mapping
import urllib.error
import urllib.request

import pytest

from pockethid_desktop import __version__
from pockethid_desktop.bt_server import DesktopBluetoothServer, encode_bt_frame
from pockethid_desktop.iphone_pwa import render_iphone_pwa_html
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER


def _read_json_line(sock: socket.socket, timeout: float = 3.0) -> dict[str, Any]:
    sock.settimeout(timeout)
    buf = bytearray()
    while True:
        chunk = sock.recv(1)
        if not chunk:
            raise EOFError("Socket closed before newline")
        if chunk == b"\n":
            return json.loads(buf.decode("utf-8"))
        buf.extend(chunk)


def _request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | bytes | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, Any]]:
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
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class _FakeGlossaryTarget:
    """Minimal standalone target implementing BT/LAN bridge + v2.4.0 glossary contract."""

    def __init__(
        self,
        *,
        glossary: dict[str, Any] | None = None,
        with_telemetry: bool = True,
        raise_on_get: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._with_telemetry = with_telemetry
        self._raise_on_get = raise_on_get
        self.phone_connected = False
        self.device_name = ""
        self.glossary: dict[str, Any] = glossary or {
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["Tiny LLM", "Context Window"],
            "user_aliases": {"pốc két": "PocketHID"},
            "updated_at": 1_700_000_100,
        }

    def get_status(self) -> dict[str, Any]:
        return {"state": "idle", "language": "vi", "version": __version__}

    def toggle_recording(self) -> str:
        return "recording"

    def start_recording(self) -> str:
        return "recording"

    def stop_recording(self) -> str:
        return "transcribing"

    def register_phone(
        self,
        device_name: str = "Android Phone",
        *,
        transport: str = "bluetooth",
        send_command_fn: Callable[[str, str], bool] | None = None,
    ) -> dict[str, Any]:
        del transport, send_command_fn
        self.phone_connected = True
        self.device_name = device_name
        return {"language": "vi", "device_name": device_name}

    def unregister_phone(self, *, transport: str | None = None) -> bool:
        del transport
        self.phone_connected = False
        return True

    def poll_phone_command(self, timeout_s: float = 20.0) -> dict[str, Any]:
        del timeout_s
        return {"command": "noop"}

    def update_phone_status(
        self, state: str, partial_text: str = "", error: str = ""
    ) -> dict[str, Any]:
        del partial_text, error
        return {"state": state}

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        del auto_commands
        return {"action": "text", "text": text}

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        return {"action": "command", "command": command_name}

    def get_pc_telemetry_payload(self) -> dict[str, Any]:
        if not self._with_telemetry:
            raise RuntimeError("telemetry disabled")
        return {"cmd": "pc_telemetry", "app_ram_mb": 42.0}

    def _copy_glossary_unlocked(self) -> dict[str, Any]:
        return {
            "glossary_enabled": bool(self.glossary["glossary_enabled"]),
            "domain_context_enabled": bool(self.glossary["domain_context_enabled"]),
            "user_keywords": list(self.glossary["user_keywords"]),
            "user_aliases": dict(self.glossary["user_aliases"]),
            "updated_at": int(self.glossary["updated_at"]),
        }

    def get_glossary_sync_payload(self) -> dict[str, Any]:
        if self._raise_on_get:
            raise RuntimeError("simulated glossary read failure")
        with self._lock:
            return self._copy_glossary_unlocked()

    def merge_glossary_sync(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload.get("user_keywords", []), list):
            raise ValueError("user_keywords must be a list")
        if not isinstance(payload.get("user_aliases", {}), dict):
            raise TypeError("user_aliases must be a dict")
        incoming_ts = payload.get("updated_at")
        if isinstance(incoming_ts, bool) or not isinstance(incoming_ts, int):
            raise ValueError("updated_at must be an integer")

        with self._lock:
            local_ts = int(self.glossary["updated_at"])
            if incoming_ts < local_ts:
                return {"action": "keep_local", "glossary": self._copy_glossary_unlocked()}
            if incoming_ts == local_ts:
                return {"action": "in_sync", "glossary": self._copy_glossary_unlocked()}
            self.glossary = {
                "glossary_enabled": bool(payload.get("glossary_enabled", True)),
                "domain_context_enabled": bool(
                    payload.get("domain_context_enabled", True)
                ),
                "user_keywords": [str(x) for x in payload.get("user_keywords", [])],
                "user_aliases": {
                    str(k): str(v) for k, v in payload.get("user_aliases", {}).items()
                },
                "updated_at": incoming_ts,
            }
            return {
                "action": "updated",
                "glossary": self._copy_glossary_unlocked(),
            }


class _FakeNoGlossaryTarget:
    """Minimal target lacking glossary methods to assert 501 / unsupported handling."""

    def get_status(self) -> dict[str, Any]:
        return {"state": "idle", "language": "vi"}

    def toggle_recording(self) -> str:
        return "recording"

    def start_recording(self) -> str:
        return "recording"

    def stop_recording(self) -> str:
        return "transcribing"

    def register_phone(self, device_name: str = "Android Phone", **_kw: Any) -> dict[str, Any]:
        return {"language": "vi", "device_name": device_name}

    def unregister_phone(self, *, transport: str | None = None) -> bool:
        del transport
        return True

    def poll_phone_command(self, timeout_s: float = 20.0) -> dict[str, Any]:
        del timeout_s
        return {"command": "noop"}

    def update_phone_status(
        self, state: str, partial_text: str = "", error: str = ""
    ) -> dict[str, Any]:
        del partial_text, error
        return {"state": state}

    def inject_remote_text(
        self, text: str, auto_commands: bool = True
    ) -> dict[str, Any]:
        del auto_commands
        return {"action": "text", "text": text}

    def inject_remote_command(self, command_name: str) -> dict[str, Any]:
        return {"action": "command", "command": command_name}


def test_bt_server_glossary_handshake_merge_and_live_push() -> None:
    target = _FakeGlossaryTarget()
    server = DesktopBluetoothServer(target=target)

    # Safe no-op when no phone is connected
    assert server.push_glossary_sync(target.get_glossary_sync_payload()) is False

    srv_sock, cli_sock = socket.socketpair()
    worker = threading.Thread(
        target=server.serve_client_socket,
        args=(srv_sock, "Pixel 9"),
        daemon=True,
    )
    worker.start()
    try:
        # 1. hello pushes welcome -> pc_telemetry -> initial sync_glossary
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Pixel 9"}))
        welcome = _read_json_line(cli_sock)
        assert welcome == {"cmd": "welcome", "language": "vi", "version": __version__}

        telem = _read_json_line(cli_sock)
        assert telem["cmd"] == "pc_telemetry"

        initial_glossary = _read_json_line(cli_sock)
        assert initial_glossary == {
            "cmd": "sync_glossary",
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["Tiny LLM", "Context Window"],
            "user_aliases": {"pốc két": "PocketHID"},
            "updated_at": 1_700_000_100,
        }

        # 2. Older incoming sync_glossary triggers keep_local reply frame
        cli_sock.sendall(
            encode_bt_frame(
                {
                    "cmd": "sync_glossary",
                    "glossary_enabled": False,
                    "domain_context_enabled": False,
                    "user_keywords": ["Old"],
                    "user_aliases": {},
                    "updated_at": 1_700_000_050,
                }
            )
        )
        reply_local = _read_json_line(cli_sock)
        assert reply_local["cmd"] == "sync_glossary"
        assert reply_local["updated_at"] == 1_700_000_100
        assert reply_local["user_keywords"] == ["Tiny LLM", "Context Window"]

        # 3. Equal incoming sync_glossary returns ack in_sync
        cli_sock.sendall(
            encode_bt_frame(
                {
                    "cmd": "sync_glossary",
                    "glossary_enabled": True,
                    "domain_context_enabled": True,
                    "user_keywords": ["Tiny LLM", "Context Window"],
                    "user_aliases": {"pốc két": "PocketHID"},
                    "updated_at": 1_700_000_100,
                }
            )
        )
        ack_sync = _read_json_line(cli_sock)
        assert ack_sync == {
            "cmd": "ack",
            "ok": True,
            "action": "in_sync",
            "updated_at": 1_700_000_100,
        }

        # 4. Newer incoming sync_glossary updates PC and returns ack updated
        cli_sock.sendall(
            encode_bt_frame(
                {
                    "cmd": "sync_glossary",
                    "glossary_enabled": True,
                    "domain_context_enabled": False,
                    "user_keywords": ["PocketHID", "Whisper"],
                    "user_aliases": {"uýt xơ": "Whisper"},
                    "updated_at": 1_700_000_200,
                }
            )
        )
        ack_updated = _read_json_line(cli_sock)
        assert ack_updated == {
            "cmd": "ack",
            "ok": True,
            "action": "updated",
            "updated_at": 1_700_000_200,
        }
        assert target.glossary["user_keywords"] == ["PocketHID", "Whisper"]
        assert target.glossary["domain_context_enabled"] is False

        # 5. Live push_glossary_sync sends sync_glossary frame immediately
        pushed_payload = {
            "cmd": "should_be_overridden",
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["Live Push"],
            "user_aliases": {"lai": "live"},
            "updated_at": 1_700_000_300,
        }
        assert server.push_glossary_sync(pushed_payload) is True
        live_frame = _read_json_line(cli_sock)
        assert live_frame == {
            "cmd": "sync_glossary",
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["Live Push"],
            "user_aliases": {"lai": "live"},
            "updated_at": 1_700_000_300,
        }
    finally:
        cli_sock.close()

    worker.join(timeout=2.0)
    assert not worker.is_alive()
    # After disconnect, _active_send_frame is cleared and push_glossary_sync is a safe no-op
    assert server.push_glossary_sync(target.get_glossary_sync_payload()) is False


def test_bt_server_glossary_errors_never_break_handshake_or_session() -> None:
    target = _FakeGlossaryTarget(with_telemetry=False, raise_on_get=True)
    server = DesktopBluetoothServer(target=target)
    srv_sock, cli_sock = socket.socketpair()
    worker = threading.Thread(
        target=server.serve_client_socket,
        args=(srv_sock, "Pixel Error"),
        daemon=True,
    )
    worker.start()
    try:
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Pixel"}))
        assert _read_json_line(cli_sock)["cmd"] == "welcome"

        # Ping proves no stray broken frame blocked handshake
        cli_sock.sendall(encode_bt_frame({"cmd": "ping"}))
        assert _read_json_line(cli_sock) == {"cmd": "pong"}

        # Invalid sync_glossary returns ack ok=False without killing session
        cli_sock.sendall(
            encode_bt_frame({"cmd": "sync_glossary", "updated_at": "bad-ts"})
        )
        err_ack = _read_json_line(cli_sock)
        assert err_ack["cmd"] == "ack"
        assert err_ack["ok"] is False
    finally:
        cli_sock.close()
    worker.join(timeout=2.0)
    assert not worker.is_alive()


def test_lan_server_glossary_get_and_post_endpoints() -> None:
    token = "0123456789abcdef0123456789abcdef"
    target = _FakeGlossaryTarget()

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token, target=target
    ) as server:
        base_url = f"http://127.0.0.1:{server.port}"
        headers = {TOKEN_HEADER: token}

        # 1. Missing / wrong token -> 401
        st, body = _request_json(f"{base_url}/glossary")
        assert st == 401
        assert body["ok"] is False

        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers={TOKEN_HEADER: "wrong"},
            payload={"updated_at": 1_700_000_500},
        )
        assert st == 401
        assert body["ok"] is False

        # 2. GET /glossary with valid token -> 200
        st, body = _request_json(f"{base_url}/glossary", headers=headers)
        assert st == 200
        assert body == {
            "ok": True,
            "glossary_enabled": True,
            "domain_context_enabled": True,
            "user_keywords": ["Tiny LLM", "Context Window"],
            "user_aliases": {"pốc két": "PocketHID"},
            "updated_at": 1_700_000_100,
        }

        # 3. POST /glossary invalid payload -> 400
        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers=headers,
            payload={"user_keywords": "not-a-list", "updated_at": 1_700_000_500},
        )
        assert st == 400
        assert body["ok"] is False

        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers=headers,
            payload={"user_aliases": ["bad"], "updated_at": 1_700_000_500},
        )
        assert st == 400
        assert body["ok"] is False

        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers=headers,
        )
        assert st == 400
        assert body["error"] == "missing_body"

        # 4. POST /glossary valid newer payload -> 200 updated
        new_glossary = {
            "glossary_enabled": True,
            "domain_context_enabled": False,
            "user_keywords": ["PocketHID", "Safari PWA"],
            "user_aliases": {"sa pha ri": "Safari"},
            "updated_at": 1_700_000_500,
        }
        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers=headers,
            payload=new_glossary,
        )
        assert st == 200
        assert body == {"ok": True, "action": "updated", "glossary": new_glossary}

        # 5. GET /glossary reflects updated payload
        st, body = _request_json(f"{base_url}/glossary", headers=headers)
        assert st == 200
        assert body == {"ok": True, **new_glossary}


def test_lan_server_glossary_unsupported_returns_501() -> None:
    token = "fedcba9876543210fedcba9876543210"
    target = _FakeNoGlossaryTarget()

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token, target=target
    ) as server:
        base_url = f"http://127.0.0.1:{server.port}"
        headers = {TOKEN_HEADER: token}

        st, body = _request_json(f"{base_url}/glossary", headers=headers)
        assert st == 501
        assert body == {"ok": False, "error": "glossary_unsupported"}

        st, body = _request_json(
            f"{base_url}/glossary",
            method="POST",
            headers=headers,
            payload={"updated_at": 1_700_000_100},
        )
        assert st == 501
        assert body == {"ok": False, "error": "glossary_unsupported"}


def test_iphone_pwa_v24_human_control_and_glossary_editor() -> None:
    html_text = render_iphone_pwa_html(
        pc_name='My <PC> & "Desk"',
        version="2.4.0<x>",
    ).decode("utf-8")

    # pauseSelect options & default 0 (Human Control manual mode)
    assert 'id="pauseSelect"' in html_text
    assert '<option value="1500">Tự gửi 1.5s</option>' in html_text
    assert '<option value="3000">Tự gửi 3.0s</option>' in html_text
    assert '<option value="5000">Tự gửi 5.0s</option>' in html_text
    assert '<option value="0" selected>Thủ công (không tự gửi)</option>' in html_text

    # In-PWA Glossary editor card inside tab-keys above reauthBtn
    card_idx = html_text.index("Từ điển &amp; Ngữ cảnh PC")
    keys_idx = html_text.index('id="tab-keys"')
    reauth_idx = html_text.index('id="reauthBtn"')
    assert keys_idx < card_idx < reauth_idx

    assert 'id="glossaryEnabled"' in html_text
    assert 'id="domainContextEnabled"' in html_text
    assert 'id="glossaryKeywords"' in html_text
    assert 'id="glossaryAliases"' in html_text
    assert "Tự sửa từ nghe nhầm 0 ms" in html_text
    assert "Nhớ ngữ cảnh cửa sổ &amp; 3 câu" in html_text
    assert "Lưu &amp; Đồng bộ PC" in html_text

    # /glossary API calls present (GET + POST)
    assert 'api("/glossary", "GET")' in html_text
    assert 'api("/glossary", "POST", payload)' in html_text
    assert "Math.floor(Date.now() / 1000)" in html_text

    # Escaped regex/newline literals in JS (no raw newline inside regex literals)
    assert "split(/[,\\n]+/)" in html_text
    assert "split(/\\r?\\n/)" in html_text
    assert '.join("\\n")' in html_text

    # Proper HTML escaping & zero external CDN links
    assert "My &lt;PC&gt; &amp; &quot;Desk&quot;" in html_text
    assert "2.4.0&lt;x&gt;" in html_text
    assert "<script>alert" not in html_text
    assert re.search(r"https?://", html_text) is None
