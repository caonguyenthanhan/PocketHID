"""Comprehensive unit & integration tests for PocketHID v2.1.0 AI Control & Agent."""

from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.agent_engine import (
    AgentCommandEngine,
    AgentSafetyLevel,
    classify_hotkey_safety,
    parse_hotkey_string,
)
from pockethid_desktop.app import AppState, ControllerEvent, DesktopCompanionController
from pockethid_desktop.bt_server import DesktopBluetoothServer, encode_bt_frame
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.lan_server import DesktopLanServer, TOKEN_HEADER
from pockethid_desktop.tiny_ai_editor import TinyAiEditor
from pockethid_desktop.win32_injector import (
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    VK_CONTROL,
    VK_LWIN,
    VK_V,
    build_hotkey_inputs,
    format_hotkey_label,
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
# 1. Win32 Multi-Key Chord Builder (Win+V, Ctrl+Shift+T, Extended Keys)
# ---------------------------------------------------------------------------


def test_build_hotkey_inputs_win_v_extended_flag_and_order() -> None:
    events = build_hotkey_inputs(("win", "v"))
    assert len(events) == 4
    # Win down (EXTENDEDKEY), V down, V up, Win up (EXTENDEDKEY | KEYUP)
    assert events[0].ki.wVk == VK_LWIN
    assert events[0].ki.dwFlags == KEYEVENTF_EXTENDEDKEY
    assert events[1].ki.wVk == VK_V
    assert events[1].ki.dwFlags == 0
    assert events[2].ki.wVk == VK_V
    assert events[2].ki.dwFlags == KEYEVENTF_KEYUP
    assert events[3].ki.wVk == VK_LWIN
    assert events[3].ki.dwFlags == (KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP)

    assert format_hotkey_label(("win", "v")) == "Win + V"
    assert format_hotkey_label(("ctrl", "shift", "t")) == "Ctrl + Shift + T"
    assert parse_hotkey_string("control + shift + t") == ("ctrl", "shift", "t")


# ---------------------------------------------------------------------------
# 2. Tier-1 Instant Hotkey, Phonetic VI/EN Aliases, Intents, Chains & Macros
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected_keys"),
    [
        ("mở windows v", [("win", "v")]),
        ("windows về", [("win", "v")]),
        ("uyn vê", [("win", "v")]),
        ("mở lịch sử clipboard", [("win", "v")]),
        ("control c", [("ctrl", "c")]),
        ("căn trôn xê", [("ctrl", "c")]),
        ("control v", [("ctrl", "v")]),
        ("côn trôn về", [("ctrl", "v")]),
        ("control shift t", [("ctrl", "shift", "t")]),
        ("mở lại tab vừa đóng", [("ctrl", "shift", "t")]),
        ("an táp", [("alt", "tab")]),
        ("chuyển cửa sổ", [("alt", "tab")]),
        ("chụp màn hình", [("win", "shift", "s")]),
        ("về màn hình chính", [("win", "d")]),
        ("đóng tab này", [("ctrl", "w")]),
        ("tải lại trang", [("f5",)]),
        ("tắt tiếng", [("volume_mute",)]),
    ],
)
def test_agent_tier1_instant_hotkeys_and_phonetic_vietnamese(
    utterance: str, expected_keys: list[tuple[str, ...]]
) -> None:
    engine = AgentCommandEngine()
    plan = engine.plan(utterance)
    assert plan.tier == "tier1_instant"
    assert plan.safety == AgentSafetyLevel.GREEN
    assert [s.keys for s in plan.steps] == expected_keys


def test_agent_multi_step_chain_and_custom_macros() -> None:
    engine = AgentCommandEngine(
        macros={"mở nhanh lịch sử": "win+v", "copy dán": "ctrl+c; ctrl+v"}
    )

    # Multi-step natural chain
    chain = engine.plan("chọn tất cả rồi sao chép rồi chuyển cửa sổ rồi dán")
    assert chain.tier == "tier1_instant"
    assert chain.safety == AgentSafetyLevel.GREEN
    assert [s.keys for s in chain.steps] == [
        ("ctrl", "a"),
        ("ctrl", "c"),
        ("alt", "tab"),
        ("ctrl", "v"),
    ]
    assert chain.steps[2].sleep_after_ms >= 200  # Window switch pause before paste!

    # Custom user macros
    m1 = engine.plan("mở nhanh lịch sử")
    assert m1.tier == "tier1_macro"
    assert [s.keys for s in m1.steps] == [("win", "v")]

    m2 = engine.plan("copy dán")
    assert m2.tier == "tier1_macro"
    assert [s.keys for s in m2.steps] == [("ctrl", "c"), ("ctrl", "v")]


# ---------------------------------------------------------------------------
# 3. Three-Tier Safety Guardrails (Green / Yellow / Red)
# ---------------------------------------------------------------------------


def test_agent_three_tier_safety_guardrails() -> None:
    engine = AgentCommandEngine()

    # RED: destructive/system commands hard blocked
    for dangerous in (
        "tắt máy tính ngay",
        "shutdown pc",
        "khởi động lại máy",
        "format ổ c",
        "mở powershell",
    ):
        plan = engine.plan(dangerous)
        assert plan.safety == AgentSafetyLevel.RED
        assert plan.tier == "blocked"
        assert plan.steps == ()
        assert not plan.is_executable

    # YELLOW: high-impact chords require confirmation
    for risky, expected in (
        ("alt f4", ("alt", "f4")),
        ("đóng ứng dụng", ("alt", "f4")),
        ("khóa máy", ("win", "l")),
        ("shift delete", ("shift", "delete")),
        ("win r", ("win", "r")),
    ):
        plan = engine.plan(risky)
        assert plan.safety == AgentSafetyLevel.YELLOW
        assert [s.keys for s in plan.steps] == [expected]
        assert classify_hotkey_safety(expected) == AgentSafetyLevel.YELLOW


# ---------------------------------------------------------------------------
# 4. Tier-2 Local Tiny AI Agent Fallback (Mocked ctranslate2.Generator)
# ---------------------------------------------------------------------------


def test_agent_tier2_tiny_ai_fallback_validates_and_classifies() -> None:
    class _FakeGenResult:
        def __init__(self, ids: list[int]) -> None:
            self.sequences_ids = [ids]

    class _FakeGenerator:
        def __init__(self) -> None:
            self.calls = 0

        def generate_batch(self, prompts: list[list[str]], **_kwargs: object) -> list[_FakeGenResult]:
            self.calls += 1
            return [_FakeGenResult([1, 2])]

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

    editor = TinyAiEditor()
    editor._generator = _FakeGenerator()
    tok = _FakeTokenizer('{"steps":[{"keys":["ctrl","shift","t"],"label":"Mở lại tab"}]}')
    editor._tokenizer = tok

    engine = AgentCommandEngine(tiny_ai_editor=editor, ai_fallback_enabled=True)

    # Tier 1 hit MUST NOT invoke Tiny AI (0 calls!)
    p1 = engine.plan("mở windows v")
    assert p1.tier == "tier1_instant"
    assert editor._generator.calls == 0

    # Complex natural request falls back cleanly to Tier-2 Tiny AI and MUST require
    # YELLOW confirmation (R06: never auto-execute AI-guessed Agent hotkeys).
    p2 = engine.plan("lấy lại cái trang web hồi nãy mới bấm nhầm dấu x")
    assert p2.tier == "tier2_tiny_ai"
    assert p2.safety == AgentSafetyLevel.YELLOW
    assert [s.keys for s in p2.steps] == [("ctrl", "shift", "t")]
    assert editor._generator.calls == 1

    # Even if Tiny AI suggests Alt+F4, Safety Classifier forces YELLOW confirmation!
    tok.decoded = '{"steps":[{"keys":["alt","f4"],"label":"Đóng app"}]}'
    p3 = engine.plan("tắt hẳn chương trình đang mở giúp tôi")
    assert p3.tier == "tier2_tiny_ai"
    assert p3.safety == AgentSafetyLevel.YELLOW

    # If Tiny AI hallucinates an invalid key name, engine rejects safely
    tok.decoded = '{"steps":[{"keys":["ctrl","launch_missile"],"label":"bad"}]}'
    p4 = engine.plan("làm phép màu gì đó")
    assert p4.tier == "unmatched"
    assert p4.steps == ()


# ---------------------------------------------------------------------------
# 5. Controller E2E: PC Mic Agent Mode, Yellow Confirm, BT & LAN Bridges
# ---------------------------------------------------------------------------


def test_controller_agent_pc_mic_yellow_confirm_and_bridges() -> None:
    events: list[ControllerEvent] = []
    recorder = FakeAudioRecorder()
    stt = FakeSTTEngine(transcript="mở windows v")
    injector = FakeTextInjector()
    token = "0123456789abcdef0123456789abcdef"

    controller = DesktopCompanionController(
        config=DesktopConfig(lan_token=token, mic_source="pc"),
        recorder=recorder,
        stt_engine=stt,
        injector=injector,
        on_state_change=events.append,
    )

    # 1. PC Mic Agent mode fires Win+V without typing text!
    assert controller.toggle_agent_recording() == "recording"
    assert controller.get_status()["capture_mode"] == "agent"
    assert controller.toggle_recording() == "transcribing"
    assert controller.wait_until_idle(timeout=3.0)
    assert injector.texts == []
    assert injector.hotkeys == [("win", "v")]
    assert any("Win + V" in e.message for e in events)

    # 2. Yellow-tier command requires explicit confirm before firing keys
    res = controller.execute_agent_utterance("đóng ứng dụng", source="pc")
    assert res["action"] == "agent_confirm"
    assert res["safety"] == "yellow"
    assert injector.hotkeys == [("win", "v")]  # NOT fired yet!
    assert controller.get_status()["pending_confirm_label"] == "Alt + F4"

    # Missing plan_id must be rejected without firing hotkeys (P0 fail-closed)
    rejected = controller.confirm_pending_agent_action()
    assert rejected["action"] == "agent_confirm_rejected"
    assert rejected["reason"] == "missing_plan_id"
    assert injector.hotkeys == [("win", "v")]
    # Wrong source must be rejected without firing hotkeys (P0 fail-closed)
    wrong_src = controller.confirm_pending_agent_action(
        plan_id=res["plan_id"],
        source="phone",
    )
    assert wrong_src["action"] == "agent_confirm_mismatch"
    assert wrong_src["reason"] == "source_mismatch"
    assert injector.hotkeys == [("win", "v")]
    confirmed = controller.confirm_pending_agent_action(
        plan_id=res["plan_id"],
        source="pc",
    )
    assert confirmed["action"] == "agent_executed"
    assert injector.hotkeys == [("win", "v"), ("alt", "f4")]
    assert controller.get_status()["pending_confirm_label"] == ""

    # Dismissing a yellow confirmation never fires keys
    controller.execute_agent_utterance("khóa máy", source="pc")
    assert controller.dismiss_pending_agent_action() is True
    assert injector.hotkeys == [("win", "v"), ("alt", "f4")]

    # 3. Bluetooth RFCOMM bridge pushes start_voice(mode="agent") and executes inject_agent
    controller.set_mic_source("auto", persist=False)
    bt_server = DesktopBluetoothServer(target=controller)
    srv_sock, cli_sock = socket.socketpair()
    worker = threading.Thread(
        target=bt_server.serve_client_socket,
        args=(srv_sock, "AgentPhone"),
        daemon=True,
    )
    worker.start()
    try:
        cli_sock.sendall(encode_bt_frame({"cmd": "hello", "device_name": "Pixel Agent"}))
        assert _read_json_line(cli_sock)["cmd"] == "welcome"
        assert _read_json_line(cli_sock)["cmd"] == "pc_telemetry"
        assert _read_json_line(cli_sock)["cmd"] == "sync_glossary"

        assert controller.toggle_agent_recording() == "recording"
        pushed = _read_json_line(cli_sock)
        assert pushed == {"cmd": "start_voice", "language": "vi", "mode": "agent"}

        cli_sock.sendall(encode_bt_frame({"cmd": "inject_agent", "text": "control c"}))
        ack = _read_json_line(cli_sock)
        assert ack["cmd"] == "ack" and ack["ok"] is True
        assert ack["action"] == "agent_executed"
        assert injector.hotkeys[-1] == ("ctrl", "c")
    finally:
        cli_sock.close()
        worker.join(timeout=2.0)

    # 4. LAN /agent/execute & /trigger/agent require auth token and work end-to-end
    with DesktopLanServer(host="127.0.0.1", port=0, token=token, target=controller) as srv:
        base = f"http://127.0.0.1:{srv.port}"
        st_unauth, _ = _http_json(
            f"{base}/agent/execute", method="POST", token="wrong", payload={"text": "win v"}
        )
        assert st_unauth == 401

        st_ok, body = _http_json(
            f"{base}/agent/execute",
            method="POST",
            token=token,
            payload={"text": "control v"},
        )
        assert st_ok == 200 and body["ok"] is True
        assert body["action"] == "agent_executed"
        assert injector.hotkeys[-1] == ("ctrl", "v")
