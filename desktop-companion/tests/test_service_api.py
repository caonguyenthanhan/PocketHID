"""Comprehensive unit & loopback integration tests for PocketHID Desktop v3.0.0 service_api."""

from __future__ import annotations

import ast
import base64
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.request

import pytest
import uvicorn

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop import __version__
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig, load_config, save_config
from pockethid_desktop.context_glossary import (
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
)
from pockethid_desktop.service_api import (
    SERVICE_TOKEN_HEADER,
    ServiceEventHub,
    create_service_app,
)
from pockethid_desktop.transcript_history import TranscriptHistory
from pockethid_desktop.usage_stats import UsageStatsTracker


def _parse_sse_events(raw_lines: list[str]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in raw_lines:
        stripped = line.rstrip("\r\n")
        if not stripped:
            if cur:
                if "data" in cur:
                    cur["data"] = json.loads(cur["data"])
                events.append(cur)
                cur = {}
            continue
        if stripped.startswith("id:"):
            cur["id"] = int(stripped[3:].strip())
        elif stripped.startswith("event:"):
            cur["event"] = stripped[6:].strip()
        elif stripped.startswith("data:"):
            cur["data"] = stripped[5:].strip()
    return events


def _http_request(
    port: int,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any] | None]:
    headers: dict[str, str] = {}
    if token is not None:
        headers[SERVICE_TOKEN_HEADER] = token
    if extra_headers:
        headers.update(extra_headers)
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        ctype = resp_headers.get("content-type", "")
        parsed = json.loads(raw) if (raw and "application/json" in ctype) else None
        return resp.status, resp_headers, parsed
    finally:
        conn.close()


class _LiveServiceServer:
    """Runs FastAPI app on a real ephemeral 127.0.0.1:0 uvicorn socket in a thread."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(128)
        self.port = int(self.sock.getsockname()[1])
        cfg = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=self.port,
            log_config=None,
            access_log=False,
            lifespan="on",
        )
        self.server = uvicorn.Server(cfg)
        self.server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._thread = threading.Thread(
            target=self.server.run,
            kwargs={"sockets": [self.sock]},
            daemon=True,
        )

    def __enter__(self) -> "_LiveServiceServer":
        self._thread.start()
        deadline = time.monotonic() + 5.0
        while not self.server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert self.server.started, "uvicorn test server failed to start"
        return self

    def __exit__(self, *_: object) -> None:
        event_hub = getattr(self.app.state, "event_hub", None)
        if event_hub is not None:
            event_hub.shutdown()
        self.server.should_exit = True
        self._thread.join(timeout=5.0)
        try:
            self.sock.close()
        except OSError:
            pass


@pytest.fixture
def service_env(tmp_path: Path) -> dict[str, Any]:
    token = secrets.token_hex(16)
    cfg_path = tmp_path / "desktop_config.json"
    log_path = tmp_path / "desktop.log"
    csv_path = tmp_path / "pockethid_usage_stats.csv"
    stats_path = tmp_path / "usage_stats.json"
    hist_path = tmp_path / "recent_transcripts.json"

    cfg = DesktopConfig(lan_token="1" * 32, lan_enabled=True, lan_port=8765)
    save_config(cfg, config_path=cfg_path)

    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine()
    injector = FakeTextInjector()
    stats = UsageStatsTracker(stats_path=stats_path)
    history = TranscriptHistory(history_path=hist_path)
    controller = DesktopCompanionController(
        config=cfg,
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        usage_stats=stats,
        transcript_history=history,
        config_path=cfg_path,
    )

    state = {
        "lan_running": True,
        "rotated_tokens": [],
        "startup_enabled": False,
        "glossary_pushes": [],
    }
    controller.set_glossary_push_provider(
        lambda payload: (state["glossary_pushes"].append(payload) or True)
    )

    def _toggle_lan(enabled: bool) -> bool:
        state["lan_running"] = bool(enabled)
        controller.config.set_lan_enabled(bool(enabled))
        save_config(controller.config, config_path=cfg_path)
        return bool(state["lan_running"])

    def _rotate_token(new_token: str) -> None:
        state["rotated_tokens"].append(new_token)

    def _get_startup() -> bool:
        return bool(state["startup_enabled"])

    def _set_startup(enabled: bool) -> bool:
        state["startup_enabled"] = bool(enabled)
        return True

    hub = ServiceEventHub()
    app = create_service_app(
        controller=controller,
        service_token=token,
        event_hub=hub,
        is_lan_running=lambda: bool(state["lan_running"]),
        get_lan_port=lambda: 8765,
        on_toggle_lan=_toggle_lan,
        on_rotate_token=_rotate_token,
        config_path=cfg_path,
        log_path=log_path,
        stats_export_path=csv_path,
        heartbeat_interval_s=0.15,
        startup_get_fn=_get_startup,
        startup_set_fn=_set_startup,
        list_audio_devices_fn=lambda: [(0, "Built-in Mic"), (1, "USB Headset")],
        get_bt_mac_fn=lambda: "AA:BB:CC:DD:EE:FF",
        get_lan_ip_fn=lambda: "192.168.1.50",
        get_pc_name_fn=lambda: "TEST-PC",
    )

    with _LiveServiceServer(app) as srv:
        yield {
            "port": srv.port,
            "token": token,
            "controller": controller,
            "recorder": recorder,
            "injector": injector,
            "hub": hub,
            "state": state,
            "cfg_path": cfg_path,
            "log_path": log_path,
            "csv_path": csv_path,
        }


# ---------------------------------------------------------------------------
# 1. Architectural Invariants
# ---------------------------------------------------------------------------


def test_service_api_has_no_forbidden_ui_imports_or_sys_exit() -> None:
    src_path = (
        Path(__file__).resolve().parents[1] / "src" / "pockethid_desktop" / "service_api.py"
    )
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    forbidden_modules = {"tkinter", "pystray", "ui_tray"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                assert root not in forbidden_modules, f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            parts = set(node.module.split("."))
            assert parts.isdisjoint(forbidden_modules), f"Forbidden import from: {node.module}"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "sys"
                and node.func.attr == "exit"
            ):
                pytest.fail("service_api.py must never call sys.exit()")


def test_create_service_app_rejects_empty_token() -> None:
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    with pytest.raises(ValueError, match="service_token"):
        create_service_app(controller=controller, service_token="   ")


# ---------------------------------------------------------------------------
# 2. Auth & CORS Enforcement
# ---------------------------------------------------------------------------


def test_auth_required_on_all_api_endpoints(service_env: dict[str, Any]) -> None:
    port = service_env["port"]
    checks = [
        ("GET", "/api/health"),
        ("GET", "/api/state"),
        ("GET", "/api/pairing?mode=android"),
        ("POST", "/api/pairing/rotate-token"),
        ("POST", "/api/lan"),
        ("POST", "/api/action/toggle-record"),
        ("GET", "/api/audio-devices"),
        ("GET", "/api/glossary"),
        ("GET", "/api/history"),
        ("DELETE", "/api/history"),
        ("GET", "/api/stats"),
        ("GET", "/api/events?from=0"),
    ]
    for method, path in checks:
        st_missing, _, body_missing = _http_request(port, method, path, token=None)
        assert st_missing == 401, f"{method} {path} should reject missing token"
        assert body_missing == {"ok": False, "error": "unauthorized"}

        st_bad, _, body_bad = _http_request(port, method, path, token="wrong-token")
        assert st_bad == 401, f"{method} {path} should reject wrong token"
        assert body_bad == {"ok": False, "error": "unauthorized"}


def test_cors_allows_only_tauri_and_loopback_origins(service_env: dict[str, Any]) -> None:
    port = service_env["port"]
    token = service_env["token"]

    allowed_origins = (
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
    for origin in allowed_origins:
        st, headers, _ = _http_request(
            port,
            "OPTIONS",
            "/api/health",
            extra_headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": SERVICE_TOKEN_HEADER,
            },
        )
        assert st == 200, f"Preflight failed for {origin}"
        assert headers.get("access-control-allow-origin") == origin

    # Even 401 responses carry CORS header for allowed origins
    st_401, h_401, _ = _http_request(
        port,
        "GET",
        "/api/health",
        token="bad",
        extra_headers={"Origin": "http://localhost:5173"},
    )
    assert st_401 == 401
    assert h_401.get("access-control-allow-origin") == "http://localhost:5173"

    # Untrusted origins are rejected from CORS
    for evil in ("https://evil.example.com", "http://localhost.evil.com", "http://192.168.1.9:5173"):
        st_evil, h_evil, _ = _http_request(
            port,
            "GET",
            "/api/health",
            token=token,
            extra_headers={"Origin": evil},
        )
        assert st_evil == 200
        assert "access-control-allow-origin" not in h_evil


# ---------------------------------------------------------------------------
# 3. Full REST Endpoint Contract Verification
# ---------------------------------------------------------------------------


def test_health_state_pairing_rotate_and_lan_endpoints(service_env: dict[str, Any]) -> None:
    port = service_env["port"]
    token = service_env["token"]
    cfg_path: Path = service_env["cfg_path"]

    st, _, health = _http_request(port, "GET", "/api/health", token=token)
    assert st == 200 and health is not None
    assert health["ok"] is True
    assert health["version"] == __version__
    assert health["service_pid"] == os.getpid()
    assert health["uptime_s"] >= 0.0

    st, _, state = _http_request(port, "GET", "/api/state", token=token)
    assert st == 200 and state is not None
    for key in (
        "status",
        "config",
        "lan",
        "pairing",
        "stats",
        "glossary",
        "history",
        "log_path",
        "log_dir",
        "audio_devices",
        "models",
    ):
        assert key in state, f"Missing key {key} in /api/state"
    assert state["audio_devices"] == ["Built-in Mic", "USB Headset"]
    assert state["lan"]["ip"] == "192.168.1.50"
    assert state["lan"]["running"] is True
    assert state["config"]["api_key"] == ""
    assert state["config"]["startup_enabled"] is False
    assert "whisper" in state["models"] and "tiny_ai" in state["models"]

    # Android pairing QR
    st, _, p_android = _http_request(port, "GET", "/api/pairing?mode=android", token=token)
    assert st == 200 and p_android is not None
    assert p_android["mode"] == "android"
    assert p_android["pc_name"] == "TEST-PC"
    assert p_android["bt_mac"] == "AA:BB:CC:DD:EE:FF"
    assert p_android["uri"].startswith("pockethid://pair?v=1&name=TEST-PC")
    assert base64.b64decode(p_android["qr_png_base64"]).startswith(b"\x89PNG")

    # iPhone pairing QR
    st, _, p_iphone = _http_request(port, "GET", "/api/pairing?mode=iphone", token=token)
    assert st == 200 and p_iphone is not None
    assert p_iphone["mode"] == "iphone"
    assert p_iphone["uri"].startswith("http://192.168.1.50:8765/iphone#token=")
    assert base64.b64decode(p_iphone["qr_png_base64"]).startswith(b"\x89PNG")

    # Invalid pairing mode
    st, _, bad_pair = _http_request(port, "GET", "/api/pairing?mode=windows", token=token)
    assert st == 400 and bad_pair is not None and bad_pair["ok"] is False

    # Rotate LAN token
    old_token = p_android["lan_token"]
    st, _, rotated = _http_request(port, "POST", "/api/pairing/rotate-token", token=token)
    assert st == 200 and rotated is not None
    new_token = rotated["lan_token"]
    assert new_token != old_token and len(new_token) == 32
    assert service_env["state"]["rotated_tokens"] == [new_token]
    assert load_config(config_path=cfg_path).lan_token == new_token

    # LAN toggle off -> iPhone URI & QR become empty
    st, _, lan_off = _http_request(port, "POST", "/api/lan", token=token, body={"enabled": False})
    assert st == 200 and lan_off is not None
    assert lan_off["ok"] is True and lan_off["lan_running"] is False
    st, _, p_iphone_off = _http_request(port, "GET", "/api/pairing?mode=iphone", token=token)
    assert st == 200 and p_iphone_off is not None
    assert p_iphone_off["uri"] == "" and p_iphone_off["qr_png_base64"] == ""

    # Strict bool validation on /api/lan
    st, _, lan_bad = _http_request(port, "POST", "/api/lan", token=token, body={"enabled": "yes"})
    assert st == 400 and lan_bad is not None and lan_bad["ok"] is False


def test_action_settings_glossary_history_stats_and_system_endpoints(
    service_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = service_env["port"]
    token = service_env["token"]
    controller: DesktopCompanionController = service_env["controller"]
    cfg_path: Path = service_env["cfg_path"]
    log_path: Path = service_env["log_path"]
    csv_path: Path = service_env["csv_path"]

    # Actions
    st, _, res = _http_request(port, "POST", "/api/action/toggle-record", token=token)
    assert st == 200 and res is not None and res["state"] == "recording"
    st, _, res = _http_request(port, "POST", "/api/action/cancel", token=token)
    assert st == 200 and res is not None and res["state"] == "idle"
    st, _, res = _http_request(port, "POST", "/api/action/toggle-agent", token=token)
    assert st == 200 and res is not None and res["state"] == "recording"
    st, _, res = _http_request(port, "POST", "/api/action/cancel", token=token)
    assert st == 200 and res is not None and res["state"] == "idle"
    st, _, res = _http_request(port, "POST", "/api/action/switch-source", token=token)
    assert st == 200 and res is not None and res["mic_source"] in ("phone", "pc")

    # Yellow confirm & dismiss
    agent_res = controller.execute_agent_utterance("đóng cửa sổ", source="pc")
    assert agent_res["action"] == "agent_confirm"
    st, _, res = _http_request(port, "POST", "/api/action/dismiss-agent", token=token)
    assert st == 200 and res == {"ok": True, "dismissed": True}
    agent_res = controller.execute_agent_utterance("đóng cửa sổ", source="pc")
    assert agent_res["action"] == "agent_confirm"
    # P0: missing plan_id must be rejected with HTTP 400
    st_bad, _, _ = _http_request(port, "POST", "/api/action/confirm-agent", token=token)
    assert st_bad == 400
    st, _, res = _http_request(
        port,
        "POST",
        "/api/action/confirm-agent",
        token=token,
        body={"plan_id": agent_res["plan_id"], "source": "pc"},
    )
    assert st == 200 and res is not None and res["ok"] is True and res["action"] == "agent_executed"

    # Unload AI
    st, _, res = _http_request(port, "POST", "/api/action/unload-ai", token=token)
    assert st == 200 and res is not None and res["ok"] is True and "stats" in res

    # Settings valid update
    st, _, updated = _http_request(
        port,
        "POST",
        "/api/settings",
        token=token,
        body={
            "language": "en",
            "mic_source": "pc",
            "live_type_enabled": False,
            "inline_voice_punctuation": False,
            "append_trailing_space": False,
            "whisper_model": "small",
            "audio_input_device": "USB Headset",
            "whisper_initial_prompt": "Custom prompt",
            "tiny_ai_mode": "format",
            "tiny_ai_model": "jncraton/Qwen2.5-0.5B-Instruct-ct2-int8",
            "agent_ai_fallback": False,
            "startup_enabled": True,
        },
    )
    assert st == 200 and updated is not None and updated["ok"] is True
    assert updated["startup_enabled"] is True
    reloaded = load_config(config_path=cfg_path)
    assert reloaded.language == "en"
    assert reloaded.mic_source == "pc"
    assert reloaded.live_type_enabled is False
    assert reloaded.whisper_model == "small"
    assert reloaded.audio_input_device == "USB Headset"
    assert reloaded.tiny_ai_mode == "format"
    assert reloaded.agent_ai_fallback is False

    # Settings invalid update must NOT partially mutate existing config
    st, _, bad_set = _http_request(
        port,
        "POST",
        "/api/settings",
        token=token,
        body={"language": "vi", "mic_source": "invalid_src"},
    )
    assert st == 400 and bad_set is not None and bad_set["ok"] is False
    assert controller.config.language == "en"

    # Audio devices
    st, _, devs = _http_request(port, "GET", "/api/audio-devices", token=token)
    assert st == 200 and devs == {"ok": True, "devices": ["Built-in Mic", "USB Headset"]}

    # Glossary get / save / restore-defaults (non-destructive)
    st, _, g_save = _http_request(
        port,
        "POST",
        "/api/glossary",
        token=token,
        body={
            "glossary_enabled": True,
            "domain_context_enabled": False,
            "user_keywords": ["PSCAD", "TRV"],
            "user_aliases": {"pét cát": "PSCAD"},
        },
    )
    assert st == 200 and g_save is not None and g_save["user_keywords"] == ["PSCAD", "TRV"]
    assert g_save["domain_context_enabled"] is False
    assert len(service_env["state"]["glossary_pushes"]) == 1

    st, _, g_def = _http_request(port, "POST", "/api/glossary/restore-defaults", token=token)
    assert st == 200 and g_def is not None
    assert g_def["user_keywords"] == list(DEFAULT_USER_KEYWORDS)
    assert g_def["user_aliases"] == dict(DEFAULT_USER_ALIASES)
    # Must NOT overwrite saved glossary until explicitly saved
    st, _, g_after = _http_request(port, "GET", "/api/glossary", token=token)
    assert st == 200 and g_after is not None and g_after["user_keywords"] == ["PSCAD", "TRV"]

    # History get / delete
    controller.transcript_history.record("Câu thử nghiệm", source="pc", window_title="Editor")
    st, _, hist = _http_request(port, "GET", "/api/history", token=token)
    assert st == 200 and hist is not None and len(hist["items"]) == 1
    st, _, _ = _http_request(port, "DELETE", "/api/history", token=token)
    assert st == 200
    st, _, hist_empty = _http_request(port, "GET", "/api/history", token=token)
    assert st == 200 and hist_empty == {"ok": True, "items": []}

    # Stats get / export CSV / reset
    controller.usage_stats.record_utterance(source="pc", text="một hai ba bốn", recording_seconds=2.0)
    st, _, stats = _http_request(port, "GET", "/api/stats", token=token)
    assert st == 200 and stats is not None and stats["today"]["total_words"] == 4
    st, _, csv_res = _http_request(port, "POST", "/api/stats/export-csv", token=token)
    assert st == 200 and csv_res is not None and csv_res["ok"] is True
    assert Path(csv_res["path"]) == csv_path and csv_path.is_file()
    assert "total_words" in csv_path.read_text(encoding="utf-8-sig")
    st, _, reset_res = _http_request(port, "POST", "/api/stats/reset", token=token)
    assert st == 200 and reset_res is not None and reset_res["stats"]["today"]["total_words"] == 0

    # System open-log / open-log-dir with mocked os.startfile
    opened: list[str] = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(str(p)), raising=False)
    st, _, o1 = _http_request(port, "POST", "/api/system/open-log", token=token)
    st2, _, o2 = _http_request(port, "POST", "/api/system/open-log-dir", token=token)
    assert st == 200 and o1 == {"ok": True}
    assert st2 == 200 and o2 == {"ok": True}
    assert opened == [str(log_path), str(log_path.parent)]
    assert log_path.exists()

    # Graceful ok=false when os.startfile is unavailable
    monkeypatch.delattr(os, "startfile", raising=False)
    st, _, o_missing = _http_request(port, "POST", "/api/system/open-log", token=token)
    assert st == 200 and o_missing is not None and o_missing["ok"] is False

    # Graceful ok=false when os.startfile raises OSError
    def _boom(_p: str) -> None:
        raise OSError("viewer failed")

    monkeypatch.setattr(os, "startfile", _boom, raising=False)
    st, _, o_err = _http_request(port, "POST", "/api/system/open-log-dir", token=token)
    assert st == 200 and o_err is not None and o_err["ok"] is False
    assert "viewer failed" in o_err["error"]


# ---------------------------------------------------------------------------
# 4. SSE Replay, Ring Buffer, Audio Throttle, and Heartbeat
# ---------------------------------------------------------------------------


def test_sse_stream_replay_controller_events_and_heartbeat(service_env: dict[str, Any]) -> None:
    port = service_env["port"]
    token = service_env["token"]
    hub: ServiceEventHub = service_env["hub"]

    # 1. Connect from=0, expect initial status_snapshot + heartbeat when idle
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn.request(
            "GET",
            "/api/events?from=0",
            headers={SERVICE_TOKEN_HEADER: token},
        )
        resp = conn.getresponse()
        assert resp.status == 200
        assert "text/event-stream" in (resp.getheader("Content-Type") or "")

        lines: list[str] = []
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            line = resp.fp.readline().decode("utf-8")
            if not line:
                break
            lines.append(line)
            if len(_parse_sse_events(lines)) >= 2:
                break
        events = _parse_sse_events(lines)
        assert events[0]["id"] == 0 and events[0]["event"] == "status_snapshot"
        assert events[1]["event"] == "heartbeat"
    finally:
        conn.close()

    # 2. Publish 3 events, reconnect from=seq1 -> replay only seq2 and seq3
    seq1 = hub.publish("controller_event", {"message": "first"})
    seq2 = hub.publish("controller_event", {"message": "second"})
    seq3 = hub.publish("controller_event", {"message": "third"})
    assert (seq1, seq2, seq3) == (1, 2, 3)

    conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn2.request(
            "GET",
            f"/api/events?from={seq1}",
            headers={SERVICE_TOKEN_HEADER: token},
        )
        resp2 = conn2.getresponse()
        assert resp2.status == 200
        lines2: list[str] = []
        while len(_parse_sse_events(lines2)) < 2:
            line = resp2.fp.readline().decode("utf-8")
            if not line:
                break
            lines2.append(line)
        replayed = _parse_sse_events(lines2)
        assert [(e["id"], e["data"]["message"]) for e in replayed] == [
            (seq2, "second"),
            (seq3, "third"),
        ]
    finally:
        conn2.close()

    # 3. Live controller listener event reaches SSE stream immediately
    controller: DesktopCompanionController = service_env["controller"]
    conn3 = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn3.request(
            "GET",
            f"/api/events?from={seq3}",
            headers={SERVICE_TOKEN_HEADER: token},
        )
        resp3 = conn3.getresponse()
        assert resp3.status == 200
        controller.set_language("en", persist=False)
        lines3: list[str] = []
        deadline3 = time.monotonic() + 2.0
        while time.monotonic() < deadline3:
            line = resp3.fp.readline().decode("utf-8")
            if not line:
                break
            lines3.append(line)
            parsed3 = _parse_sse_events(lines3)
            if any(e.get("event") == "controller_event" for e in parsed3):
                break
        ctrl_events = [e for e in _parse_sse_events(lines3) if e.get("event") == "controller_event"]
        assert ctrl_events
        assert ctrl_events[0]["id"] > seq3
        assert "EN" in ctrl_events[0]["data"]["message"]
    finally:
        conn3.close()


def test_event_hub_ring_buffer_bound_and_audio_throttle() -> None:
    now = [100.0]
    hub = ServiceEventHub(max_events=200, clock=lambda: now[0])

    # Ring buffer keeps only last 200 events
    for i in range(250):
        hub.publish("controller_event", {"idx": i})
    remaining = hub.get_events_since(0)
    assert len(remaining) == 200
    assert remaining[0][0] == 51 and remaining[-1][0] == 250

    # Audio level throttling (~12 Hz max, immediate drop-to-0 allowed)
    seqs = []
    for step in range(20):
        now[0] += 0.02  # 50 Hz input
        seq = hub.publish_audio_level(0.5)
        if seq is not None:
            seqs.append(seq)
    # 0.4s total elapsed at <= 12 Hz -> 4..5 events max
    assert 3 <= len(seqs) <= 6
    assert hub.publish_audio_level(0.0) is not None


# ---------------------------------------------------------------------------
# 5. CLI `--service` Subprocess Handshake & stdin EOF Clean Shutdown
# ---------------------------------------------------------------------------


def test_cli_service_requires_token() -> None:
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src_dir}
    res = subprocess.run(
        [sys.executable, "-m", "pockethid_desktop", "--service", "--port", "0"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15.0,
        check=False,
    )
    assert res.returncode == 2
    assert "--token" in (res.stderr + res.stdout)


def test_cli_service_handshake_auth_and_stdin_eof_exit(tmp_path: Path) -> None:
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    cfg_path = tmp_path / "svc_config.json"
    token = secrets.token_hex(16)
    env = {**os.environ, "PYTHONPATH": src_dir, "PYTHONUNBUFFERED": "1"}

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pockethid_desktop",
            "--service",
            "--port",
            "0",
            "--token",
            token,
            "--no-bt",
            "--no-lan",
            "--config",
            str(cfg_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert proc.stdout is not None
        port_line = ""
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if line.startswith("PORT="):
                port_line = line.strip()
                break
            if not line and proc.poll() is not None:
                break
        assert port_line.startswith("PORT="), (
            f"Expected PORT=<n>, got stderr={proc.stderr.read() if proc.stderr else ''}"
        )
        bound_port = int(port_line.split("=", 1)[1])
        assert bound_port > 0

        st_unauth, _, _ = _http_request(bound_port, "GET", "/api/health", token=None)
        assert st_unauth == 401

        st_ok, _, body = _http_request(bound_port, "GET", "/api/health", token=token)
        assert st_ok == 200 and body is not None
        assert body["ok"] is True
        assert body["version"] == __version__

        # Closing stdin pipe triggers clean shutdown (zero orphan processes)
        assert proc.stdin is not None
        proc.stdin.close()
        exit_code = proc.wait(timeout=10.0)
        assert exit_code == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)
