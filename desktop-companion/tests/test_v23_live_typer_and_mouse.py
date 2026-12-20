"""Unit tests for PocketHID Desktop v2.3.0 core modules:

- ``win32_system.get_foreground_window_hwnd``
- ``live_typer`` (``compute_lcp_diff`` & ``InPlaceLiveTyper``)
- ``win32_injector`` (``build_replace_inputs``, ``build_mouse_inputs``,
  ``Win32TextInjector.replace_text``, ``Win32TextInjector.inject_mouse``)
- ``context_glossary`` PWA / Safari / iPhone keywords & PocketHID/PWA aliases
"""

from __future__ import annotations

import ctypes
import sys
import threading
import unicodedata

import pytest

from pockethid_desktop.context_glossary import (
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
    PersonalGlossary,
)
from pockethid_desktop.live_typer import (
    MAX_LIVE_BACKSPACES,
    MAX_LIVE_PARTIAL_CHARS,
    InPlaceLiveTyper,
    compute_lcp_diff,
)
from pockethid_desktop.win32_injector import (
    INPUT,
    INPUT_KEYBOARD,
    INPUT_MOUSE,
    KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MIDDLEDOWN,
    MOUSEEVENTF_MIDDLEUP,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP,
    MOUSEEVENTF_WHEEL,
    VALID_MOUSE_ACTIONS,
    VK_BACK,
    VK_RETURN,
    WHEEL_DELTA,
    Win32TextInjector,
    build_mouse_inputs,
    build_replace_inputs,
)
from pockethid_desktop.win32_system import get_foreground_window_hwnd


# ---------------------------------------------------------------------------
# 1. Foreground HWND Helper
# ---------------------------------------------------------------------------


def test_get_foreground_window_hwnd_non_windows_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert get_foreground_window_hwnd() == 0


def test_get_foreground_window_hwnd_win32_success_and_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    class _FakeFn:
        def __init__(self, value: int | None = None, boom: bool = False) -> None:
            self.value = value
            self.boom = boom
            self.argtypes = None
            self.restype = None

        def __call__(self) -> int | None:
            if self.boom:
                raise OSError("GetForegroundWindow failed")
            return self.value

    class _FakeUser32:
        def __init__(self, value: int | None = None, boom: bool = False) -> None:
            self.GetForegroundWindow = _FakeFn(value=value, boom=boom)

    monkeypatch.setattr(
        ctypes, "WinDLL", lambda *_a, **_kw: _FakeUser32(value=0x12345)
    )
    assert get_foreground_window_hwnd() == 0x12345

    monkeypatch.setattr(ctypes, "WinDLL", lambda *_a, **_kw: _FakeUser32(value=None))
    assert get_foreground_window_hwnd() == 0

    monkeypatch.setattr(ctypes, "WinDLL", lambda *_a, **_kw: _FakeUser32(boom=True))
    assert get_foreground_window_hwnd() == 0


# ---------------------------------------------------------------------------
# 2. compute_lcp_diff & InPlaceLiveTyper
# ---------------------------------------------------------------------------


def test_compute_lcp_diff_pure_append_and_vietnamese_nfc() -> None:
    assert compute_lcp_diff("", "xin chào") == (0, "xin chào")
    assert compute_lcp_diff("xin chào", "xin chào") == (0, "")
    assert compute_lcp_diff("xin chào", "xin chào mọi người") == (0, " mọi người")

    # Mid-sentence Vietnamese diacritic revision: "xin chao ban" -> "xin chào bạn"
    # LCP = "xin ch" (6 chars); old has 6 remaining chars ("ao ban").
    assert compute_lcp_diff("xin chao ban", "xin chào bạn") == (6, "ào bạn")

    # NFD decomposed input must match NFC precomposed 1-codepoint-per-backspace
    nfd_chao = unicodedata.normalize("NFD", "xin chào")
    assert len(nfd_chao) > len("xin chào")
    assert compute_lcp_diff(nfd_chao, "xin chào") == (0, "")
    assert compute_lcp_diff(nfd_chao, "xin cháo") == (2, "áo")


def test_live_typer_pure_append_and_vietnamese_mid_sentence_revision() -> None:
    current_hwnd = 1001
    typer = InPlaceLiveTyper(get_hwnd=lambda: current_hwnd)

    assert not typer.has_active_text
    assert typer.active_text == ""

    # Fresh clause strips leading whitespace and collapses CRLF -> space
    assert typer.plan_partial("   xin\r\nchao") == (0, "xin chao")
    assert typer.has_active_text
    assert typer.active_text == "xin chao"

    # Pure append costs 0 backspaces
    assert typer.plan_partial("xin chao ban") == (0, " ban")
    assert typer.active_text == "xin chao ban"

    # Mid-sentence Vietnamese diacritic revision computes exact NFC backspaces
    bs, ins = typer.plan_partial("xin chào bạn ơi")
    assert (bs, ins) == (6, "ào bạn ơi")
    assert typer.active_text == "xin chào bạn ơi"


def test_live_typer_plan_commit_capitalization_punctuation_and_trailing_space() -> None:
    typer = InPlaceLiveTyper(get_hwnd=lambda: 4004)

    # Case A: Capitalization + punctuation + trailing space
    assert typer.plan_partial("xin chào bạn") == (0, "xin chào bạn")
    assert typer.plan_commit("Xin chào bạn. ") == (12, "Xin chào bạn. ")
    assert typer.active_text == ""
    assert not typer.has_active_text

    # Case B: Suffix-only punctuation + newline + trailing space (0 backspaces!)
    assert typer.plan_partial("Xin chào bạn") == (0, "Xin chào bạn")
    assert typer.plan_commit("Xin chào bạn.\n ") == (0, ".\n ")
    assert typer.active_text == ""
    assert not typer.has_active_text


def test_live_typer_plan_erase_for_command_and_cancel() -> None:
    typer = InPlaceLiveTyper(get_hwnd=lambda: 5005)

    # Empty erase is a safe no-op
    assert typer.plan_erase() == 0

    # Standalone command like "xóa từ" was partially typed -> erased before command runs
    assert typer.plan_partial("xóa từ") == (0, "xóa từ")
    assert typer.plan_erase() == len("xóa từ")
    assert typer.active_text == ""
    assert not typer.has_active_text

    # Explicit cancel erases NFC length cleanly
    nfd_text = unicodedata.normalize("NFD", "tiếng việt")
    typer.plan_partial(nfd_text)
    assert typer.plan_erase() == len("tiếng việt")
    assert not typer.has_active_text


def test_live_typer_window_switch_safety_guard() -> None:
    state = {"hwnd": 1111}
    typer = InPlaceLiveTyper(get_hwnd=lambda: state["hwnd"])

    # 1. Window switch during plan_partial -> 0 backspaces & LATCHES session shut until reset()!
    assert typer.plan_partial("xin chào thế giới") == (0, "xin chào thế giới")
    state["hwnd"] = 2222
    assert typer.plan_partial("lỗi mới") == (0, "")
    assert typer.last_commit_skipped_reason == "window_switched"
    assert typer.active_text == ""
    assert typer.plan_partial("lỗi mới 2") == (0, "")
    assert typer.plan_commit("lỗi cuối") == (0, "")
    assert typer.last_commit_skipped_reason == "window_switched"

    # New session after reset() works normally on window B
    typer.reset()
    assert typer.plan_partial("lỗi mới") == (0, "lỗi mới")
    assert typer.active_text == "lỗi mới"

    # 2. Window switch during plan_commit -> skip injecting into new window (saved to history!)
    state["hwnd"] = 3333
    assert typer.plan_commit("Lời mới. ") == (0, "")
    assert typer.last_commit_skipped_reason == "window_switched"
    assert not typer.has_active_text

    # 3. Window switch during plan_erase -> 0 backspaces in new window!
    state["hwnd"] = 4444
    assert typer.plan_partial("xóa từ") == (0, "xóa từ")
    state["hwnd"] = 5555
    assert typer.plan_erase() == 0
    assert not typer.has_active_text


def test_live_typer_max_backspaces_cap_truncation_and_reset() -> None:
    typer = InPlaceLiveTyper(get_hwnd=lambda: 7777, max_backspaces=5)

    # Partial exceeding max_backspaces latches shut until reset()
    assert typer.plan_partial("abcdefghi") == (0, "abcdefghi")
    assert typer.plan_partial("xyz") == (0, "")
    assert typer.active_text == ""
    assert typer.session_blocked_reason == "diff_too_large"
    assert typer.plan_commit("XYZ. ") == (0, "")
    assert typer.last_commit_skipped_reason == "diff_too_large"

    # Commit exceeding max_backspaces in a new session returns (0, "") without appending duplicate
    typer.reset()
    assert typer.plan_partial("abcdefghi") == (0, "abcdefghi")
    assert typer.plan_commit("XYZ. ") == (0, "")
    assert typer.last_commit_skipped_reason == "diff_too_large"
    assert not typer.has_active_text

    # Erase exceeding max_backspaces caps at max_backspaces
    assert typer.plan_partial("abcdefghij") == (0, "abcdefghij")
    assert typer.plan_erase() == 5
    assert not typer.has_active_text

    # reset() clears tracking without emitting backspaces
    assert typer.plan_partial("tạm dừng") == (0, "tạm dừng")
    typer.reset()
    assert typer.active_text == ""
    assert not typer.has_active_text

    # Truncation at MAX_LIVE_PARTIAL_CHARS
    long_typer = InPlaceLiveTyper(get_hwnd=lambda: 8888)
    bs, ins = long_typer.plan_partial("a" * (MAX_LIVE_PARTIAL_CHARS + 80))
    assert bs == 0
    assert len(ins) == MAX_LIVE_PARTIAL_CHARS
    assert len(long_typer.active_text) == MAX_LIVE_PARTIAL_CHARS
    assert MAX_LIVE_BACKSPACES == 120
    assert MAX_LIVE_PARTIAL_CHARS == 500


def test_live_typer_thread_safety_smoke() -> None:
    typer = InPlaceLiveTyper(get_hwnd=lambda: 9001)
    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            for step in range(25):
                typer.plan_partial(f"câu {idx} bước {step}")
                _ = typer.active_text
                _ = typer.has_active_text
            typer.plan_commit(f"Câu {idx} xong. ")
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    assert errors == []


# ---------------------------------------------------------------------------
# 3. build_replace_inputs & Win32TextInjector.replace_text
# ---------------------------------------------------------------------------


def test_build_replace_inputs_atomic_backspaces_and_unicode() -> None:
    events = build_replace_inputs(3, "ào\n")
    # 3 backspaces (6 events) + 'à' (2) + 'o' (2) + '\n' (2) = 12 events
    assert len(events) == 12
    assert all(isinstance(ev, INPUT) and ev.type == INPUT_KEYBOARD for ev in events)

    # First 6 events: 3x VK_BACK down/up
    for i in range(3):
        down_ev = events[2 * i]
        up_ev = events[2 * i + 1]
        assert down_ev.ki.wVk == VK_BACK
        assert down_ev.ki.dwFlags == 0
        assert up_ev.ki.wVk == VK_BACK
        assert up_ev.ki.dwFlags == KEYEVENTF_KEYUP

    # Next 4 events: 'à' and 'o' as KEYEVENTF_UNICODE pairs
    assert events[6].ki.wVk == 0
    assert events[6].ki.wScan == ord("à")
    assert events[6].ki.dwFlags == KEYEVENTF_UNICODE
    assert events[7].ki.wScan == ord("à")
    assert events[7].ki.dwFlags == (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)

    assert events[8].ki.wScan == ord("o")
    assert events[8].ki.dwFlags == KEYEVENTF_UNICODE
    assert events[9].ki.wScan == ord("o")
    assert events[9].ki.dwFlags == (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)

    # Last 2 events: '\n' -> VK_RETURN down/up
    assert events[10].ki.wVk == VK_RETURN
    assert events[10].ki.dwFlags == 0
    assert events[11].ki.wVk == VK_RETURN
    assert events[11].ki.dwFlags == KEYEVENTF_KEYUP

    # Negative backspaces clamp to 0
    assert build_replace_inputs(-5, "") == []
    assert len(build_replace_inputs(-2, "a")) == 2


def test_win32_injector_replace_text_and_inject_mouse_delegate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    injector = Win32TextInjector()
    captured: list[list[INPUT]] = []
    monkeypatch.setattr(injector, "_send_events", lambda evs: captured.append(evs))

    injector.replace_text(2, "hi")
    assert len(captured) == 1
    assert len(captured[0]) == 8  # 2 backspaces (4) + 2 chars (4)

    injector.inject_mouse(dx=12, dy=-8, wheel=WHEEL_DELTA, action="left_click")
    assert len(captured) == 2
    assert len(captured[1]) == 4  # move + wheel + left_down + left_up


# ---------------------------------------------------------------------------
# 4. build_mouse_inputs (Clamping, Wheel, Actions, Validation)
# ---------------------------------------------------------------------------


def test_build_mouse_inputs_move_clamping_and_wheel() -> None:
    assert build_mouse_inputs() == []

    # Clamping dx, dy to -500..500 and wheel to -1200..1200
    events = build_mouse_inputs(dx=999, dy=-999, wheel=-5000)
    assert len(events) == 2

    move_ev, wheel_ev = events
    assert move_ev.type == INPUT_MOUSE
    assert move_ev.mi.dwFlags == MOUSEEVENTF_MOVE
    assert move_ev.mi.dx == 500
    assert move_ev.mi.dy == -500

    assert wheel_ev.type == INPUT_MOUSE
    assert wheel_ev.mi.dwFlags == MOUSEEVENTF_WHEEL
    assert ctypes.c_int32(wheel_ev.mi.mouseData).value == -1200

    # Positive wheel clamping
    pos_wheel = build_mouse_inputs(wheel=2400)
    assert len(pos_wheel) == 1
    assert pos_wheel[0].mi.dwFlags == MOUSEEVENTF_WHEEL
    assert ctypes.c_int32(pos_wheel[0].mi.mouseData).value == 1200
    assert WHEEL_DELTA == 120


@pytest.mark.parametrize(
    ("action", "expected_flags"),
    [
        ("", []),
        ("left_click", [MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP]),
        (
            "double_click",
            [
                MOUSEEVENTF_LEFTDOWN,
                MOUSEEVENTF_LEFTUP,
                MOUSEEVENTF_LEFTDOWN,
                MOUSEEVENTF_LEFTUP,
            ],
        ),
        ("right_click", [MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP]),
        ("middle_click", [MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP]),
        ("left_down", [MOUSEEVENTF_LEFTDOWN]),
        ("left_up", [MOUSEEVENTF_LEFTUP]),
    ],
)
def test_build_mouse_inputs_button_actions(
    action: str,
    expected_flags: list[int],
) -> None:
    assert action in VALID_MOUSE_ACTIONS
    events = build_mouse_inputs(action=action)
    assert [ev.type for ev in events] == [INPUT_MOUSE] * len(expected_flags)
    assert [ev.mi.dwFlags for ev in events] == expected_flags


@pytest.mark.parametrize("bad_action", ["triple_click", "drag", "right_down", "invalid"])
def test_build_mouse_inputs_invalid_action_raises(bad_action: str) -> None:
    with pytest.raises(ValueError, match="Unsupported mouse action"):
        build_mouse_inputs(action=bad_action)


# ---------------------------------------------------------------------------
# 5. PersonalGlossary PWA / iPhone / PocketHID Additions
# ---------------------------------------------------------------------------


def test_glossary_pwa_safari_iphone_keywords_and_aliases() -> None:
    for kw in ("PWA", "Safari", "iPhone"):
        assert kw in DEFAULT_USER_KEYWORDS

    assert DEFAULT_USER_ALIASES["bị up a"] == "PWA"
    assert DEFAULT_USER_ALIASES["pê đúp a"] == "PWA"
    assert DEFAULT_USER_ALIASES["pô két"] == "PocketHID"

    glossary = PersonalGlossary()
    assert glossary.apply("mở bị up a trên iPhone") == "mở PWA trên iPhone"
    assert glossary.apply("chạy pê đúp a bằng Safari") == "chạy PWA bằng Safari"
    assert glossary.apply("kết nối pô két rất nhanh") == "kết nối PocketHID rất nhanh"
