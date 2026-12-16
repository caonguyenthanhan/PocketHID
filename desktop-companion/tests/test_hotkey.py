"""Unit tests for Windows global hotkey parsing and listener validation."""

from __future__ import annotations

import pytest

from pockethid_desktop.hotkey import (
    GlobalHotkeyListener,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOD_WIN,
    parse_hotkey,
)


def test_parse_default_ctrl_alt_space() -> None:
    spec = parse_hotkey("ctrl+alt+space")
    assert spec.modifiers == (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT)
    assert spec.vk == 0x20
    assert spec.canonical == "ctrl+alt+space"


def test_parse_aliases_and_ordering() -> None:
    spec = parse_hotkey("  Shift + Control + Spacebar ", no_repeat=False)
    assert spec.modifiers == (MOD_CONTROL | MOD_SHIFT)
    assert spec.vk == 0x20
    assert spec.canonical == "ctrl+shift+space"


def test_parse_standalone_function_key_f13() -> None:
    spec = parse_hotkey("F13")
    assert spec.modifiers == MOD_NOREPEAT
    assert spec.vk == 0x7C
    assert spec.canonical == "f13"


def test_parse_win_letter_combo() -> None:
    spec = parse_hotkey("super+alt+v")
    assert spec.modifiers == (MOD_WIN | MOD_ALT | MOD_NOREPEAT)
    assert spec.vk == ord("V")
    assert spec.canonical == "alt+win+v"


@pytest.mark.parametrize(
    "bad_hotkey",
    [
        "",
        "   ",
        "ctrl+alt",
        "ctrl++space",
        "ctrl+a+b",
        "ctrl+f25",
        "ctrl+nonexistentkey",
    ],
)
def test_parse_invalid_hotkey_raises_value_error(bad_hotkey: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(bad_hotkey)


def test_listener_validates_hotkey_on_init_and_guards_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError):
        GlobalHotkeyListener("ctrl+alt", callback=lambda: None)

    listener = GlobalHotkeyListener("ctrl+alt+space", callback=lambda: None)
    assert listener.spec.canonical == "ctrl+alt+space"
    assert listener.is_running is False

    monkeypatch.setattr("pockethid_desktop.hotkey.sys.platform", "linux")
    with pytest.raises(RuntimeError, match="Windows"):
        listener.start()
