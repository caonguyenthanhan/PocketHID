"""CLI entrypoint for PocketHID Windows Desktop Companion.

Usage examples:
    python -m pockethid_desktop
    python -m pockethid_desktop --headless --lang vi --hotkey ctrl+alt+space
    python -m pockethid_desktop --lan --model small
    python -m pockethid_desktop --show-token
    python -m pockethid_desktop --self-test
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import signal
import socket
import stat
import sys
import threading
import traceback
from typing import Any, Callable, Sequence
import urllib.request

from pockethid_desktop import __version__
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.audio_recorder import SoundDeviceRecorder
from pockethid_desktop.bt_server import (
    DesktopBluetoothServer,
    VOICE_SERVICE_UUID,
)
from pockethid_desktop.config import (
    DesktopConfig,
    VALID_LANGUAGES,
    VALID_MIC_SOURCES,
    VALID_STT_BACKENDS,
    default_config_path,
    default_log_path,
    default_stats_path,
    generate_lan_token,
    get_local_lan_ip,
    load_config,
    save_config,
)
from pockethid_desktop.hotkey import GlobalHotkeyListener
from pockethid_desktop.lan_server import (
    DesktopLanServer,
    LanDiscoveryResponder,
    TOKEN_HEADER,
)
from pockethid_desktop.stt_engine import create_stt_engine
from pockethid_desktop.transcript_history import TranscriptHistory, default_history_path
from pockethid_desktop.usage_stats import UsageStatsTracker
from pockethid_desktop.win32_injector import Win32TextInjector, build_text_inputs

logger = logging.getLogger("pockethid_desktop")

SINGLE_INSTANCE_MUTEX_NAME: str = "Local\\PocketHID_Desktop_Companion_v1"
SINGLE_INSTANCE_WAKE_EVENT_NAME: str = "Local\\PocketHID_Desktop_Companion_Wake_v1"
ERROR_ALREADY_EXISTS: int = 183
EVENT_MODIFY_STATE: int = 0x0002
WAIT_OBJECT_0: int = 0x00000000
MB_OK: int = 0x00000000
MB_ICONERROR: int = 0x00000010
MB_ICONINFORMATION: int = 0x00000040
LOG_MAX_BYTES: int = 1_048_576
LOG_BACKUP_COUNT: int = 2


def show_windows_message_box(
    title: str,
    message: str,
    *,
    flags: int = MB_OK | MB_ICONINFORMATION,
) -> bool:
    """Display a native Win32 MessageBoxW dialog on Windows (no-op elsewhere)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MessageBoxW.argtypes = (
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        )
        user32.MessageBoxW.restype = ctypes.c_int
        user32.MessageBoxW(None, message, title, flags)
        return True
    except Exception:
        logger.debug("MessageBoxW call failed", exc_info=True)
        return False


class _WindowsSingleInstanceGuard:
    """Windows named-mutex + wake-event guard preventing duplicate GUI instances.

    The primary instance owns both the named mutex and an auto-reset Win32 Event.
    When a user re-launches PocketHID Desktop while it is already running (e.g.
    hidden in the system tray), the secondary instance fails ``acquire()``,
    calls ``signal_existing_instance()`` to pulse the wake event, and exits
    cleanly while the running instance brings its floating pill back to the
    foreground.
    """

    def __init__(
        self,
        mutex_name: str = SINGLE_INSTANCE_MUTEX_NAME,
        wake_event_name: str | None = None,
    ) -> None:
        self._mutex_name = mutex_name
        if wake_event_name is None:
            self._wake_event_name = (
                SINGLE_INSTANCE_WAKE_EVENT_NAME
                if mutex_name == SINGLE_INSTANCE_MUTEX_NAME
                else f"{mutex_name}_Wake"
            )
        else:
            self._wake_event_name = wake_event_name
        self._handle: int | None = None
        self._wake_handle: int | None = None
        self._kernel32: Any = None
        self._wake_stop = threading.Event()
        self._wake_thread: threading.Thread | None = None

    @staticmethod
    def _load_kernel32() -> Any:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        )
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateEventW.argtypes = (
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        )
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.OpenEventW.argtypes = (
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        )
        kernel32.OpenEventW.restype = wintypes.HANDLE
        kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
        kernel32.SetEvent.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL
        return kernel32

    def acquire(self) -> bool:
        """Acquire the named mutex; return False if another instance is already running."""
        if sys.platform != "win32":
            return True

        kernel32 = self._load_kernel32()
        handle = kernel32.CreateMutexW(None, False, self._mutex_name)
        err = ctypes.get_last_error()
        if not handle:
            logger.warning("CreateMutexW failed (WinError %s); continuing anyway.", err)
            return True

        if err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False

        self._kernel32 = kernel32
        self._handle = int(handle)

        # Create auto-reset wake event (bManualReset=False, bInitialState=False)
        wake_handle = kernel32.CreateEventW(None, False, False, self._wake_event_name)
        if wake_handle:
            self._wake_handle = int(wake_handle)
        else:
            logger.debug(
                "CreateEventW failed for %s (WinError %s)",
                self._wake_event_name,
                ctypes.get_last_error(),
            )
        return True

    def signal_existing_instance(self) -> bool:
        """Pulse the running primary instance's named wake event via OpenEventW+SetEvent."""
        if sys.platform != "win32":
            return False

        try:
            kernel32 = self._kernel32 or self._load_kernel32()
            handle = kernel32.OpenEventW(
                EVENT_MODIFY_STATE, False, self._wake_event_name
            )
            if not handle:
                return False
            try:
                return bool(kernel32.SetEvent(handle))
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            logger.debug("signal_existing_instance failed", exc_info=True)
            return False

    def start_wake_listener(self, on_wake: Callable[[], None]) -> bool:
        """Start a daemon thread waiting on the named wake event and invoking ``on_wake``."""
        if sys.platform != "win32" or self._wake_handle is None or self._kernel32 is None:
            return False
        if self._wake_thread is not None and self._wake_thread.is_alive():
            return True

        self._wake_stop.clear()
        kernel32 = self._kernel32
        wake_handle = self._wake_handle

        def _watch_loop() -> None:
            while not self._wake_stop.is_set():
                try:
                    res = int(kernel32.WaitForSingleObject(wake_handle, 250))
                except Exception:
                    logger.debug("WaitForSingleObject failed in wake listener", exc_info=True)
                    break
                if res == WAIT_OBJECT_0 and not self._wake_stop.is_set():
                    try:
                        on_wake()
                    except Exception:
                        logger.exception("Error inside single-instance wake callback")

        thread = threading.Thread(
            target=_watch_loop,
            name="pockethid-wake-listener",
            daemon=True,
        )
        self._wake_thread = thread
        thread.start()
        return True

    def stop_wake_listener(self) -> None:
        """Stop the wake-event listener daemon thread cleanly."""
        self._wake_stop.set()
        thread = self._wake_thread
        self._wake_thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def release(self) -> None:
        """Stop wake listener and release Win32 wake-event & mutex handles cleanly."""
        self.stop_wake_listener()
        if self._wake_handle is not None and self._kernel32 is not None:
            try:
                self._kernel32.CloseHandle(self._wake_handle)
            except Exception:
                pass
            self._wake_handle = None
        if self._handle is not None and self._kernel32 is not None:
            try:
                self._kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def configure_logging(*, verbose: bool = False, log_path: Path | None = None) -> Path:
    """Configure stderr + rotating file logging (``~/.pockethid/desktop.log``)."""
    level = logging.DEBUG if verbose else logging.INFO
    target_log = log_path if log_path is not None else default_log_path()
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid duplicating handlers if main() is invoked multiple times (e.g. in tests)
    existing_file_paths = {
        Path(getattr(h, "baseFilename", "")).resolve()
        for h in root_logger.handlers
        if isinstance(h, RotatingFileHandler)
    }

    has_stream_handler = any(
        type(h) is logging.StreamHandler for h in root_logger.handlers
    )
    if sys.stderr is not None and not has_stream_handler:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)

    try:
        target_log.parent.mkdir(parents=True, exist_ok=True)
        resolved = target_log.resolve()
        if resolved not in existing_file_paths:
            file_handler = RotatingFileHandler(
                target_log,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            root_logger.addHandler(file_handler)
    except OSError:
        # Never abort startup if the log path is temporarily unwritable
        pass

    return target_log


def _safe_print(text: str, *, err: bool = False) -> None:
    stream = sys.stderr if err else sys.stdout
    if stream is not None:
        try:
            print(text, file=stream, flush=True)
        except OSError:
            pass


def run_self_test() -> int:
    """Exercise native ML/audio/UI/networking dependencies and print ``SELF_TEST_OK``.

    Verifies there are no C++ runtime ABI mismatches (e.g. stale ``MSVCP140.dll``
    causing ``0xc0000005`` in ``ctranslate2`` / ``onnxruntime``) inside frozen builds.
    """
    try:
        # 1. PortAudio / sounddevice device query
        import sounddevice as sd

        devices = sd.query_devices()
        default_dev = sd.default.device
        logger.info(
            "Self-test sounddevice OK (devices=%d, default=%s)",
            len(devices),
            default_dev,
        )

        # 2. CTranslate2 native C++ runtime check (exercises std::mutex ABI!)
        import ctranslate2

        compute_types = ctranslate2.get_supported_compute_types("cpu")
        if not compute_types:
            raise RuntimeError("ctranslate2 returned empty CPU compute types.")
        logger.info("Self-test ctranslate2 OK (cpu=%s)", sorted(compute_types))

        # 3. ONNX Runtime native C++ runtime check (used by faster-whisper Silero VAD)
        import onnxruntime as ort

        providers = ort.get_available_providers()
        if not providers:
            raise RuntimeError("onnxruntime returned empty execution providers.")
        logger.info("Self-test onnxruntime OK (providers=%s)", providers)

        # 4. faster-whisper import check
        import faster_whisper
        from faster_whisper import WhisperModel

        if WhisperModel is None:
            raise RuntimeError("faster_whisper.WhisperModel is None.")
        logger.info(
            "Self-test faster_whisper OK (version=%s)",
            getattr(faster_whisper, "__version__", "unknown"),
        )

        # 5. Win32TextInjector UTF-16 event builder check
        _injector = Win32TextInjector()
        events = build_text_inputs("Xin chào Tiếng Việt có dấu ư ơ đ\n🎤")
        if len(events) < 10:
            raise RuntimeError(f"Unexpected UTF-16 event count: {len(events)}")
        logger.info("Self-test Win32TextInjector OK (events=%d)", len(events))

        # 6. Pillow tray icon + offline QR pairing renderer + brand asset check
        from pockethid_desktop.pairing_qr import (
            build_pairing_uri,
            render_pairing_qr_image,
        )
        from pockethid_desktop.ui_tray import draw_tray_icon
        from pockethid_desktop.win32_system import (
            get_pc_display_name,
            resolve_asset_path,
        )

        icon_img = draw_tray_icon(AppState.IDLE, size=64)
        if getattr(icon_img, "size", None) != (64, 64):
            raise RuntimeError(f"Unexpected tray icon size: {getattr(icon_img, 'size', None)}")

        qr_uri = build_pairing_uri(
            pc_name=get_pc_display_name(),
            bt_mac="AA:BB:CC:DD:EE:FF",
            lan_ip="192.168.1.2",
            lan_port=8765,
            lan_token="0" * 32,
        )
        qr_img = render_pairing_qr_image(qr_uri, target_px=184)
        if getattr(qr_img, "size", None) != (184, 184):
            raise RuntimeError(f"Unexpected QR image size: {getattr(qr_img, 'size', None)}")

        ico_path = resolve_asset_path("assets/pockethid.ico")
        if not ico_path.is_file():
            raise RuntimeError(f"Brand icon asset missing: {ico_path}")
        logger.info(
            "Self-test UI/QR/icon OK (tray=%s, qr=%s, ico=%s)",
            icon_img.size,
            qr_img.size,
            ico_path,
        )

        # 7. DesktopLanServer & LanDiscoveryResponder loopback bind/health/stop check
        test_token = generate_lan_token()
        cfg = DesktopConfig(lan_enabled=True, lan_bind_host="127.0.0.1", lan_token=test_token)
        controller = DesktopCompanionController(
            config=cfg,
            recorder=SoundDeviceRecorder(),
            stt_engine=create_stt_engine(cfg),
            injector=_injector,
        )
        with DesktopLanServer(
            host="127.0.0.1", port=0, token=test_token, target=controller
        ) as srv:
            if not srv.is_running or srv.port <= 0:
                raise RuntimeError("DesktopLanServer failed to start on loopback.")
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv.port}/health",
                headers={TOKEN_HEADER: test_token},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if not body.get("ok"):
                    raise RuntimeError(f"Unexpected /health response: {body}")

            with LanDiscoveryResponder(
                lan_port=srv.port, discovery_port=0, bind_host="127.0.0.1"
            ) as disc:
                if not disc.is_running or disc.port <= 0:
                    raise RuntimeError("LanDiscoveryResponder failed to start.")
        logger.info("Self-test DesktopLanServer + LanDiscoveryResponder OK")

        # 8. DesktopBluetoothServer bind + SDP register + SDP delete + stop check
        bt_srv = DesktopBluetoothServer(target=controller)
        bt_started = bt_srv.start()
        if bt_started:
            try:
                if not bt_srv.is_running or bt_srv.rfcomm_channel <= 0:
                    raise RuntimeError(
                        "DesktopBluetoothServer reported started without valid RFCOMM channel."
                    )
                if bt_srv.sdp_register_rc != 0:
                    raise RuntimeError(
                        f"DesktopBluetoothServer SDP register rc={bt_srv.sdp_register_rc} (expected 0)."
                    )
                bt_channel = bt_srv.rfcomm_channel
            finally:
                bt_srv.stop()
            if bt_srv.is_running:
                raise RuntimeError("DesktopBluetoothServer still running after stop().")
            if bt_srv.sdp_delete_rc != 0:
                raise RuntimeError(
                    f"DesktopBluetoothServer SDP delete rc={bt_srv.sdp_delete_rc} (expected 0)."
                )
            logger.info(
                "Self-test DesktopBluetoothServer OK (channel=%d, sdp_register_rc=0, sdp_delete_rc=0)",
                bt_channel,
            )
        else:
            if bt_srv.is_running:
                raise RuntimeError(
                    "DesktopBluetoothServer failed start() but is_running is True."
                )
            logger.info(
                "Self-test DesktopBluetoothServer skipped gracefully (BT adapter unavailable: %s)",
                bt_srv.last_error or "disabled",
            )

        # 9. v2.0.0 checks: ctranslate2.Generator, tokenizers, IMA-ADPCM codec, Win32 RAM/battery telemetry
        import tokenizers  # noqa: F401
        from pockethid_desktop.audio_codec import (
            decode_ima_adpcm_block,
            encode_ima_adpcm_block,
        )
        from pockethid_desktop.win32_system import (
            get_laptop_battery_info,
            get_process_memory_mb,
            get_system_memory_info,
        )

        if not hasattr(ctranslate2, "Generator"):
            raise RuntimeError("ctranslate2.Generator is unavailable.")
        test_pcm = [int(8000 * ((i % 20) - 10) / 10) for i in range(160)]
        encoded_blk = encode_ima_adpcm_block(test_pcm)
        decoded_pcm = decode_ima_adpcm_block(
            encoded_blk.data,
            predictor=encoded_blk.predictor,
            step_index=encoded_blk.step_index,
            num_samples=encoded_blk.samples,
        )
        if len(decoded_pcm) != len(test_pcm):
            raise RuntimeError(
                f"IMA-ADPCM round-trip sample count mismatch: {len(decoded_pcm)} != {len(test_pcm)}"
            )
        proc_ram = get_process_memory_mb()
        sys_ram = get_system_memory_info()
        batt = get_laptop_battery_info()
        logger.info(
            "Self-test v2.0.0 OK (tokenizers=%s, adpcm=%dB, ram=%.1fMB, sys_ram=%s%%, batt=%s%%)",
            getattr(tokenizers, "__version__", "unknown"),
            len(encoded_blk.data),
            proc_ram,
            sys_ram.get("used_pct"),
            batt.get("battery_pct"),
        )

        # 10. v2.1.0 checks: 2-tier AI Control / Agent Engine + multi-key Win32 chord builder
        from pockethid_desktop.agent_engine import AgentCommandEngine, AgentSafetyLevel
        from pockethid_desktop.win32_injector import build_hotkey_inputs

        agent_eng = AgentCommandEngine()
        win_v_plan = agent_eng.plan("mở windows v")
        if not win_v_plan.steps or win_v_plan.steps[0].keys != ("win", "v"):
            raise RuntimeError(f"Agent failed to plan 'mở windows v': {win_v_plan}")
        if win_v_plan.safety != AgentSafetyLevel.GREEN:
            raise RuntimeError(f"Unexpected safety for Win+V: {win_v_plan.safety}")
        chord_events = build_hotkey_inputs(("win", "v"))
        if len(chord_events) != 4:
            raise RuntimeError(f"Unexpected Win+V event count: {len(chord_events)}")
        logger.info("Self-test v2.1.0 Agent Engine OK (Win+V events=%d)", len(chord_events))

        # 11. v2.2.0 checks: PersonalGlossary (0ms + compound guard), DomainContextWindow, Keyboard-Only Agent Gaps
        from pockethid_desktop.context_glossary import DomainContextWindow, PersonalGlossary

        glossary = PersonalGlossary()
        fixed_text = glossary.apply("đánh giá tia libya và concert windows khi chịu áp lực")
        if "Tiny LLM" not in fixed_text or "Context Window" not in fixed_text or "áp lực" not in fixed_text:
            raise RuntimeError(f"Unexpected PersonalGlossary output: {fixed_text!r}")

        ctx_win = DomainContextWindow()
        ctx_win.record("Kiểm tra README của PocketHID.", window_title="VS Code")
        hint = ctx_win.build_prompt_hint(window_title="VS Code", keywords=["Tiny LLM", "PocketHID"])
        if "VS Code" not in hint or "Tiny LLM" not in hint:
            raise RuntimeError(f"Unexpected DomainContextWindow hint: {hint!r}")

        gap_plan = agent_eng.plan("cách 3 cái")
        if not gap_plan.steps or gap_plan.steps[0].keys != ("space",) or gap_plan.steps[0].repeat != 3:
            raise RuntimeError(f"Unexpected Keyboard-Only Gap plan: {gap_plan}")
        sym_plan = agent_eng.plan("a còng")
        if not sym_plan.steps or sym_plan.steps[0].text != "@":
            raise RuntimeError(f"Unexpected symbol plan: {sym_plan}")
        logger.info("Self-test v2.2.0 Glossary + DomainContext + Keyboard-Only Agent OK")

        # 12. v2.3.0 checks: True In-Place Live-Type diff, Win32 Mouse builder, iPhone Safari PWA assets
        from pockethid_desktop.iphone_pwa import (
            build_iphone_pwa_url,
            render_iphone_pwa_html,
            render_pwa_icon_png,
            render_pwa_manifest,
        )
        from pockethid_desktop.live_typer import InPlaceLiveTyper
        from pockethid_desktop.win32_injector import build_mouse_inputs, build_replace_inputs

        typer = InPlaceLiveTyper(get_hwnd=lambda: 1001)
        bs1, ins1 = typer.plan_partial("xin chào")
        bs2, ins2 = typer.plan_commit("Xin chào ")
        if (bs1, ins1) != (0, "xin chào") or bs2 != 8 or ins2 != "Xin chào ":
            raise RuntimeError(f"Unexpected LiveTyper diff: {(bs1, ins1)} / {(bs2, ins2)}")
        if len(build_replace_inputs(2, "ab")) != 8:
            raise RuntimeError("Unexpected build_replace_inputs event count.")
        if len(build_mouse_inputs(dx=10, dy=-5, action="left_click")) != 3:
            raise RuntimeError("Unexpected build_mouse_inputs event count.")
        pwa_url = build_iphone_pwa_url(lan_ip="192.168.1.2", lan_port=8765, lan_token="0" * 32)
        if not pwa_url.startswith("http://192.168.1.2:8765/iphone#token="):
            raise RuntimeError(f"Unexpected iPhone PWA URL: {pwa_url!r}")
        if b"PocketHID" not in render_iphone_pwa_html(pc_name="Test", version=__version__):
            raise RuntimeError("iPhone PWA HTML renderer missing brand marker.")
        if not render_pwa_icon_png(192).startswith(b"\x89PNG"):
            raise RuntimeError("iPhone PWA PNG icon renderer failed.")
        if b"standalone" not in render_pwa_manifest():
            raise RuntimeError("iPhone PWA manifest missing standalone mode.")
        logger.info("Self-test v2.3.0 Live-Type + Win32 Mouse + iPhone Safari PWA OK")

        # 13. v2.4.0 checks: Tone-insensitive phonetic Agent + Last-Write-Wins glossary sync
        for spoken_undo in ("cần cho dắt.", "hân đu.", "thu hồi."):
            p_undo = agent_eng.plan(spoken_undo)
            if not p_undo.steps or p_undo.steps[0].keys != ("ctrl", "z"):
                raise RuntimeError(f"v2.4.0 Agent failed undo for {spoken_undo!r}: {p_undo}")
        p_copy = agent_eng.plan("cân trôn cơ")
        if not p_copy.steps or p_copy.steps[0].keys != ("ctrl", "c"):
            raise RuntimeError(f"v2.4.0 Agent failed copy for 'cân trôn cơ': {p_copy}")
        merge_res = controller.merge_glossary_sync(
            {
                "glossary_enabled": True,
                "domain_context_enabled": True,
                "user_keywords": ["PSCAD", "TRV"],
                "user_aliases": {"pét cát": "PSCAD"},
                "updated_at": 100,
            },
            persist=False,
        )
        if merge_res["action"] != "updated" or controller.config.glossary_updated_at != 100:
            raise RuntimeError(f"v2.4.0 glossary sync failed: {merge_res}")
        stale_res = controller.merge_glossary_sync({"updated_at": 50}, persist=False)
        if stale_res["action"] != "keep_local":
            raise RuntimeError(f"v2.4.0 glossary LWW failed: {stale_res}")
        logger.info("Self-test v2.4.0 Phonetic Agent + Glossary LWW Sync OK")

        logger.info("SELF_TEST_OK")
        _safe_print("SELF_TEST_OK")
        return 0
    except Exception:
        tb = traceback.format_exc()
        logger.error("Self-test failed:\n%s", tb)
        _safe_print(tb, err=True)
        return 1


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="pockethid-desktop",
        description=(
            "PocketHID Windows Desktop Companion: one-hand voice-to-text "
            "(zero-setup Bluetooth RFCOMM voice bridge, Wi-Fi LAN, or offline faster-whisper)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"pockethid-desktop {__version__}",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Verify native dependencies (sounddevice, ctranslate2, onnxruntime, LAN, Bluetooth) and exit.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without system tray icon or floating pill UI.",
    )
    parser.add_argument(
        "--service",
        action="store_true",
        help="Run FastAPI local HTTP/SSE service on 127.0.0.1 for Tauri v2 shell.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="TCP port to bind on 127.0.0.1 in --service mode (0 = ephemeral OS port).",
    )
    parser.add_argument(
        "--token",
        type=str,
        default="",
        help="Required X-PocketHID-Service-Token secret in --service mode.",
    )
    parser.add_argument(
        "--no-bt",
        action="store_true",
        help="Disable the zero-setup Bluetooth RFCOMM voice bridge for this session.",
    )
    lan_group = parser.add_mutually_exclusive_group()
    lan_group.add_argument(
        "--lan",
        action="store_true",
        help="Enable the local Wi-Fi LAN HTTP bridge (binds 0.0.0.0).",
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
        "--mic-source",
        choices=sorted(VALID_MIC_SOURCES),
        default=None,
        help="Override microphone source preference (auto, phone, pc).",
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
        help=(
            "Override faster-whisper model or CTranslate2 repo "
            "(e.g. mad1999/pho-whisper-small-ct2, mad1999/pho-whisper-medium-ct2, "
            "large-v3-turbo, medium, small, base)."
        ),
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
    if args.mic_source is not None:
        config.mic_source = args.mic_source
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
    if getattr(args, "no_bt", False):
        config.bluetooth_bridge_enabled = False
    config.validate()
    return config


def _print_lan_pairing_info(config: DesktopConfig, config_path: Path) -> None:
    lan_ip = get_local_lan_ip()
    lines = [
        f"PocketHID Desktop Companion v{__version__} — Bridge Info",
        "=" * 52,
        f"Config File : {config_path}",
        f"BT Bridge   : {'enabled' if config.bluetooth_bridge_enabled else 'disabled'} ({VOICE_SERVICE_UUID})",
        f"LAN Enabled : {config.lan_enabled}",
        f"Bind Host   : {config.lan_bind_host}",
        f"LAN URL     : http://{lan_ip}:{config.lan_port}",
        f"Discovery   : UDP port {config.discovery_port}",
        f"Mic Source  : {config.mic_source}",
        f"Header Name : {TOKEN_HEADER}",
        f"Auth Token  : {config.lan_token}",
        "=" * 52,
        "Enter the LAN IP, Port, and Auth Token in PocketHID Android Settings.",
    ]
    _safe_print("\n".join(lines))


def _is_stdin_pipe() -> bool:
    """Return True only when ``sys.stdin`` is an attached OS pipe (not tty or DEVNULL)."""
    if sys.stdin is None or sys.stdin.closed:
        return False
    try:
        fd = sys.stdin.fileno()
    except Exception:
        return False
    if sys.platform == "win32":
        try:
            import msvcrt

            handle = msvcrt.get_osfhandle(fd)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetFileType.argtypes = (ctypes.c_void_p,)
            kernel32.GetFileType.restype = wintypes.DWORD
            # FILE_TYPE_PIPE == 0x0003
            return int(kernel32.GetFileType(handle)) == 3
        except Exception:
            return False
    try:
        import os

        return stat.S_ISFIFO(os.fstat(fd).st_mode)
    except OSError:
        return False


def _run_service_mode(
    *,
    args: argparse.Namespace,
    cfg_path: Path,
    log_path: Path,
    controller: DesktopCompanionController,
    recorder: SoundDeviceRecorder,
    is_lan_running: Callable[[], bool],
    get_lan_port: Callable[[], int],
    set_lan_running: Callable[[bool], bool],
    rotate_lan_token: Callable[[str], None],
    hotkey_error: str | None,
    lan_error: str | None,
) -> int:
    """Run the loopback-only FastAPI + uvicorn local service for Tauri v2 shell."""
    import uvicorn
    from pockethid_desktop.service_api import (
        ServiceEventHub,
        copy_text_to_clipboard,
        create_service_app,
    )

    event_hub = ServiceEventHub()
    event_hub.attach_controller(controller)
    recorder.on_level = event_hub.publish_audio_level
    # P0: Never silently overwrite the user's clipboard on skipped/unfocused dictation;
    # text stays safely in TranscriptHistory for manual Copy on Pill or Hub.
    controller.set_unfocused_dictation_callback(None)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", int(args.port)))
        sock.listen(128)
        actual_port = int(sock.getsockname()[1])
    except Exception:
        sock.close()
        recorder.on_level = None
        controller.set_unfocused_dictation_callback(None)
        event_hub.shutdown()
        event_hub.detach_controller(controller)
        raise

    stop_flag = threading.Event()
    server_holder: list[uvicorn.Server | None] = [None]

    def _trigger_shutdown() -> None:
        stop_flag.set()
        event_hub.shutdown()
        srv = server_holder[0]
        if srv is not None:
            srv.should_exit = True

    def _handle_signal(_signum: int, _frame: object) -> None:
        _trigger_shutdown()

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGINT, _handle_signal)
    try:
        signal.signal(signal.SIGTERM, _handle_signal)
    except (ValueError, OSError):
        pass

    port_announced = False

    def _announce_ready() -> None:
        nonlocal port_announced
        if not port_announced:
            port_announced = True
            _safe_print(f"PORT={actual_port}")
            logger.info(
                "PocketHID Desktop Service v%s listening on http://127.0.0.1:%d",
                __version__,
                actual_port,
            )

    app = create_service_app(
        controller=controller,
        service_token=str(args.token).strip(),
        event_hub=event_hub,
        is_lan_running=is_lan_running,
        get_lan_port=get_lan_port,
        on_toggle_lan=set_lan_running,
        on_rotate_token=rotate_lan_token,
        config_path=cfg_path,
        log_path=log_path,
        on_ready=_announce_ready,
    )

    if hotkey_error:
        event_hub.publish(
            "controller_event",
            {
                **controller.get_status(),
                "message": f"Hotkey lỗi: {controller.config.hotkey}",
                "error": hotkey_error,
            },
        )
    elif lan_error:
        event_hub.publish(
            "controller_event",
            {
                **controller.get_status(),
                "message": f"LAN lỗi cổng {controller.config.lan_port}",
                "error": lan_error,
            },
        )

    if controller.resolve_active_source() == "pc":
        controller.prewarm_stt_async()

    if _is_stdin_pipe():
        def _watch_stdin_eof() -> None:
            try:
                while not stop_flag.is_set():
                    if sys.stdin is None or sys.stdin.closed:
                        _trigger_shutdown()
                        return
                    line = sys.stdin.readline()
                    if line == "":
                        logger.info("stdin EOF received; shutting down service.")
                        _trigger_shutdown()
                        return
            except Exception:
                logger.debug("stdin EOF watcher exited", exc_info=True)

        threading.Thread(
            target=_watch_stdin_eof,
            name="pockethid-stdin-eof-watcher",
            daemon=True,
        ).start()

    uv_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=actual_port,
        log_config=None,
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(uv_config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    server_holder[0] = server

    try:
        server.run(sockets=[sock])
    finally:
        stop_flag.set()
        event_hub.shutdown()
        event_hub.detach_controller(controller)
        recorder.on_level = None
        controller.set_unfocused_dictation_callback(None)
        controller.wake_phone_pollers()
        try:
            sock.close()
        except OSError:
            pass
        try:
            signal.signal(signal.SIGINT, prev_sigint)
            signal.signal(signal.SIGTERM, prev_sigterm)
        except (ValueError, OSError):
            pass

    return 0


def _run_companion(
    args: argparse.Namespace,
    cfg_path: Path,
    log_path: Path,
    instance_guard: _WindowsSingleInstanceGuard | None = None,
) -> int:
    is_service_mode = bool(getattr(args, "service", False))
    non_interactive = bool(args.headless or is_service_mode)

    try:
        config = load_config(config_path=cfg_path)
        if not cfg_path.exists() or not config.lan_token:
            save_config(config, config_path=cfg_path)
        config = _apply_cli_overrides(config, args)
    except ValueError as exc:
        logger.error("Invalid configuration: %s", exc)
        if not non_interactive:
            show_windows_message_box(
                "PocketHID Desktop — Lỗi cấu hình",
                f"Cấu hình không hợp lệ:\n{exc}\n\nXem log tại:\n{log_path}",
                flags=MB_OK | MB_ICONERROR,
            )
        return 2

    try:
        stt_engine = create_stt_engine(config)
    except ValueError as exc:
        logger.error("Failed to initialize STT backend: %s", exc)
        if not non_interactive:
            show_windows_message_box(
                "PocketHID Desktop — Lỗi STT",
                f"Không khởi tạo được STT backend:\n{exc}\n\nXem log tại:\n{log_path}",
                flags=MB_OK | MB_ICONERROR,
            )
        return 2

    recorder = SoundDeviceRecorder(
        sample_rate=config.sample_rate,
        max_record_seconds=config.max_record_seconds,
        device=config.audio_input_device or None,
    )
    injector = Win32TextInjector()
    usage_stats = UsageStatsTracker(stats_path=default_stats_path())
    transcript_history = TranscriptHistory(history_path=default_history_path())
    controller = DesktopCompanionController(
        config=config,
        recorder=recorder,
        stt_engine=stt_engine,
        injector=injector,
        usage_stats=usage_stats,
        transcript_history=transcript_history,
        config_path=cfg_path,
    )
    recorder.on_max_duration = lambda: controller.stop_recording()
    recorder.on_chunk = controller.handle_pc_audio_chunk

    lan_lock = threading.Lock()
    lan_server_holder: list[DesktopLanServer | None] = [None]
    discovery_holder: list[LanDiscoveryResponder | None] = [None]

    def _is_lan_running() -> bool:
        with lan_lock:
            srv = lan_server_holder[0]
            return srv is not None and srv.is_running

    def _get_lan_port() -> int:
        with lan_lock:
            srv = lan_server_holder[0]
            if srv is not None and srv.is_running and srv.port > 0:
                return int(srv.port)
        return int(config.lan_port)

    def _stop_lan_locked() -> None:
        disc = discovery_holder[0]
        discovery_holder[0] = None
        if disc is not None:
            try:
                disc.stop()
            except Exception:
                logger.debug("Error stopping UDP discovery responder", exc_info=True)
        srv = lan_server_holder[0]
        lan_server_holder[0] = None
        if srv is not None:
            srv.stop()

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
                try:
                    responder = LanDiscoveryResponder(
                        lan_port=server.port,
                        discovery_port=config.discovery_port,
                        bind_host=config.lan_bind_host,
                    )
                    responder.start()
                    discovery_holder[0] = responder
                except OSError as exc:
                    logger.warning(
                        "Could not bind UDP LAN discovery port %s (%s); "
                        "HTTP LAN bridge remains active for manual IP pairing.",
                        config.discovery_port,
                        exc,
                    )
                return True

            _stop_lan_locked()
            config.set_lan_enabled(False)
            if persist:
                save_config(config, config_path=cfg_path)
            return False

    def _rotate_lan_token(new_token: str) -> None:
        with lan_lock:
            srv = lan_server_holder[0]
            if srv is not None:
                srv.update_token(new_token)

    bt_server: DesktopBluetoothServer | None = None
    controller.set_bluetooth_status_provider(
        lambda: bt_server is not None and bt_server.is_running
    )
    if config.bluetooth_bridge_enabled:
        bt_server = DesktopBluetoothServer(target=controller)
        controller.set_glossary_push_provider(bt_server.push_glossary_sync)
        if bt_server.start():
            logger.info(
                "Bluetooth Voice Bridge ready on RFCOMM channel %d (UUID %s).",
                bt_server.rfcomm_channel,
                bt_server.service_uuid,
            )
        else:
            logger.warning(
                "Bluetooth Voice Bridge could not start (%s); continuing without Bluetooth.",
                bt_server.last_error or "adapter unavailable",
            )

    hotkey_listener: GlobalHotkeyListener | None = None
    agent_hotkey_listener: GlobalHotkeyListener | None = None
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
        if args.headless and not config.lan_enabled and not (
            bt_server is not None and bt_server.is_running
        ):
            if bt_server is not None:
                bt_server.stop()
            return 1

    try:
        agent_hotkey_listener = GlobalHotkeyListener(
            config.agent_hotkey,
            callback=controller.toggle_agent_recording,
        )
        agent_hotkey_listener.start()
    except Exception as exc:
        logger.warning(
            "Could not register Agent hotkey '%s' (%s); pill ⚡ button remains available.",
            config.agent_hotkey,
            exc,
        )
        agent_hotkey_listener = None

    lan_error: str | None = None
    if config.lan_enabled:
        try:
            _set_lan_running(True, persist=False)
            logger.info(
                "LAN Bridge ready at http://%s:%s (UDP discovery %s; run --show-token to view secret).",
                get_local_lan_ip(),
                config.lan_port,
                config.discovery_port,
            )
        except Exception as exc:
            lan_error = str(exc)
            logger.error("Failed to start LAN bridge: %s", exc)
            if args.headless:
                if hotkey_listener is not None:
                    hotkey_listener.stop()
                if bt_server is not None:
                    bt_server.stop()
                return 1

    try:
        if is_service_mode:
            return _run_service_mode(
                args=args,
                cfg_path=cfg_path,
                log_path=log_path,
                controller=controller,
                recorder=recorder,
                is_lan_running=_is_lan_running,
                get_lan_port=_get_lan_port,
                set_lan_running=_set_lan_running,
                rotate_lan_token=_rotate_lan_token,
                hotkey_error=hotkey_error,
                lan_error=lan_error,
            )
        elif args.headless:
            stop_event = threading.Event()

            def _handle_sigint(_signum: int, _frame: object) -> None:
                stop_event.set()

            signal.signal(signal.SIGINT, _handle_sigint)
            logger.info(
                "PocketHID Desktop Companion v%s running in headless mode "
                "(bt=%s, lan=%s, hotkey=%s, lang=%s, mic=%s, backend=%s). Press Ctrl+C to exit.",
                __version__,
                bool(bt_server is not None and bt_server.is_running),
                _is_lan_running(),
                config.hotkey,
                config.language,
                config.mic_source,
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
                on_rotate_token=_rotate_lan_token,
                config_path=cfg_path,
            )
            recorder.on_level = tray_app.pill.post_audio_level
            if instance_guard is not None:
                instance_guard.start_wake_listener(tray_app.wake_to_foreground)
            if hotkey_error:
                tray_app.pill.post_toast(f"Hotkey lỗi: {config.hotkey}")
            elif lan_error:
                tray_app.pill.post_toast(f"LAN lỗi cổng {config.lan_port}")
            if controller.resolve_active_source() == "pc":
                controller.prewarm_stt_async()
            tray_app.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        try:
            usage_stats.tick_activity(phone_connected=False, persist=True)
        except Exception:
            logger.debug("Error flushing usage stats on shutdown", exc_info=True)
        if instance_guard is not None:
            instance_guard.stop_wake_listener()
        if hotkey_listener is not None:
            hotkey_listener.stop()
        if agent_hotkey_listener is not None:
            agent_hotkey_listener.stop()
        if bt_server is not None:
            bt_server.stop()
        with lan_lock:
            _stop_lan_locked()
        recorder.cancel()

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the PocketHID Desktop Companion CLI."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    log_path = configure_logging(verbose=bool(args.verbose))

    if args.self_test:
        return run_self_test()

    cfg_path = args.config if args.config is not None else default_config_path()

    if args.show_token:
        try:
            config = load_config(config_path=cfg_path)
            if not cfg_path.exists() or not config.lan_token:
                save_config(config, config_path=cfg_path)
            config = _apply_cli_overrides(config, args)
        except ValueError as exc:
            logger.error("Invalid configuration: %s", exc)
            return 2
        save_config(config, config_path=cfg_path)
        _print_lan_pairing_info(config, cfg_path)
        return 0

    if args.service:
        if not str(args.token or "").strip():
            logger.error("--service requires a non-empty --token argument.")
            _safe_print("Error: --service requires a non-empty --token argument.", err=True)
            return 2
        if not (0 <= int(args.port) <= 65535):
            logger.error("--port must be between 0 and 65535, got %s.", args.port)
            _safe_print(
                f"Error: --port must be between 0 and 65535, got {args.port}.",
                err=True,
            )
            return 2

    is_gui_mode = not args.headless and not args.service
    instance_guard: _WindowsSingleInstanceGuard | None = None
    if is_gui_mode:
        instance_guard = _WindowsSingleInstanceGuard()
        if not instance_guard.acquire():
            woken = instance_guard.signal_existing_instance()
            logger.info(
                "Another PocketHID Desktop instance is already running "
                "(wake_signaled=%s); exiting cleanly.",
                woken,
            )
            if not woken:
                show_windows_message_box(
                    "PocketHID Desktop",
                    "PocketHID Desktop đang chạy ở khay hệ thống / góc màn hình!",
                    flags=MB_OK | MB_ICONINFORMATION,
                )
            return 0

    try:
        return _run_companion(
            args, cfg_path, log_path, instance_guard=instance_guard
        )
    except Exception as exc:
        logger.exception("Unhandled fatal error in PocketHID Desktop Companion")
        if is_gui_mode:
            show_windows_message_box(
                "PocketHID Desktop — Lỗi khởi chạy",
                (
                    f"PocketHID Desktop gặp lỗi không mong muốn:\n{exc}\n\n"
                    f"Chi tiết đầy đủ đã được ghi vào:\n{log_path}"
                ),
                flags=MB_OK | MB_ICONERROR,
            )
        return 1
    finally:
        if instance_guard is not None:
            instance_guard.release()


if __name__ == "__main__":
    sys.exit(main())
