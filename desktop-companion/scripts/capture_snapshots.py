"""Reusable, extensible, secret-free UI snapshot generator for PocketHID.

Captures crisp 2x Retina screenshots directly from the real built UIs:
- Desktop v3.0.0 Hub (all 5 tabs) & Floating Pill (`desktop-companion/web/dist`)
  backed by an isolated in-process `service_api.py` instance with synthetic demo data
  (never exposes real LAN tokens, real BT MAC, real IP, or personal transcripts).
- iPhone Safari PWA HTML (`desktop-companion/src/pockethid_desktop/iphone_pwa.py`)
  rendered at iPhone viewport (390x844 @2x).
- Optional Android device screen capture via `adb exec-out screencap -p` (skipped
  gracefully when no device is connected).

Examples:
    python desktop-companion/scripts/capture_snapshots.py --list
    python desktop-companion/scripts/capture_snapshots.py --target desktop
    python desktop-companion/scripts/capture_snapshots.py --only connect,voice,pill,iphone
    python desktop-companion/scripts/capture_snapshots.py --target android --android-name settings_3tab
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
DESKTOP_ROOT = SCRIPT_DIR.parent
REPO_ROOT = DESKTOP_ROOT.parent
WEB_DIST_DIR = DESKTOP_ROOT / "web" / "dist"
SRC_DIR = DESKTOP_ROOT / "src"
DEFAULT_OUT_DIR = REPO_ROOT / "image"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


@dataclass(frozen=True)
class SnapshotSpec:
    """Declarative snapshot entry — add new entries here to extend coverage."""

    key: str
    target: str  # "desktop" | "iphone-pwa"
    filename: str
    viewport_w: int
    viewport_h: int
    url_query: str = ""
    description: str = ""
    full_page: bool = False
    action: Callable[[Any], None] | None = None


def _click_tab(label: str) -> Callable[[Any], None]:
    def _run(page: Any) -> None:
        page.get_by_role("tab", name=label).click()
        page.wait_for_timeout(260)

    return _run


def _select_theme(page: Any, theme_label: str) -> None:
    page.get_by_role("button", name="Giao diện").click()
    page.wait_for_timeout(120)
    page.get_by_role("menuitemradio", name=theme_label).click()
    page.wait_for_timeout(200)


def _click_tab_with_theme(label: str, theme_label: str | None = None) -> Callable[[Any], None]:
    def _run(page: Any) -> None:
        if theme_label is not None:
            _select_theme(page, theme_label)
        page.get_by_role("tab", name=label).click()
        page.wait_for_timeout(260)

    return _run


def _click_iphone_qr_tab(page: Any) -> None:
    page.get_by_role("tab", name="Kết nối").click()
    page.wait_for_timeout(160)
    toggle = page.get_by_role("button", name="Đổi / thêm thiết bị")
    if toggle.count() > 0:
        toggle.first.click()
        page.wait_for_timeout(160)
    page.get_by_role("button", name="iPhone Safari PWA").click()
    page.wait_for_timeout(300)


def _click_connect_expanded(page: Any, theme_label: str | None = None) -> None:
    if theme_label is not None:
        _select_theme(page, theme_label)
    page.get_by_role("tab", name="Kết nối").click()
    page.wait_for_timeout(180)
    toggle = page.get_by_role("button", name="Đổi / thêm thiết bị")
    if toggle.count() > 0:
        toggle.first.click()
        page.wait_for_timeout(160)
    adv = page.get_by_role("button", name="Cấu hình nâng cao")
    if adv.count() > 0:
        adv.first.click()
        page.wait_for_timeout(180)


SNAPSHOT_REGISTRY: tuple[SnapshotSpec, ...] = (
    SnapshotSpec(
        key="connect",
        target="desktop",
        filename="screenshot_desktop_hub_connect.png",
        viewport_w=1080,
        viewport_h=700,
        description="Desktop v3.0.0 Hub — Kết nối (Light Mode, đã kết nối)",
        action=_click_tab_with_theme("Kết nối", "Sáng (Light)"),
    ),
    SnapshotSpec(
        key="connect-dark",
        target="desktop",
        filename="screenshot_desktop_hub_connect_dark.png",
        viewport_w=1080,
        viewport_h=700,
        full_page=True,
        description="Desktop v3.0.0 Hub — Kết nối (Dark Mode)",
        action=lambda page: _click_connect_expanded(page, "Tối (Dark)"),
    ),
    SnapshotSpec(
        key="connect-ins",
        target="desktop",
        filename="screenshot_desktop_hub_connect_ins.png",
        viewport_w=1080,
        viewport_h=700,
        description="Desktop v3.0.0 Hub — Kết nối (INS Mode)",
        action=_click_tab_with_theme("Kết nối", "INS Mode"),
    ),
    SnapshotSpec(
        key="connect-iphone",
        target="desktop",
        filename="screenshot_desktop_hub_connect_iphone.png",
        viewport_w=1080,
        viewport_h=700,
        full_page=True,
        description="Desktop v3.0.0 Hub — Kết nối (iPhone Safari PWA QR)",
        action=_click_iphone_qr_tab,
    ),
    SnapshotSpec(
        key="voice",
        target="desktop",
        filename="screenshot_desktop_hub_voice.png",
        viewport_w=1080,
        viewport_h=700,
        description="Desktop v3.0.0 Hub — Giọng nói & AI",
        action=_click_tab("Giọng nói & AI"),
    ),
    SnapshotSpec(
        key="glossary",
        target="desktop",
        filename="screenshot_desktop_hub_glossary.png",
        viewport_w=1080,
        viewport_h=700,
        description="Desktop v3.0.0 Hub — Từ điển & Ngữ cảnh",
        action=_click_tab("Từ điển"),
    ),
    SnapshotSpec(
        key="history",
        target="desktop",
        filename="screenshot_desktop_hub_history.png",
        viewport_w=1080,
        viewport_h=700,
        description="Desktop v3.0.0 Hub — Lịch sử 30 đoạn văn bản",
        action=_click_tab("Lịch sử"),
    ),
    SnapshotSpec(
        key="system",
        target="desktop",
        filename="screenshot_desktop_hub_system.png",
        viewport_w=1080,
        viewport_h=700,
        full_page=True,
        description="Desktop v3.0.0 Hub — Hệ thống, RAM/Pin & Biểu đồ ROI (Light Mode)",
        action=_click_tab_with_theme("Hệ thống", "Sáng (Light)"),
    ),
    SnapshotSpec(
        key="system-ins",
        target="desktop",
        filename="screenshot_desktop_hub_system_ins.png",
        viewport_w=1080,
        viewport_h=700,
        full_page=True,
        description="Desktop v3.0.0 Hub — Hệ thống (INS Mode)",
        action=_click_tab_with_theme("Hệ thống", "INS Mode"),
    ),
    SnapshotSpec(
        key="pill",
        target="desktop",
        filename="screenshot_desktop_pill.png",
        viewport_w=440,
        viewport_h=52,
        url_query="&window=pill",
        description="Desktop v3.1.3 Floating Mic Pill (440x52)",
    ),
    SnapshotSpec(
        key="iphone",
        target="iphone-pwa",
        filename="screenshot_iphone_pwa.png",
        viewport_w=390,
        viewport_h=844,
        description="iPhone Safari PWA (390x844 mobile viewport)",
    ),
)


class _DummyRecorder:
    device = None
    on_level = None
    on_max_duration = None

    def start(self) -> None:
        return None

    def stop(self) -> bytes:
        return b""

    def cancel(self) -> None:
        return None


class _DummySTT:
    name = "mad1999/pho-whisper-small-ct2"
    is_loaded = True

    def transcribe(self, _wav: bytes, *, language: str = "vi") -> str:
        return ""

    def unload(self) -> bool:
        return False


class _DummyInjector:
    def inject_text(self, _text: str) -> None:
        return None

    def execute_command(self, _cmd: Any) -> None:
        return None

    def inject_hotkey(self, _combo: Any) -> None:
        return None

    def replace_text(self, _backspaces: int, _text: str) -> None:
        return None

    def inject_mouse(self, **_kwargs: Any) -> None:
        return None


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *args: Any) -> None:  # noqa: A002
        return None


def _pick_browser_executable() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def _start_static_server(root_dir: Path) -> tuple[ThreadingHTTPServer, int]:
    handler = partial(_QuietHandler, directory=str(root_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def _start_demo_service(tmp_dir: Path, service_token: str) -> tuple[Any, threading.Thread, int, Any]:
    import uvicorn

    from pockethid_desktop import __version__
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig
    from pockethid_desktop.service_api import create_service_app
    from pockethid_desktop.transcript_history import TranscriptHistory
    from pockethid_desktop.usage_stats import UsageStatsTracker

    cfg_path = tmp_dir / "desktop_config.json"
    stats_path = tmp_dir / "usage_stats.json"
    hist_path = tmp_dir / "recent_transcripts.json"
    log_path = tmp_dir / "desktop.log"
    log_path.write_text("demo log\n", encoding="utf-8")

    cfg = DesktopConfig(
        lan_enabled=True,
        lan_port=8765,
        lan_token="demo_token_preview_only_0000000000",
        mic_source="auto",
        language="vi",
        live_type_enabled=True,
        inline_voice_punctuation=True,
        append_trailing_space=True,
        tiny_ai_mode="format",
        glossary_enabled=True,
        domain_context_enabled=True,
        glossary_updated_at=int(time.time()) - 120,
    )

    tracker = UsageStatsTracker(stats_path=stats_path)
    today = datetime.now().date()
    demo_days = [
        (6, 420, 180, 14, 4, 22),
        (5, 680, 210, 21, 7, 35),
        (4, 510, 260, 17, 5, 29),
        (3, 890, 310, 28, 9, 44),
        (2, 740, 190, 24, 6, 37),
        (1, 1020, 280, 32, 11, 51),
        (0, 640, 220, 19, 8, 31),
    ]
    for days_ago, words_phone, words_pc, utt, cmds, mins in demo_days:
        day_key = (today - timedelta(days=days_ago)).isoformat()
        day = tracker._days.setdefault(  # noqa: SLF001 - synthetic snapshot data
            day_key,
            {
                "active_seconds": 0.0,
                "connected_seconds": 0.0,
                "recording_seconds_pc": 0.0,
                "recording_seconds_phone": 0.0,
                "words_phone": 0,
                "words_pc": 0,
                "utterances_phone": 0,
                "utterances_pc": 0,
                "commands_count": 0,
                "ai_edits_count": 0,
            },
        )
        day["active_seconds"] = float(mins * 60)
        day["connected_seconds"] = float(mins * 50)
        day["recording_seconds_phone"] = float(words_phone * 0.35)
        day["recording_seconds_pc"] = float(words_pc * 0.35)
        day["words_phone"] = words_phone
        day["words_pc"] = words_pc
        day["utterances_phone"] = max(1, int(utt * 0.7))
        day["utterances_pc"] = max(0, utt - int(utt * 0.7))
        day["commands_count"] = cmds
        day["ai_edits_count"] = max(1, utt // 2)
    tracker.flush()

    history = TranscriptHistory(history_path=hist_path)
    history.record(
        "Chiều nay ba giờ họp rà soát tiến độ dự án và gửi lại biên bản cho cả nhóm.",
        source="phone",
        window_title="Zalo — Nhóm Kỹ Thuật",
    )
    history.record(
        "Khi điện thoại bận cuộc gọi, PocketHID tự chuyển sang micro máy tính để không bị gián đoạn.",
        source="pc",
        window_title="Visual Studio Code — README.md",
    )
    history.record(
        "Bản ghi dài đã được lưu cục bộ an toàn do lúc đó chưa chọn ô nhập văn bản trên máy tính.",
        source="phone",
        window_title="Program Manager",
        unfocused_fallback=True,
    )

    controller = DesktopCompanionController(
        config=cfg,
        recorder=_DummyRecorder(),
        stt_engine=_DummySTT(),
        injector=_DummyInjector(),
        usage_stats=tracker,
        transcript_history=history,
        config_path=cfg_path,
    )
    controller.register_phone(device_name="Pixel 8 Pro", transport="bluetooth")
    orig_get_status = controller.get_status

    def _demo_get_status() -> dict[str, Any]:
        st = orig_get_status()
        st["bluetooth_bridge_running"] = True
        return st

    controller.get_status = _demo_get_status  # type: ignore[method-assign]
    controller.update_phone_telemetry(
        {
            "battery_pct": 84,
            "charging": False,
            "battery_temp_c": 31.5,
            "app_ram_mb": 68.0,
            "sys_ram_used_gb": 4.3,
            "sys_ram_total_gb": 8.0,
            "sys_ram_used_pct": 54.0,
            "screen_locked": False,
        }
    )
    controller.context_window.record(
        "Hôm nay kiểm thử PocketHID trên Visual Studio Code.",
        window_title="Visual Studio Code — README.md",
    )

    app = create_service_app(
        controller=controller,
        service_token=service_token,
        is_lan_running=lambda: bool(cfg.lan_enabled),
        get_lan_port=lambda: 8765,
        on_toggle_lan=lambda enabled: setattr(cfg, "lan_enabled", bool(enabled)) or bool(enabled),
        config_path=cfg_path,
        log_path=log_path,
        stats_export_path=tmp_dir / "pockethid_usage_stats.csv",
        startup_get_fn=lambda: True,
        startup_set_fn=lambda _val: True,
        list_audio_devices_fn=lambda: [
            (0, "Microphone Array (Realtek Audio)"),
            (1, "USB Podcast Microphone"),
        ],
        get_bt_mac_fn=lambda: "AA:BB:CC:DD:EE:FF",
        get_lan_ip_fn=lambda: "192.168.1.50",
        get_pc_name_fn=lambda: "DESKTOP-DEMO",
        open_path_fn=lambda _p: True,
    )

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(32)
    port = int(sock.getsockname()[1])

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        log_config=None,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()

    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError(f"Demo FastAPI service failed to start (version={__version__})")
    return server, thread, port, sock


def _capture_android_via_adb(out_dir: Path, name: str) -> bool:
    adb = shutil.which("adb")
    if not adb:
        print("SKIP android: 'adb' not found on PATH.")
        return False
    devices = subprocess.run([adb, "devices"], capture_output=True, text=True, check=False)
    lines = [ln.strip() for ln in devices.stdout.splitlines()[1:] if ln.strip().endswith("\tdevice")]
    if not lines:
        print("SKIP android: no connected ADB device found.")
        return False
    out_path = out_dir / f"screenshot_android_{name}.png"
    res = subprocess.run([adb, "exec-out", "screencap", "-p"], capture_output=True, check=False)
    if res.returncode != 0 or not res.stdout.startswith(b"\x89PNG"):
        print(f"SKIP android: screencap failed ({res.returncode}).")
        return False
    out_path.write_bytes(res.stdout)
    print(f"CAPTURED: {out_path} ({len(res.stdout):,} bytes)")
    return True


def _run_captures(
    specs: list[SnapshotSpec],
    *,
    out_dir: Path,
    scale: int,
) -> list[Path]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SystemExit(
            "Playwright is not installed. Run: uv pip install playwright"
        ) from exc

    browser_exe = _pick_browser_executable()
    if not browser_exe:
        raise SystemExit("Neither Microsoft Edge nor Google Chrome was found on this machine.")

    out_dir.mkdir(parents=True, exist_ok=True)
    captured: list[Path] = []

    need_desktop = any(s.target == "desktop" for s in specs)
    need_iphone = any(s.target == "iphone-pwa" for s in specs)

    with tempfile.TemporaryDirectory(prefix="pockethid_snap_") as td:
        tmp_dir = Path(td)
        static_server: ThreadingHTTPServer | None = None
        demo_server: Any = None
        demo_thread: threading.Thread | None = None
        demo_sock: Any = None
        static_port = 0
        service_port = 0
        service_token = "snap_demo_token_" + ("f" * 48)

        try:
            if need_desktop:
                if not (WEB_DIST_DIR / "index.html").is_file():
                    raise SystemExit(
                        f"Missing built Web UI at {WEB_DIST_DIR}. Run 'npm run build' in desktop-companion/web first."
                    )
                static_server, static_port = _start_static_server(WEB_DIST_DIR)
                demo_server, demo_thread, service_port, demo_sock = _start_demo_service(
                    tmp_dir, service_token
                )

            iphone_html_path: Path | None = None
            if need_iphone:
                from pockethid_desktop import __version__
                from pockethid_desktop.iphone_pwa import render_iphone_pwa_html

                iphone_html_path = tmp_dir / "iphone_pwa.html"
                iphone_html_path.write_bytes(
                    render_iphone_pwa_html(pc_name="DESKTOP-DEMO", version=__version__)
                )

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, executable_path=browser_exe)
                try:
                    for spec in specs:
                        is_mobile = spec.target == "iphone-pwa"
                        ctx = browser.new_context(
                            viewport={"width": spec.viewport_w, "height": spec.viewport_h},
                            device_scale_factor=scale,
                            is_mobile=is_mobile,
                            has_touch=is_mobile,
                        )
                        page = ctx.new_page()
                        if spec.target == "desktop":
                            url = (
                                f"http://127.0.0.1:{static_port}/index.html"
                                f"?port={service_port}&token={service_token}{spec.url_query}"
                            )
                            page.goto(url, wait_until="load")
                            # SSE /api/events stays open indefinitely, so wait for real DOM mount
                            if "window=pill" in spec.url_query:
                                page.wait_for_selector("button", timeout=10000)
                            else:
                                page.wait_for_selector('[role="tablist"]', timeout=10000)
                            page.wait_for_timeout(450)
                            if spec.action is not None:
                                spec.action(page)
                            if spec.full_page:
                                page.evaluate("window.scrollTo(0, 0)")
                                page.wait_for_timeout(120)
                        else:
                            assert iphone_html_path is not None
                            page.goto(
                                iphone_html_path.as_uri()
                                + "#ip=192.168.1.50&port=8765&token=demo_token_preview_only",
                                wait_until="domcontentloaded",
                            )
                            page.wait_for_timeout(350)

                        out_path = out_dir / spec.filename
                        page.screenshot(path=str(out_path), full_page=spec.full_page)
                        captured.append(out_path)
                        print(f"CAPTURED: {out_path} ({out_path.stat().st_size:,} bytes) — {spec.description}")
                        ctx.close()
                finally:
                    browser.close()
        finally:
            if demo_server is not None:
                demo_server.should_exit = True
            if demo_thread is not None:
                demo_thread.join(timeout=5.0)
            if demo_sock is not None:
                demo_sock.close()
            if static_server is not None:
                static_server.shutdown()
                static_server.server_close()

    return captured


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture secret-free UI snapshots for PocketHID.")
    parser.add_argument(
        "--target",
        choices=("all", "desktop", "iphone-pwa", "android"),
        default="all",
        help="Target UI family to capture (default: all).",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated snapshot keys (e.g. connect,voice,pill,iphone).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory for PNG snapshots (default: repo image/).",
    )
    parser.add_argument(
        "--scale",
        type=int,
        default=2,
        help="Device pixel ratio for sharp captures (default: 2).",
    )
    parser.add_argument(
        "--android-name",
        default="screen",
        help="Filename suffix when capturing an Android device via adb.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all registered snapshot keys and exit.",
    )
    args = parser.parse_args(argv)

    if args.list:
        for spec in SNAPSHOT_REGISTRY:
            print(f"  {spec.key:<16} [{spec.target:<10}] {spec.filename}  —  {spec.description}")
        print(f"  {'android':<16} [{'android':<10}] screenshot_android_<name>.png  —  ADB screencap")
        return 0

    if args.target == "android":
        return 0 if _capture_android_via_adb(args.out_dir, args.android_name) else 1

    wanted_keys = {k.strip() for k in args.only.split(",") if k.strip()}
    specs = [
        spec
        for spec in SNAPSHOT_REGISTRY
        if (args.target == "all" or spec.target == args.target)
        and (not wanted_keys or spec.key in wanted_keys)
    ]
    if not specs:
        print("No matching snapshot keys. Use --list to inspect available keys.")
        return 2

    captured = _run_captures(specs, out_dir=args.out_dir, scale=max(1, args.scale))
    if args.target == "all" and not wanted_keys:
        _capture_android_via_adb(args.out_dir, args.android_name)
    print(f"SNAPSHOTS_OK count={len(captured)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
