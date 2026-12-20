"""Comprehensive v2.0.0 unit & integration tests for Desktop Companion.

Covers:
1. Inline spoken Vietnamese/English punctuation & line-break formatting + compound-word guards.
2. Finish-vs-Cancel voice controls (`finish_voice` + 3s watchdog vs `cancel_voice`).
3. IMA-ADPCM 4-bit audio codec round-trip + BT RFCOMM lock-screen audio streaming into STT.
4. Offline Tiny AI editor (`build_tiny_ai_prompt`, `validate_ai_edit`, `<4` words bypass,
   mocked `ctranslate2.Generator` integration, and `unload()`).
5. Persistent `UsageStatsTracker` (daily buckets, >=2-min battery drain estimator, ROI,
   phone telemetry, CSV export, reset) + Win32 RAM/battery helpers + LAN `/stats` & `/phone/telemetry`.
6. UI helper formatting for Tiny AI modes & models.
"""

from __future__ import annotations

import base64
from datetime import date, timedelta
import json
import math
from pathlib import Path
import socket
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import AppState, DesktopCompanionController
from pockethid_desktop.audio_codec import (
    decode_ima_adpcm_block,
    encode_ima_adpcm_block,
)
from pockethid_desktop.bt_server import DesktopBluetoothServer, encode_bt_frame
from pockethid_desktop.config import (
    DesktopConfig,
    TINY_AI_MEDIUM_MODEL,
    TINY_AI_SMALL_MODEL,
)
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER
from pockethid_desktop.tiny_ai_editor import (
    TinyAiEditor,
    build_tiny_ai_prompt,
    validate_ai_edit,
)
from pockethid_desktop.ui_tray import (
    _format_tiny_ai_mode_display,
    _format_tiny_ai_model_display,
    _parse_tiny_ai_mode_display,
    _parse_tiny_ai_model_display,
)
from pockethid_desktop.usage_stats import UsageStatsTracker
from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommand,
    VoiceCommandParser,
    apply_inline_punctuation,
)
from pockethid_desktop.win32_system import (
    get_laptop_battery_info,
    get_process_memory_mb,
    get_system_memory_info,
)


def _read_json_line(sock: socket.socket) -> dict[str, object]:
    sock.settimeout(3.0)
    buf = bytearray()
    while True:
        chunk = sock.recv(1)
        assert chunk, "Unexpected EOF reading JSON line from socket"
        if chunk == b"\n":
            return json.loads(buf.decode("utf-8"))
        buf.extend(chunk)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    token: str = "",
    payload: dict[str, object] | None = None,
) -> tuple[int, dict[str, object]]:
    headers = {TOKEN_HEADER: token} if token else {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 1. Inline Voice Punctuation & Compound-Word Guards
# ---------------------------------------------------------------------------


def test_inline_voice_punctuation_all_phrases_and_autocap() -> None:
    assert (
        apply_inline_punctuation("hôm nay trời đẹp phẩy đi cà phê chấm xuống dòng nhớ mang áo mưa")
        == "hôm nay trời đẹp, đi cà phê.\nNhớ mang áo mưa"
    )
    assert (
        apply_inline_punctuation("bạn ăn cơm chưa hỏi chấm ngon quá chấm than")
        == "bạn ăn cơm chưa? Ngon quá!"
    )
    assert (
        apply_inline_punctuation("gặp lúc 8 hai chấm 30 nhé chấm phẩy hẹn gặp lại ba chấm")
        == "gặp lúc 8:30 nhé; hẹn gặp lại..."
    )
    assert (
        apply_inline_punctuation("mở ngoặc kép xin chào đóng ngoặc kép mở ngoặc bản nháp đóng ngoặc")
        == '"xin chào" (bản nháp)'
    )
    assert (
        apply_inline_punctuation("danh sách hai chấm gạch đầu dòng mua sữa gạch đầu dòng mua bánh")
        == "danh sách:\n- Mua sữa\n- Mua bánh"
    )
    assert (
        apply_inline_punctuation("đoạn một chấm đoạn mới đoạn hai")
        == "đoạn một.\n\nĐoạn hai"
    )


def test_inline_punctuation_guards_vietnamese_compound_words() -> None:
    # Compound words containing "chấm", "phẩy", "xuống hàng" MUST stay intact!
    assert (
        apply_inline_punctuation("tôi đi chấm công và chấm điểm bài kiểm tra")
        == "tôi đi chấm công và chấm điểm bài kiểm tra"
    )
    assert (
        apply_inline_punctuation("cho thêm nước chấm và muối chấm nhé")
        == "cho thêm nước chấm và muối chấm nhé"
    )
    assert (
        apply_inline_punctuation("anh ấy phẩy tay rồi nhấp phẩy chuột")
        == "anh ấy phẩy tay rồi nhấp phẩy chuột"
    )
    assert (
        apply_inline_punctuation("xe tải đang xuống hàng hóa ở kho")
        == "xe tải đang xuống hàng hóa ở kho"
    )


def test_voice_command_parser_standalone_and_inline_toggle() -> None:
    parser = VoiceCommandParser(
        enable_commands=True,
        append_trailing_space=True,
        enable_inline_punctuation=True,
    )
    # Standalone newline commands still trigger ENTER
    for phrase in ("xuống hàng", "xuống dòng mới", "đoạn mới"):
        res = parser.parse(phrase)
        assert isinstance(res, CommandAction)
        assert res.command == VoiceCommand.ENTER

    # Inline punctuation inside full sentence returns DictationText
    res_text = parser.parse("xin chào phẩy xuống dòng cảm ơn")
    assert isinstance(res_text, DictationText)
    assert res_text.text == "xin chào,\nCảm ơn "

    # Disabling inline punctuation leaves spoken words literal
    parser.enable_inline_punctuation = False
    res_raw = parser.parse("xin chào phẩy xuống hàng cảm ơn")
    assert isinstance(res_raw, DictationText)
    assert res_raw.text == "xin chào phẩy xuống hàng cảm ơn "


# ---------------------------------------------------------------------------
# 2. Finish vs Cancel Voice + 3s Watchdog
# ---------------------------------------------------------------------------


def test_controller_finish_voice_watchdog_and_cancel_voice() -> None:
    pushed: list[tuple[str, str]] = []
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto"),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
    )
    controller.register_phone(
        "Xiaomi 14",
        transport="bluetooth",
        send_command_fn=lambda cmd, lang: (pushed.append((cmd, lang)), True)[1],
    )

    assert controller.toggle_recording() == "recording"
    assert pushed[-1] == ("start_voice", "vi")

    # Stop triggers finish_voice and enters TRANSCRIBING
    assert controller.stop_recording() == "transcribing"
    assert pushed[-1] == ("finish_voice", "vi")
    assert controller.state == AppState.TRANSCRIBING

    # When phone delivers transcript via inject_remote_text, controller returns to IDLE cleanly
    controller.inject_remote_text("chốt câu ngay phẩy rất nhanh", auto_commands=True)
    assert controller.state == AppState.IDLE

    # Cancel sends cancel_voice and immediately returns to IDLE without typing
    assert controller.toggle_recording() == "recording"
    assert controller.cancel_recording() == "idle"
    assert pushed[-1] == ("cancel_voice", "vi")
    assert controller.state == AppState.IDLE


# ---------------------------------------------------------------------------
# 3. IMA-ADPCM Codec Round-Trip + BT Lock-Screen Audio Stream -> STT
# ---------------------------------------------------------------------------


def test_ima_adpcm_encode_decode_roundtrip_snr() -> None:
    sample_rate = 16000
    n = 1600  # 100 ms block
    t = np.arange(n, dtype=np.float64) / sample_rate
    pcm16 = np.round(14000.0 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.int16)

    block = encode_ima_adpcm_block(pcm16)
    assert block.samples == n
    assert block.predictor == int(pcm16[0])
    assert block.step_index == 0
    # 4:1 compression: ~800 bytes for 1600 int16 samples (3200 bytes raw)
    assert len(block.data) == (n - 1 + 1) // 2

    decoded_f32 = decode_ima_adpcm_block(
        block.data, block.predictor, block.step_index, block.samples, as_float32=True
    )
    assert decoded_f32.dtype == np.float32
    assert len(decoded_f32) == n

    ref_f32 = pcm16.astype(np.float32) / 32768.0
    signal_power = float(np.mean(ref_f32 ** 2))
    noise_power = float(np.mean((ref_f32 - decoded_f32) ** 2))
    snr_db = 10.0 * math.log10(signal_power / max(noise_power, 1e-12))
    assert snr_db > 22.0, f"Expected overall IMA-ADPCM SNR > 22 dB, got {snr_db:.1f} dB"

    # Steady-state SNR (after initial 32-sample cold step-index ramp from 0)
    steady_sig = float(np.mean(ref_f32[32:] ** 2))
    steady_noise = float(np.mean((ref_f32[32:] - decoded_f32[32:]) ** 2))
    steady_snr_db = 10.0 * math.log10(steady_sig / max(steady_noise, 1e-12))
    assert steady_snr_db > 28.0, f"Expected steady IMA-ADPCM SNR > 28 dB, got {steady_snr_db:.1f} dB"

    # Error handling on truncated block
    with pytest.raises(ValueError, match="truncated"):
        decode_ima_adpcm_block(block.data[:10], block.predictor, block.step_index, block.samples)


def test_bt_lock_screen_audio_stream_transcribes_and_injects() -> None:
    stt = FakeSTTEngine(transcript="đang khóa màn hình phẩy vẫn gõ được")
    injector = FakeTextInjector()
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token="a" * 32, mic_source="auto"),
        recorder=FakeAudioRecorder(),
        stt_engine=stt,
        injector=injector,
    )

    server = DesktopBluetoothServer(target=controller)
    srv_sock, cli_sock = socket.socketpair()
    worker = threading.Thread(
        target=server.serve_client_socket,
        args=(srv_sock, "LockedPhone"),
        daemon=True,
    )
    worker.start()
    try:
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Xiaomi Locked"}))
        assert _read_json_line(cli_sock)["cmd"] == "welcome"
        assert _read_json_line(cli_sock)["cmd"] == "pc_telemetry"
        assert _read_json_line(cli_sock)["cmd"] == "sync_glossary"

        # Stream 3 x 100ms IMA-ADPCM blocks from locked phone -> PC STT
        cli_sock.sendall(
            encode_bt_frame(
                {
                    "cmd": "audio_start",
                    "codec": "ima_adpcm",
                    "sample_rate": 16000,
                    "language": "vi",
                }
            )
        )
        start_ack = _read_json_line(cli_sock)
        assert start_ack["cmd"] == "ack" and start_ack["ok"] is True

        t = np.arange(1600, dtype=np.float64) / 16000.0
        pcm = np.round(10000.0 * np.sin(2.0 * math.pi * 500.0 * t)).astype(np.int16)
        blk = encode_ima_adpcm_block(pcm)
        b64_data = base64.b64encode(blk.data).decode("ascii")
        for seq in range(3):
            cli_sock.sendall(
                encode_bt_frame(
                    {
                        "cmd": "audio_chunk",
                        "seq": seq,
                        "data": b64_data,
                        "predictor": blk.predictor,
                        "step_index": blk.step_index,
                        "samples": blk.samples,
                    }
                )
            )
        cli_sock.sendall(encode_bt_frame({"cmd": "audio_end", "commit": True}))
        end_ack = _read_json_line(cli_sock)
        assert end_ack["cmd"] == "ack" and end_ack["ok"] is True

        # Sync via ping barrier, then wait for background STT worker
        cli_sock.sendall(encode_bt_frame({"cmd": "ping"}))
        assert _read_json_line(cli_sock) == {"cmd": "pong"}
        assert controller.wait_until_idle(timeout=3.0)

        assert len(stt.calls) == 1
        assert injector.texts == ["đang khóa màn hình, vẫn gõ được "]

        # phone_telemetry over BT updates UsageStatsTracker
        cli_sock.sendall(
            encode_bt_frame(
                {
                    "cmd": "phone_telemetry",
                    "battery_pct": 78,
                    "charging": False,
                    "battery_temp_c": 32.5,
                    "app_ram_mb": 48.2,
                    "sys_ram_used_gb": 5.4,
                    "sys_ram_total_gb": 8.0,
                    "sys_ram_used_pct": 67.5,
                    "screen_locked": True,
                }
            )
        )
        cli_sock.sendall(encode_bt_frame({"cmd": "ping"}))
        assert _read_json_line(cli_sock) == {"cmd": "pong"}
        summary = controller.get_usage_summary()
        assert summary["phone"]["battery_pct"] == 78
        assert summary["phone"]["app_ram_mb"] == 48.2
        assert summary["phone"]["screen_locked"] is True
        assert summary["today"]["utterances_phone"] == 1
    finally:
        cli_sock.close()
        worker.join(timeout=2.0)


# ---------------------------------------------------------------------------
# 4. Tiny AI Editor Guardrails, Mocked Generator & RAM Unload
# ---------------------------------------------------------------------------


def test_tiny_ai_prompt_guardrails_bypass_and_mocked_edit() -> None:
    prompt = build_tiny_ai_prompt("xin chào mọi người", mode="format", language="vi")
    assert "<|im_start|>system" in prompt
    assert "<|im_start|>user\nxin chào mọi người<|im_end|>" in prompt

    # validate_ai_edit strips ChatML & wrapper quotes, rejects preambles & length runaway
    assert validate_ai_edit("xin chào các bạn", '"Xin chào các bạn."') == "Xin chào các bạn."
    assert validate_ai_edit("xin chào các bạn", "Xin chào các bạn.<|im_end|>") == "Xin chào các bạn."
    assert validate_ai_edit("xin chào các bạn", "") is None
    assert validate_ai_edit("xin chào các bạn", "Dưới đây là văn bản đã chỉnh sửa: Xin chào") is None
    assert validate_ai_edit("xin chào các bạn", "Here is the edited text: hi") is None
    assert validate_ai_edit("xin chào các bạn nhé", "a" * 200) is None
    assert validate_ai_edit("đây là một câu rất dài để kiểm tra tỉ lệ", "ngắn") is None

    # Mocked ctranslate2.Generator + Tokenizer
    class _FakeGenResult:
        def __init__(self, ids: list[int]) -> None:
            self.sequences_ids = [ids]

    class _FakeGenerator:
        def __init__(self, output_ids: list[int]) -> None:
            self._output_ids = output_ids
            self.calls = 0

        def generate_batch(self, prompts: list[list[str]], **_kwargs: object) -> list[_FakeGenResult]:
            self.calls += 1
            return [_FakeGenResult(self._output_ids)]

    class _FakeEncoded:
        def __init__(self, tokens: list[str]) -> None:
            self.tokens = tokens

    class _FakeTokenizer:
        def __init__(self, decoded: str) -> None:
            self.decoded = decoded

        def encode(self, text: str, add_special_tokens: bool = False) -> _FakeEncoded:
            return _FakeEncoded(text.split())

        def decode(self, ids: list[int], skip_special_tokens: bool = True) -> str:
            return self.decoded

    editor = TinyAiEditor(model_name=TINY_AI_SMALL_MODEL)
    fake_gen = _FakeGenerator([1, 2, 3])
    fake_tok = _FakeTokenizer("Hôm nay kiểm tra model và RAM trên PC.")
    editor._generator = fake_gen
    editor._tokenizer = fake_tok

    # Mode "off" and <4-word inputs bypass generator completely (0 calls!)
    assert editor.edit("hôm nay kiểm tra mua đồ và gram", mode="off") == "hôm nay kiểm tra mua đồ và gram"
    assert editor.edit("xin chào bạn", mode="format") == "xin chào bạn"
    assert fake_gen.calls == 0

    # Valid edit runs generator and sets last_edit_changed=True
    edited = editor.edit("hôm nay kiểm tra mua đồ và gram trên pc", mode="format", language="vi")
    assert edited == "Hôm nay kiểm tra model và RAM trên PC."
    assert editor.last_edit_changed is True
    assert fake_gen.calls == 1

    # Hallucinated preamble fails open safely to original text
    fake_tok.decoded = "Dưới đây là văn bản đã chỉnh sửa: abc"
    fallback = editor.edit("hôm nay kiểm tra mua đồ và gram trên pc", mode="polish", language="vi")
    assert fallback == "hôm nay kiểm tra mua đồ và gram trên pc"
    assert editor.last_edit_changed is False

    # unload() clears generator & tokenizer cleanly
    assert editor.is_loaded is True
    assert editor.unload() is True
    assert editor.is_loaded is False
    assert editor.unload() is False


# ---------------------------------------------------------------------------
# 5. UsageStatsTracker, Win32 RAM/Battery & LAN /stats + /phone/telemetry
# ---------------------------------------------------------------------------


def test_usage_stats_tracker_persistence_drain_roi_and_csv(tmp_path: Path) -> None:
    stats_file = tmp_path / "usage_stats.json"
    now = [1000.0]
    today = [date(2026, 12, 19)]

    tracker = UsageStatsTracker(
        stats_path=stats_file,
        clock=lambda: now[0],
        date_provider=lambda: today[0],
    )

    # Active & connected time accumulation
    now[0] += 300.0  # 5 minutes
    tracker.tick_activity(phone_connected=True, persist=True)
    assert stats_file.is_file()

    # Record utterances & commands
    tracker.record_utterance(
        source="phone",
        text="một hai ba bốn năm sáu bảy tám chín mười " * 8,  # 80 words
        recording_seconds=30.0,
        ai_edited=True,
    )
    tracker.record_utterance(
        source="pc",
        text="một hai ba bốn năm sáu bảy tám chín mười " * 4,  # 40 words
        recording_seconds=30.0,
        ai_edited=False,
    )
    tracker.record_command(source="phone", recording_seconds=2.0)

    # Real non-charging battery drain estimator: MUST return None before 120s!
    assert tracker.record_laptop_battery_sample(90, False) is None
    now[0] += 60.0
    assert tracker.record_laptop_battery_sample(89, False) is None  # < 120s -> None!
    now[0] += 300.0  # total 360s = 0.1 hr, dropped 2% -> 20%/hr
    rate = tracker.record_laptop_battery_sample(88, False)
    assert rate == pytest.approx(20.0, rel=1e-2)
    # Charging resets estimator -> None
    assert tracker.record_laptop_battery_sample(89, True) is None

    # Yesterday bucket to verify 7-day vs today separation
    today[0] = date(2026, 12, 18)
    tracker.record_utterance(source="pc", text="một hai ba bốn", recording_seconds=5.0)
    today[0] = date(2026, 12, 19)

    summary = tracker.get_summary(
        phone_connected=True,
        phone_device="Pixel 9",
        phone_transport="bluetooth",
        laptop_ram_mb=120.5,
        laptop_sys_mem={"used_gb": 8.0, "total_gb": 20.0, "used_pct": 40.0},
        laptop_battery={"battery_pct": 85, "charging": False, "has_battery": True},
    )
    # Today: 120 words -> 120/40 = 3.0 min manual - 1.033 min recording = ~1.97 min saved
    assert summary["today"]["total_words"] == 120
    assert summary["today"]["ai_edits_count"] == 1
    assert summary["today"]["commands_count"] == 1
    assert summary["today"]["estimated_minutes_saved"] == pytest.approx(1.97, abs=0.05)
    assert summary["last_7_days"]["total_words"] == 124
    assert len(summary["daily_series"]) == 7
    assert summary["laptop"]["app_ram_mb"] == 120.5

    # Reload from disk verifies atomic JSON persistence
    reloaded = UsageStatsTracker(
        stats_path=stats_file,
        clock=lambda: now[0],
        date_provider=lambda: today[0],
    )
    assert reloaded.get_summary()["all_time"]["total_words"] == 124

    # Export CSV
    csv_path = tracker.export_csv(tmp_path / "export.csv")
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    assert "2026-12-19" in csv_text
    assert "estimated_minutes_saved" in csv_text

    # Reset clears everything cleanly
    tracker.reset()
    assert tracker.get_summary()["all_time"]["total_words"] == 0


def test_win32_telemetry_helpers_and_lan_stats_endpoints(tmp_path: Path) -> None:
    ram_mb = get_process_memory_mb()
    sys_mem = get_system_memory_info()
    batt = get_laptop_battery_info()
    assert ram_mb >= 0.0
    assert "total_gb" in sys_mem and "used_pct" in sys_mem
    assert "battery_pct" in batt and "charging" in batt

    token = "0123456789abcdef0123456789abcdef"
    tracker = UsageStatsTracker(stats_path=tmp_path / "lan_stats.json")
    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token),
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        usage_stats=tracker,
    )

    with DesktopLanServer(host="127.0.0.1", port=0, token=token, target=controller) as srv:
        base = f"http://127.0.0.1:{srv.port}"

        # Unauthenticated requests rejected with 401
        st, _ = _http_json(f"{base}/stats", token="bad")
        assert st == 401
        st, _ = _http_json(
            f"{base}/phone/telemetry",
            method="POST",
            token="bad",
            payload={"battery_pct": 50},
        )
        assert st == 401

        # Authenticated POST /phone/telemetry + GET /stats
        st, body = _http_json(
            f"{base}/phone/telemetry",
            method="POST",
            token=token,
            payload={
                "battery_pct": 64,
                "charging": True,
                "app_ram_mb": 52.0,
                "sys_ram_used_gb": 4.2,
                "sys_ram_total_gb": 8.0,
                "sys_ram_used_pct": 52.5,
                "screen_locked": False,
            },
        )
        assert st == 200 and body["ok"] is True

        st, stats_body = _http_json(f"{base}/stats", token=token)
        assert st == 200 and stats_body["ok"] is True
        assert stats_body["phone"]["battery_pct"] == 64
        assert stats_body["phone"]["charging"] is True


def test_ui_tiny_ai_display_label_roundtrips() -> None:
    for mode in ("off", "format", "polish"):
        disp = _format_tiny_ai_mode_display(mode)
        assert _parse_tiny_ai_mode_display(disp) == mode

    for model_id in (TINY_AI_SMALL_MODEL, TINY_AI_MEDIUM_MODEL):
        disp = _format_tiny_ai_model_display(model_id)
        assert _parse_tiny_ai_model_display(disp) == model_id
    assert _parse_tiny_ai_model_display("custom/tiny-qwen") == "custom/tiny-qwen"
