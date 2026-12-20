"""Unit & integration tests for PocketHID v2.3.0 iPhone Safari PWA & LAN /mouse endpoint."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.iphone_pwa import (
    build_iphone_pwa_url,
    render_iphone_pwa_html,
    render_pwa_icon_png,
    render_pwa_manifest,
    render_pwa_service_worker,
)
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER


class _MouseRecordingInjector(FakeTextInjector):
    def __init__(self) -> None:
        super().__init__()
        self.mouse_calls: list[dict[str, object]] = []
        self.replace_calls: list[tuple[int, str]] = []

    def inject_mouse(
        self,
        *,
        dx: int = 0,
        dy: int = 0,
        wheel: int = 0,
        action: str = "",
    ) -> None:
        self.mouse_calls.append(
            {"dx": dx, "dy": dy, "wheel": wheel, "action": action}
        )

    def replace_text(self, backspaces: int, text: str) -> None:
        self.replace_calls.append((backspaces, text))


def _http_get_raw(url: str) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, headers, resp.read()


def _http_post_json(
    url: str,
    payload: dict[str, object],
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, object]]:
    req_headers = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=req_headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_build_iphone_pwa_url_uses_fragment_and_rejects_loopback() -> None:
    token = "0123456789abcdef0123456789abcdef"
    url = build_iphone_pwa_url(lan_ip="192.168.1.50", lan_port=8765, lan_token=token)
    assert url == f"http://192.168.1.50:8765/iphone#token={token}"
    # Token must be in URL #fragment, never in ?query string
    assert "?" not in url

    assert build_iphone_pwa_url(lan_ip="127.0.0.1", lan_port=8765, lan_token=token) == ""
    assert build_iphone_pwa_url(lan_ip="0.0.0.0", lan_port=8765, lan_token=token) == ""
    assert build_iphone_pwa_url(lan_ip="192.168.1.50", lan_port=8765, lan_token="") == ""

    with pytest.raises(ValueError, match="lan_port"):
        build_iphone_pwa_url(lan_ip="192.168.1.50", lan_port=70000, lan_token=token)


def test_pwa_asset_renderers_produce_valid_html_manifest_sw_and_png() -> None:
    html_bytes = render_iphone_pwa_html(pc_name="My PC <Demo>", version="2.3.0")
    html_text = html_bytes.decode("utf-8")
    assert "apple-mobile-web-app-capable" in html_text
    assert "/iphone/manifest.webmanifest" in html_text
    assert "My PC &lt;Demo&gt;" in html_text  # HTML-escaped cleanly
    assert "X-PocketHID-Token" in html_text

    manifest = json.loads(render_pwa_manifest().decode("utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/iphone"

    sw = render_pwa_service_worker().decode("utf-8")
    assert "skipWaiting" in sw

    png192 = render_pwa_icon_png(192)
    assert png192.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png192) > 400


def test_lan_server_serves_static_iphone_pwa_and_authenticates_mouse_endpoint() -> None:
    token = "abcdef0123456789abcdef0123456789"
    injector = _MouseRecordingInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
    )

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token, target=controller
    ) as server:
        base = f"http://127.0.0.1:{server.port}"

        # 1. Static iPhone Safari PWA shell assets served cleanly without token & without leaking secret
        st, hdrs, body = _http_get_raw(f"{base}/iphone")
        assert st == 200
        assert "text/html" in hdrs["content-type"]
        assert hdrs.get("x-frame-options") == "DENY"
        assert hdrs.get("x-content-type-options") == "nosniff"
        assert token.encode("utf-8") not in body
        assert b"PocketHID" in body

        st, hdrs, body = _http_get_raw(f"{base}/iphone/manifest.webmanifest")
        assert st == 200
        assert "manifest+json" in hdrs["content-type"]

        st, hdrs, body = _http_get_raw(f"{base}/iphone/sw.js")
        assert st == 200
        assert "javascript" in hdrs["content-type"]

        st, hdrs, body = _http_get_raw(f"{base}/iphone/icon-192.png")
        assert st == 200
        assert hdrs["content-type"] == "image/png"
        assert body.startswith(b"\x89PNG")

        # 2. POST /mouse requires valid X-PocketHID-Token (401 without)
        st, res = _http_post_json(f"{base}/mouse", {"dx": 10, "dy": -5})
        assert st == 401
        assert res["ok"] is False

        # 3. Authenticated POST /mouse dispatches cleanly to controller
        auth = {TOKEN_HEADER: token}
        st, res = _http_post_json(
            f"{base}/mouse",
            {"dx": 14, "dy": -8, "wheel": 120, "action": "left_click"},
            headers=auth,
        )
        assert st == 200
        assert res["ok"] is True
        assert injector.mouse_calls == [
            {"dx": 14, "dy": -8, "wheel": 120, "action": "left_click"}
        ]

        # 4. Invalid types or invalid action rejected with 400
        st, res = _http_post_json(f"{base}/mouse", {"dx": "bad"}, headers=auth)
        assert st == 400
        assert res["error"] == "mouse_coords_must_be_integers"

        st, res = _http_post_json(
            f"{base}/mouse", {"action": "teleport"}, headers=auth
        )
        assert st == 400
        assert res["error"] == "invalid_mouse_action"


def test_controller_in_place_live_type_partial_commit_command_and_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib
    import unicodedata

    buf_text = [""]
    injector = _MouseRecordingInjector()
    orig_replace = injector.replace_text

    def _tracked_replace(backspaces: int, text: str) -> None:
        orig_replace(backspaces, text)
        cur = unicodedata.normalize("NFC", buf_text[0])
        if backspaces > 0:
            cur = cur[:-backspaces] if backspaces <= len(cur) else ""
        buf_text[0] = unicodedata.normalize("NFC", cur + text)

    def _u16_len() -> int:
        return len(buf_text[0].encode("utf-16-le")) // 2

    def _tail_digest(hwnd: int, focus: int, sel_end_u16: int, u16_count: int) -> str | None:
        if hwnd != 4242 or focus != 4243:
            return None
        u16_bytes = buf_text[0].encode("utf-16-le")
        end_b = sel_end_u16 * 2
        start_b = end_b - u16_count * 2
        if start_b < 0 or end_b > len(u16_bytes):
            return None
        tail = unicodedata.normalize("NFC", u16_bytes[start_b:end_b].decode("utf-16-le"))
        return hashlib.sha256(tail.encode("utf-8")).hexdigest()

    monkeypatch.setattr(injector, "replace_text", _tracked_replace)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 4242)
    monkeypatch.setattr(
        "pockethid_desktop.app.get_foreground_region_token",
        lambda: (4242, 4243, 4243, 100, 10 + _u16_len() * 8, 12 + _u16_len() * 8, _u16_len(), _u16_len()),
    )
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_edit_tail_digest", _tail_digest)
    cfg = DesktopConfig(
        live_type_enabled=True,
        glossary_enabled=True,
        append_trailing_space=True,
    )
    controller = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
    )
    controller.register_phone("iPhone Safari", transport="lan")

    # 1. Live partial streams directly into cursor with 0 ms glossary repair!
    controller.update_phone_status("listening", partial_text="xài bị up a")
    assert injector.replace_calls[-1] == (0, "xài PWA")

    # 2. Pure append adds ONLY the new tail (0 backspaces!)
    controller.update_phone_status("listening", partial_text="xài bị up a trên iPhone")
    assert injector.replace_calls[-1] == (0, " trên iPhone")

    # 3. Final commit appends only trailing space (0 backspaces!) and resets active clause
    res = controller.inject_remote_text("xài bị up a trên iPhone")
    assert res["action"] == "text"
    assert injector.replace_calls[-1] == (0, " ")
    assert controller.live_typer.has_active_text is False

    # 4. Standalone voice command erases its live partial first before executing command
    controller.update_phone_status("listening", partial_text="xóa từ")
    assert injector.replace_calls[-1] == (0, "xóa từ")
    cmd_res = controller.inject_remote_text("xóa từ", auto_commands=True)
    assert cmd_res["action"] == "command"
    assert injector.replace_calls[-1] == (6, "")
    assert len(injector.commands) == 1

    # 5. Explicit cancel erases unfinished live partial cleanly
    controller.update_phone_status("listening", partial_text="nháp bỏ đi")
    assert injector.replace_calls[-1] == (0, "nháp bỏ đi")
    controller.cancel_recording()
    assert injector.replace_calls[-1] == (10, "")
    assert controller.live_typer.has_active_text is False

    # 6. Regression (v2.3.1): Lock-screen UI status banners MUST NEVER be live-typed!
    calls_before = len(injector.replace_calls)
    for status_banner in (
        "🔒 Đang thu âm (khóa màn hình)...",
        "🔒⚡ Đang thu lệnh Agent (khóa)...",
        "🔒 Streaming mic (lock screen)...",
        "⏳ ĐT đang xử lý...",
    ):
        controller.update_phone_status("listening", partial_text=status_banner)
    assert len(injector.replace_calls) == calls_before
    assert controller.live_typer.has_active_text is False

    # 7. While raw lock-screen audio stream is active, partials MUST NOT be live-typed
    controller.begin_phone_audio_stream(sample_rate=16000, language="vi", mode="dictation")
    controller.update_phone_status("listening", partial_text="không được gõ khi đang stream raw")
    assert len(injector.replace_calls) == calls_before
    controller.finish_phone_audio_stream(commit=False)
