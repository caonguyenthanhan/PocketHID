"""CLI entrypoint for PocketHID Windows Desktop Companion.

Usage examples:
    python -m pockethid_desktop
    python -m pockethid_desktop --headless --lang vi --hotkey ctrl+alt+space
    python -m pockethid_desktop --lan --model small
    python -m pockethid_desktop --show-token
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import signal
import sys
import threading
from typing import Sequence

from pockethid_desktop import __version__
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.audio_recorder import SoundDeviceRecorder
from pockethid_desktop.config import (
    DesktopConfig,
    VALID_LANGUAGES,
    VALID_STT_BACKENDS,
    default_config_path,
    get_local_lan_ip,
    load_config,
    save_config,
)
from pockethid_desktop.hotkey import GlobalHotkeyListener
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER
from pockethid_desktop.stt_engine import create_stt_engine
from pockethid_desktop.win32_injector import Win32TextInjector

logger = logging.getLogger("pockethid_desktop")


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="pockethid-desktop",
        description=(
            "PocketHID Windows Desktop Companion: one-hand offline voice-to-text "
            "triggered by global BT HID hotkey or optional authenticated LAN bridge."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"pockethid-desktop {__version__}",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without system tray icon or floating pill UI.",
    )
    lan_group = parser.add_mutually_exclusive_group()
    lan_group.add_argument(
        "--lan",
        action="store_true",
        help="Enable the optional local Wi-Fi LAN HTTP bridge (binds 0.0.0.0).",
    )
    lan_group.add_argument(
        "--no-lan",
        action="store_true",
        help="Disable the local Wi-Fi LAN HTTP bridge for this session.",
    )
    parser.add_argument(
        "--lan-port",
        type=int,
        default=None,
        help="Override TCP port for the LAN HTTP bridge (1024..65535).",
    )
    parser.add_argument(
        "--lang",
        choices=sorted(VALID_LANGUAGES),
        default=None,
        help="Override speech recognition language (vi, en, auto).",
    )
    parser.add_argument(
        "--hotkey",
        type=str,
        default=None,
        help="Override Windows global hotkey (default: ctrl+alt+space).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override faster-whisper model size (e.g. tiny, base, small, medium).",
    )
    parser.add_argument(
        "--backend",
        choices=sorted(VALID_STT_BACKENDS),
        default=None,
        help="Override speech-to-text backend.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Custom path to desktop_config.json (default: ~/.pockethid/desktop_config.json).",
    )
    parser.add_argument(
        "--show-token",
        action="store_true",
        help="Ensure config exists, print LAN bridge URL + X-PocketHID-Token, and exit.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging.",
    )
    return parser


def _apply_cli_overrides(config: DesktopConfig, args: argparse.Namespace) -> DesktopConfig:
    if args.lang is not None:
        config.language = args.lang
    if args.hotkey is not None:
        config.hotkey = args.hotkey.strip()
    if args.model is not None:
        config.whisper_model = args.model.strip()
    if args.backend is not None:
        config.stt_backend = args.backend
    if args.lan_port is not None:
        config.lan_port = args.lan_port
    if args.lan:
        config.set_lan_enabled(True)
    elif args.no_lan:
        config.set_lan_enabled(False)
    config.validate()
    return config


def _print_lan_pairing_info(config: DesktopConfig, config_path: Path) -> None:
    lan_ip = get_local_lan_ip()
    print("PocketHID Desktop Companion — LAN Bridge Info")
    print("=" * 48)
    print(f"Config File : {config_path}")
    print(f"LAN Enabled : {config.lan_enabled}")
    print(f"Bind Host   : {config.lan_bind_host}")
    print(f"LAN URL     : http://{lan_ip}:{config.lan_port}")
    print(f"Header Name : {TOKEN_HEADER}")
    print(f"Auth Token  : {config.lan_token}")
    print("=" * 48)
    print("Enter the LAN IP, Port, and Auth Token in PocketHID Android Settings.")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the PocketHID Desktop Companion CLI."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cfg_path = args.config if args.config is not None else default_config_path()
    try:
        config = load_config(config_path=cfg_path)
        if not cfg_path.exists() or not config.lan_token:
            save_config(config, config_path=cfg_path)
        config = _apply_cli_overrides(config, args)
    except ValueError as exc:
        logger.error("Invalid configuration: %s", exc)
        return 2

    if args.show_token:
        save_config(config, config_path=cfg_path)
        _print_lan_pairing_info(config, cfg_path)
        return 0

    try:
        stt_engine = create_stt_engine(config)
    except ValueError as exc:
        logger.error("Failed to initialize STT backend: %s", exc)
        return 2

    recorder = SoundDeviceRecorder(
        sample_rate=config.sample_rate,
        max_record_seconds=config.max_record_seconds,
    )
    injector = Win32TextInjector()
    controller = DesktopCompanionController(
        config=config,
        recorder=recorder,
        stt_engine=stt_engine,
        injector=injector,
        config_path=cfg_path,
    )
    recorder.on_max_duration = lambda: controller.stop_recording()

    lan_lock = threading.Lock()
    lan_server_holder: list[DesktopLanServer | None] = [None]

    def _is_lan_running() -> bool:
        with lan_lock:
            srv = lan_server_holder[0]
            return srv is not None and srv.is_running

    def _set_lan_running(enabled: bool, *, persist: bool = True) -> bool:
        with lan_lock:
            current = lan_server_holder[0]
            if enabled:
                if current is not None and current.is_running:
                    return True
                config.set_lan_enabled(True)
                token = config.ensure_lan_token()
                if persist:
                    save_config(config, config_path=cfg_path)
                server = DesktopLanServer(
                    host=config.lan_bind_host,
                    port=config.lan_port,
                    token=token,
                    target=controller,
                )
                server.start()
                lan_server_holder[0] = server
                return True

            if current is not None:
                current.stop()
                lan_server_holder[0] = None
            config.set_lan_enabled(False)
            if persist:
                save_config(config, config_path=cfg_path)
            return False

    hotkey_listener: GlobalHotkeyListener | None = None
    hotkey_error: str | None = None
    try:
        hotkey_listener = GlobalHotkeyListener(
            config.hotkey,
            callback=controller.toggle_recording,
        )
        hotkey_listener.start()
    except Exception as exc:
        hotkey_error = str(exc)
        logger.error("Could not register global hotkey '%s': %s", config.hotkey, exc)
        if args.headless and not config.lan_enabled:
            return 1

    if config.lan_enabled:
        try:
            _set_lan_running(True, persist=False)
            logger.info(
                "LAN Bridge ready at http://%s:%s (run with --show-token to view secret).",
                get_local_lan_ip(),
                config.lan_port,
            )
        except Exception as exc:
            logger.error("Failed to start LAN bridge: %s", exc)
            if hotkey_listener is not None:
                hotkey_listener.stop()
            return 1

    try:
        if args.headless:
            stop_event = threading.Event()

            def _handle_sigint(_signum: int, _frame: object) -> None:
                stop_event.set()

            signal.signal(signal.SIGINT, _handle_sigint)
            logger.info(
                "PocketHID Desktop Companion running in headless mode "
                "(hotkey=%s, lang=%s, backend=%s). Press Ctrl+C to exit.",
                config.hotkey,
                config.language,
                stt_engine.name,
            )
            while not stop_event.is_set():
                stop_event.wait(timeout=0.5)
        else:
            from pockethid_desktop.ui_tray import TrayApp

            tray_app = TrayApp(
                controller=controller,
                on_toggle_lan=_set_lan_running,
                is_lan_running=_is_lan_running,
                config_path=cfg_path,
            )
            recorder.on_level = tray_app.pill.post_audio_level
            if hotkey_error:
                tray_app.pill.post_toast(f"Hotkey lỗi: {config.hotkey}")
            tray_app.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        if hotkey_listener is not None:
            hotkey_listener.stop()
        with lan_lock:
            if lan_server_holder[0] is not None:
                lan_server_holder[0].stop()
                lan_server_holder[0] = None
        recorder.cancel()

    return 0


if __name__ == "__main__":
    sys.exit(main())
