"""Unit tests for Vietnamese & English voice command parsing."""

from __future__ import annotations

import pytest

from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommand,
    VoiceCommandParser,
    parse_command_name,
)


@pytest.mark.parametrize(
    ("utterance", "expected_cmd"),
    [
        ("xuống dòng", VoiceCommand.ENTER),
        ("Xuống dòng.", VoiceCommand.ENTER),
        ("GỬI ĐI!", VoiceCommand.ENTER),
        ("nhấn enter", VoiceCommand.ENTER),
        ("enter", VoiceCommand.ENTER),
        ("new line", VoiceCommand.ENTER),
        ("send...", VoiceCommand.ENTER),
        ("xóa ký tự", VoiceCommand.BACKSPACE),
        ("xoá chữ!", VoiceCommand.BACKSPACE),
        ("Backspace", VoiceCommand.BACKSPACE),
        ("xóa từ", VoiceCommand.DELETE_WORD),
        ("Xoá từ?", VoiceCommand.DELETE_WORD),
        ("delete word", VoiceCommand.DELETE_WORD),
        ("chọn tất cả", VoiceCommand.SELECT_ALL),
        ("Select all.", VoiceCommand.SELECT_ALL),
        ("sao chép", VoiceCommand.COPY),
        ("copy!", VoiceCommand.COPY),
        ("dán", VoiceCommand.PASTE),
        ("dán ra.", VoiceCommand.PASTE),
        ("paste", VoiceCommand.PASTE),
        ("hoàn tác", VoiceCommand.UNDO),
        ("quay lại thao tác", VoiceCommand.UNDO),
        ("undo", VoiceCommand.UNDO),
        ("tab", VoiceCommand.TAB),
        ("thụt lề.", VoiceCommand.TAB),
        ("thoát", VoiceCommand.ESCAPE),
        ("hủy!", VoiceCommand.ESCAPE),
        ("huỷ", VoiceCommand.ESCAPE),
        ("escape", VoiceCommand.ESCAPE),
    ],
)
def test_recognizes_vi_and_en_voice_commands(
    utterance: str, expected_cmd: VoiceCommand
) -> None:
    parser = VoiceCommandParser(enable_commands=True)
    result = parser.parse(utterance)
    assert isinstance(result, CommandAction)
    assert result.command == expected_cmd


def test_normal_vietnamese_sentences_do_not_false_trigger_commands() -> None:
    parser = VoiceCommandParser(enable_commands=True)
    sentence = "Hôm nay tôi hoàn thiện báo cáo rồi gửi đi cho nhóm nhé!"
    result = parser.parse(sentence)
    assert isinstance(result, DictationText)
    assert result.text == sentence


def test_dictation_punctuation_cleanup_and_trailing_space() -> None:
    parser = VoiceCommandParser(enable_commands=True, append_trailing_space=True)
    result = parser.parse("  Xin chào  ,  Tiếng Việt có dấu ư ơ đ  ? ")
    assert isinstance(result, DictationText)
    assert result.text == "Xin chào, Tiếng Việt có dấu ư ơ đ? "


def test_consecutive_utterances_with_trailing_space_never_glue_and_commands_stay_clean() -> None:
    parser = VoiceCommandParser(enable_commands=True, append_trailing_space=True)

    first = parser.parse("xem xét lại cái mạng lan")
    second = parser.parse("vì người dùng không nhớ IP")
    assert isinstance(first, DictationText)
    assert isinstance(second, DictationText)
    assert first.text == "xem xét lại cái mạng lan "
    assert second.text == "vì người dùng không nhớ IP "
    assert first.text + second.text == "xem xét lại cái mạng lan vì người dùng không nhớ IP "

    # Single space even when input already ended with space
    already_spaced = parser.parse("chào bạn ")
    assert isinstance(already_spaced, DictationText)
    assert already_spaced.text == "chào bạn "

    # Trailing newline does NOT get an extra trailing space
    with_newline = parser.parse("dòng một\n")
    assert isinstance(with_newline, DictationText)
    assert with_newline.text == "dòng một\n"

    # Voice commands NEVER get converted into text or padded with spaces
    for cmd_phrase, expected in (
        ("xuống dòng", VoiceCommand.ENTER),
        ("xóa ký tự", VoiceCommand.BACKSPACE),
        ("xóa từ", VoiceCommand.DELETE_WORD),
    ):
        parsed_cmd = parser.parse(cmd_phrase)
        assert isinstance(parsed_cmd, CommandAction)
        assert parsed_cmd.command == expected


def test_commands_can_be_disabled_for_literal_typing() -> None:
    parser = VoiceCommandParser(enable_commands=False)
    result = parser.parse("xuống dòng")
    assert isinstance(result, DictationText)
    assert result.text == "xuống dòng"


def test_blank_input_returns_none() -> None:
    parser = VoiceCommandParser()
    assert parser.parse("") is None
    assert parser.parse("   \t\n  ") is None


def test_parse_command_name() -> None:
    assert parse_command_name("ENTER") == VoiceCommand.ENTER
    assert parse_command_name("delete-word") == VoiceCommand.DELETE_WORD
    assert parse_command_name("select all") == VoiceCommand.SELECT_ALL
    with pytest.raises(ValueError, match="Unknown voice command"):
        parse_command_name("reboot_pc")
