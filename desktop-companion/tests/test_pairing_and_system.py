"""Unit & integration tests for v1.7.0 QR pairing, Win32 system helpers, live token rotation, and wake guard."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import threading
import urllib.error
import urllib.request

from PIL import Image
import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop import __version__
from pockethid_desktop.__main__ import _WindowsSingleInstanceGuard
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER
from pockethid_desktop.pairing_qr import (
    build_pairing_uri,
    normalize_bt_mac,
    parse_pairing_uri,
    render_pairing_qr_image,
)
from pockethid_desktop.win32_system import (
    STARTUP_REG_SUBKEY,
    STARTUP_REG_VALUE_NAME,
    format_bt_mac_bytes,
    get_pc_display_name,
    get_startup_command,
    is_startup_enabled,
    resolve_asset_path,
    set_startup_enabled,
)


class _FakeRegistry:
    """In-memory fake HKCU registry implementing ``StartupRegistryAdapter``."""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_value(self, subkey: str, value_name: str) -> str | None:
        return self.store.get((subkey, value_name))

    def set_value(self, subkey: str, value_name: str, value: str) -> None:
        self.store[(subkey, value_name)] = value

    def delete_value(self, subkey: str, value_name: str) -> None:
        self.store.pop((subkey, value_name), None)


def _http_get_json(url: str, token: str) -> tuple[int, dict[str, object]]:
    req = urllib.request.Request(
        url,
        headers={TOKEN_HEADER: token},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 1. Shared QR Pairing URI Protocol & Offline QR Renderer
# ---------------------------------------------------------------------------


def test_build_and_parse_pairing_uri_full_bt_and_lan() -> None:
    token = "0123456789abcdef0123456789abcdef"
    uri = build_pairing_uri(
        pc_name="Máy Tính Văn Phòng",
        bt_mac="aa:bb:cc:dd:ee:ff",
        lan_ip="192.168.1.42",
        lan_port=8765,
        lan_token=token,
    )

    assert uri.startswith("pockethid://pair?v=1&name=")
    assert "&bt=AA:BB:CC:DD:EE:FF" in uri
    assert f"&ip=192.168.1.42&port=8765&token={token}" in uri
    assert " " not in uri

    parsed = parse_pairing_uri(uri)
    assert parsed == {
        "version": 1,
        "pc_name": "Máy Tính Văn Phòng",
        "bt_mac": "AA:BB:CC:DD:EE:FF",
        "lan_ip": "192.168.1.42",
        "lan_port": 8765,
        "lan_token": token,
    }


def test_build_pairing_uri_omits_invalid_bt_and_loopback_lan() -> None:
    # Loopback 127.0.0.1 and wildcard 0.0.0.0 must NEVER be embedded in QR
    for bad_ip in ("", "127.0.0.1", "0.0.0.0", "   "):
        uri = build_pairing_uri(
            pc_name="Office PC",
            bt_mac="00:00:00:00:00:00",
            lan_ip=bad_ip,
            lan_port=8765,
            lan_token="a" * 32,
        )
        assert uri == "pockethid://pair?v=1&name=Office%20PC"
        parsed = parse_pairing_uri(uri)
        assert parsed["pc_name"] == "Office PC"
        assert parsed["bt_mac"] == ""
        assert parsed["lan_ip"] == ""
        assert parsed["lan_port"] is None
        assert parsed["lan_token"] == ""

    # Valid LAN IP with empty token must also omit ip/port/token
    uri_no_token = build_pairing_uri(
        pc_name="Workstation",
        bt_mac="14:5A:FC:66:F0:94",
        lan_ip="10.0.0.12",
        lan_port=8765,
        lan_token="",
    )
    assert uri_no_token == "pockethid://pair?v=1&name=Workstation&bt=14:5A:FC:66:F0:94"

    # Malformed BT MAC is omitted silently
    assert normalize_bt_mac("not-a-mac") == ""
    assert normalize_bt_mac("11:22:33:44:55") == ""
    assert normalize_bt_mac("00:00:00:00:00:00") == ""
    assert normalize_bt_mac("1a:2b:3c:4d:5e:6f") == "1A:2B:3C:4D:5E:6F"

    # Invalid LAN port when LAN fields are included raises ValueError
    with pytest.raises(ValueError, match="lan_port"):
        build_pairing_uri(
            pc_name="PC",
            lan_ip="192.168.1.5",
            lan_port=70000,
            lan_token="a" * 32,
        )


@pytest.mark.parametrize(
    "bad_uri",
    [
        "",
        "https://pair?v=1&name=PC",
        "pockethid://wrong?v=1&name=PC",
        "pockethid://pair?v=99&name=PC",
        "pockethid://pair?name=PC",
        "pockethid://pair?v=1&name=PC&ip=192.168.1.2&port=abc&token=xyz",
        "pockethid://pair?v=1&name=PC&ip=192.168.1.2&port=99999&token=xyz",
    ],
)
def test_parse_pairing_uri_rejects_invalid_inputs(bad_uri: str) -> None:
    with pytest.raises(ValueError):
        parse_pairing_uri(bad_uri)


def test_render_pairing_qr_image_produces_crisp_rgb_square() -> None:
    uri = build_pairing_uri(
        pc_name="Test-PC",
        bt_mac="11:22:33:44:55:66",
        lan_ip="192.168.0.10",
        lan_port=8765,
        lan_token="f" * 32,
    )
    img = render_pairing_qr_image(uri)
    assert isinstance(img, Image.Image)
    assert img.mode == "RGB"
    assert img.size == (184, 184)

    # Verify both black modules and white quiet zone exist
    palette = {rgb for _count, rgb in (img.getcolors(maxcolors=256) or ())}
    assert (0, 0, 0) in palette
    assert (255, 255, 255) in palette

    custom = render_pairing_qr_image(uri, target_px=220)
    assert custom.size == (220, 220)

    with pytest.raises(ValueError):
        render_pairing_qr_image("")
    with pytest.raises(ValueError):
        render_pairing_qr_image(uri, target_px=32)


# ---------------------------------------------------------------------------
# 2. Win32 System Helpers: BT MAC Formatting, Startup Registry, Assets
# ---------------------------------------------------------------------------


def test_format_bt_mac_bytes_reverses_little_endian_order() -> None:
    # Windows BLUETOOTH_ADDRESS.rgBytes stores MAC in little-endian order [5..0]
    assert format_bt_mac_bytes(bytes([0xFF, 0xEE, 0xDD, 0xCC, 0xBB, 0xAA])) == "AA:BB:CC:DD:EE:FF"
    assert format_bt_mac_bytes([0x94, 0xF0, 0x66, 0xFC, 0x5A, 0x14]) == "14:5A:FC:66:F0:94"

    # Rejects all zeros, wrong length, out-of-range, or booleans
    assert format_bt_mac_bytes(b"\x00\x00\x00\x00\x00\x00") == ""
    assert format_bt_mac_bytes(b"\x01\x02\x03\x04\x05") == ""
    assert format_bt_mac_bytes(b"\x01\x02\x03\x04\x05\x06\x07") == ""
    assert format_bt_mac_bytes(b"") == ""
    assert format_bt_mac_bytes([0, 1, 2, 3, 4, 256]) == ""
    assert format_bt_mac_bytes([0, 1, 2, 3, 4, -1]) == ""
    assert format_bt_mac_bytes([True, 1, 2, 3, 4, 5]) == ""


def test_windows_startup_registry_enable_disable_and_non_windows_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fake_reg = _FakeRegistry()
    assert is_startup_enabled(registry=fake_reg) is False

    exe = r"C:\Users\Demo\AppData\Local\Programs\PocketHID Desktop\PocketHID-Desktop.exe"
    assert get_startup_command(exe_path=exe) == f'"{exe}"'
    assert set_startup_enabled(True, exe_path=exe, registry=fake_reg) is True
    assert is_startup_enabled(registry=fake_reg) is True
    assert fake_reg.store[(STARTUP_REG_SUBKEY, STARTUP_REG_VALUE_NAME)] == f'"{exe}"'

    assert set_startup_enabled(False, registry=fake_reg) is True
    assert is_startup_enabled(registry=fake_reg) is False
    # Disabling a second time when already absent is a clean idempotent no-op
    assert set_startup_enabled(False, registry=fake_reg) is True

    # Source-mode vs frozen-mode command formatting
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert get_startup_command() == f'"{sys.executable}" -m pockethid_desktop'
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert get_startup_command() == f'"{sys.executable}"'

    # Frozen Tauri sidecar inside `service/` must register parent `PocketHID-Desktop.exe`.
    install_dir = tmp_path / "PocketHID Desktop"
    svc_dir = install_dir / "service"
    svc_dir.mkdir(parents=True)
    shell_exe = install_dir / "PocketHID-Desktop.exe"
    svc_exe = svc_dir / "PocketHID-Service.exe"
    shell_exe.write_bytes(b"")
    svc_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(svc_exe))
    assert get_startup_command() == f'"{shell_exe}"'

    # Non-Windows safe False fallback when using default registry adapter
    monkeypatch.setattr("pockethid_desktop.win32_system.sys.platform", "linux")
    assert is_startup_enabled() is False
    assert set_startup_enabled(True) is False


def test_brand_ico_asset_and_frozen_path_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert __version__ and "." in __version__
    assert bool(get_pc_display_name())

    ico_path = resolve_asset_path("assets/pockethid.ico")
    assert ico_path.is_file()
    with Image.open(ico_path) as ico:
        embedded_sizes = set(ico.info.get("sizes", ()))
        for expected in (
            (16, 16),
            (24, 24),
            (32, 32),
            (48, 48),
            (64, 64),
            (128, 128),
            (256, 256),
        ):
            assert expected in embedded_sizes, f"Missing icon size {expected}"

    # Verify frozen sys._MEIPASS lookup precedence
    fake_meipass = tmp_path / "meipass"
    fake_ico = fake_meipass / "assets" / "pockethid.ico"
    fake_ico.parent.mkdir(parents=True, exist_ok=True)
    fake_ico.write_bytes(b"fake-ico")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    assert resolve_asset_path("assets/pockethid.ico") == fake_ico


# ---------------------------------------------------------------------------
# 3. Dynamic Live Token Rotation on DesktopLanServer
# ---------------------------------------------------------------------------


def test_lan_server_live_token_rotation_without_restart() -> None:
    token_a = "11111111111111111111111111111111"
    token_b = "22222222222222222222222222222222"
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token_a),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )

    with DesktopLanServer(
        host="127.0.0.1", port=0, token=token_a, target=controller
    ) as server:
        health_url = f"http://127.0.0.1:{server.port}/health"

        # Before rotation: token_a works, token_b rejected
        st, body = _http_get_json(health_url, token_a)
        assert st == 200 and body["ok"] is True
        st, body = _http_get_json(health_url, token_b)
        assert st == 401 and body["ok"] is False

        # Reject invalid empty rotation without breaking active token
        with pytest.raises(ValueError, match="new_token"):
            server.update_token("   ")
        assert server.token == token_a

        # Rotate live without stopping/restarting server
        server.update_token(token_b)
        assert server.token == token_b

        # Old token immediately rejected (401); new token immediately accepted (200)
        st, body = _http_get_json(health_url, token_a)
        assert st == 401 and body["ok"] is False
        st, body = _http_get_json(health_url, token_b)
        assert st == 200 and body["ok"] is True


# ---------------------------------------------------------------------------
# 4. Wake-on-Relaunch Single-Instance Guard
# ---------------------------------------------------------------------------


def test_single_instance_guard_wake_event_signaling() -> None:
    if sys.platform != "win32":
        pytest.skip("Win32 named mutex + event signaling test runs on Windows.")

    unique_suffix = secrets.token_hex(8)
    mutex_name = f"Local\\PocketHID_TestMutex_{unique_suffix}"
    wake_name = f"Local\\PocketHID_TestWake_{unique_suffix}"

    primary = _WindowsSingleInstanceGuard(mutex_name, wake_event_name=wake_name)
    secondary = _WindowsSingleInstanceGuard(mutex_name, wake_event_name=wake_name)

    wake_count = 0
    woken_event = threading.Event()

    def _on_wake() -> None:
        nonlocal wake_count
        wake_count += 1
        woken_event.set()

    try:
        assert primary.acquire() is True
        assert primary.start_wake_listener(_on_wake) is True

        # Secondary sees mutex already owned and pulses the named wake event
        assert secondary.acquire() is False
        assert secondary.signal_existing_instance() is True
        assert woken_event.wait(timeout=2.0) is True
        assert wake_count == 1

        # Auto-reset event supports repeated wake pulses cleanly
        woken_event.clear()
        assert secondary.signal_existing_instance() is True
        assert woken_event.wait(timeout=2.0) is True
        assert wake_count == 2
    finally:
        secondary.release()
        primary.release()

    # After release, a new primary instance can acquire cleanly
    replacement = _WindowsSingleInstanceGuard(mutex_name, wake_event_name=wake_name)
    try:
        assert replacement.acquire() is True
    finally:
        replacement.release()
