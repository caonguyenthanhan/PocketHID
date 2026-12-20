"""Unit & integration tests for PocketHID Desktop v2.2.0 features:

- PersonalGlossary (0 ms Auto-Correct + Vietnamese compound-word guards)
- DomainContextWindow (3-sentence sliding memory, window-change reset, TTL expiry, Tiny AI hint)
- Whisper dictation prompt keyword injection (build_dictation_prompt)
- Keyboard-Only Gap Agent commands + VI/EN repeat count (1..10) + special symbols
- End-to-end DesktopCompanionController integration (Phone + PC dictation & Agent)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.agent_engine import AgentCommandEngine, AgentSafetyLevel
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig, load_config, save_config
from pockethid_desktop.context_glossary import (
    DEFAULT_USER_ALIASES,
    DEFAULT_USER_KEYWORDS,
    DomainContextWindow,
    PersonalGlossary,
)
from pockethid_desktop.stt_engine import build_dictation_prompt
from pockethid_desktop.tiny_ai_editor import build_tiny_ai_prompt


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _CapturingTinyAiEditor:
    def __init__(self) -> None:
        self.is_loaded = False
        self.last_edit_changed = False
        self.calls: list[dict[str, Any]] = []

    def edit(
        self,
        text: str,
        *,
        mode: str = "format",
        language: str = "vi",
        context_hint: str = "",
    ) -> str:
        self.calls.append(
            {
                "text": text,
                "mode": mode,
                "language": language,
                "context_hint": context_hint,
            }
        )
        self.last_edit_changed = True
        return f"{text}."

    def plan_agent_steps(self, _text: str, *, local_only: bool = True) -> list[dict[str, Any]] | None:
        _ = local_only
        return None

    def set_model_name(self, _name: str) -> None:
        return None

    def unload(self) -> bool:
        return False


class _RecordingInjector(FakeTextInjector):
    def __init__(self) -> None:
        super().__init__()
        self.hotkeys: list[tuple[str, ...]] = []

    def inject_hotkey(self, keys: tuple[str, ...]) -> None:
        self.hotkeys.append(tuple(keys))


# ---------------------------------------------------------------------------
# 1. PersonalGlossary (0 ms Auto-Correct & Compound Guards)
# ---------------------------------------------------------------------------


def test_personal_glossary_repairs_real_world_vietnamese_tech_mishearings() -> None:
    glossary = PersonalGlossary()

    assert glossary.apply("đánh giá mô hình tia libya") == "đánh giá mô hình Tiny LLM"
    assert glossary.apply("timmy yêu em trên điện thoại") == "Tiny LLM trên điện thoại"
    assert glossary.apply("cần một concert windows đủ lớn") == "cần một Context Window đủ lớn"
    assert glossary.apply("chưa thực sự like cắp sừng") == "chưa thực sự Live Caption"
    assert glossary.apply("tối ưu google earth to test") == "tối ưu Google Speech-to-Text"
    assert glossary.apply("chỉnh sửa rét mây của ri bô này") == "chỉnh sửa README của repo này"
    # Ambiguous single word "asen" is intentionally NOT rewritten globally
    assert glossary.apply("chế độ asen hoạt động ổn định") == "chế độ asen hoạt động ổn định"
    assert glossary.apply("lệnh cho asian xử lý") == "lệnh cho asian xử lý"


def test_personal_glossary_protects_vietnamese_compound_words_for_ap() -> None:
    glossary = PersonalGlossary()

    # Must NOT corrupt Vietnamese compounds containing "áp"
    protected = (
        "áp lực công việc rất lớn",
        "đo huyết áp buổi sáng",
        "áp dụng quy trình mới",
        "điện áp cao thế",
        "áp suất khí quyển",
        "máy biến áp công suất lớn",
        "cơ chế đàn áp và áp đảo",
    )
    for sentence in protected:
        result = glossary.apply(sentence)
        assert "app" not in result.lower(), f"Corrupted compound in {sentence!r} -> {result!r}"
        assert result == sentence

    # Ambiguous single word "áp" is intentionally NOT rewritten globally (preserves electrical terms)
    assert glossary.apply("mở áp này lên giúp tôi") == "mở áp này lên giúp tôi"
    assert glossary.apply("tính năng sẵn có của áp") == "tính năng sẵn có của áp"


def test_personal_glossary_disabled_and_custom_aliases() -> None:
    glossary = PersonalGlossary(aliases={"pô két": "PocketHID"}, enabled=False)
    assert glossary.apply("dùng pô két rất tiện") == "dùng pô két rất tiện"

    glossary.enabled = True
    assert glossary.apply("dùng pô két rất tiện") == "dùng PocketHID rất tiện"


# ---------------------------------------------------------------------------
# 2. DomainContextWindow & Prompt Injection
# ---------------------------------------------------------------------------


def test_domain_context_window_sliding_memory_window_switch_and_ttl() -> None:
    clk = _FakeClock(1000.0)
    ctx = DomainContextWindow(max_sentences=3, ttl_seconds=180.0, clock=clk)

    ctx.record("Câu một về PocketHID.", window_title="VS Code")
    ctx.record("Câu hai về Tiny LLM.", window_title="VS Code")
    ctx.record("Câu ba về Live Caption.", window_title="VS Code")
    ctx.record("Câu bốn về Context Window.", window_title="VS Code")

    snap = ctx.snapshot()
    assert snap["window_title"] == "VS Code"
    assert len(snap["recent_sentences"]) == 3
    assert "Câu một" not in " ".join(snap["recent_sentences"])
    assert "Câu bốn" in snap["recent_sentences"][-1]

    hint = ctx.build_prompt_hint(
        window_title="VS Code",
        keywords=["Tiny LLM", "Context Window", "Live Caption"],
    )
    assert "VS Code" in hint
    assert "Tiny LLM, Context Window, Live Caption" in hint
    assert "Câu bốn về Context Window." in hint

    # Switching to a different app resets stale sentences from VS Code
    hint_zalo = ctx.build_prompt_hint(window_title="Zalo", keywords=["PocketHID"])
    assert "Zalo" in hint_zalo
    assert "Câu bốn" not in hint_zalo

    # Recording in Zalo then letting TTL (>180s) expire clears old context
    ctx.record("Gửi tin nhắn qua Zalo.", window_title="Zalo")
    clk.advance(200.0)
    hint_expired = ctx.build_prompt_hint(window_title="Zalo", keywords=["PocketHID"])
    assert "Gửi tin nhắn qua Zalo" not in hint_expired
    assert "Zalo" in hint_expired


def test_tiny_ai_and_whisper_prompt_include_context_and_keywords() -> None:
    prompt_text = build_tiny_ai_prompt(
        "kiểm tra tia libya",
        mode="format",
        language="vi",
        context_hint="App: VS Code | Từ khóa: Tiny LLM, README",
    )
    assert isinstance(prompt_text, str)
    assert "App: VS Code" in prompt_text
    assert "Tiny LLM, README" in prompt_text

    dict_prompt = build_dictation_prompt(
        "Tiếng Việt có dấu.",
        ["Tiny LLM", "Context Window", "PocketHID"],
    )
    assert "Tiny LLM" in dict_prompt
    assert "Context Window" in dict_prompt
    assert "PocketHID" in dict_prompt


# ---------------------------------------------------------------------------
# 3. Keyboard-Only Gap Agent Commands + Repeats + Special Symbols
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("phrase", "expected_keys", "expected_repeat"),
    [
        ("xuống hàng", ("enter",), 1),
        ("xuống dòng", ("enter",), 1),
        ("xuống 2 hàng", ("enter",), 2),
        ("enter 3 lần", ("enter",), 3),
        ("xuống hàng không gửi", ("shift", "enter"), 1),
        ("xuống dòng không gửi", ("shift", "enter"), 1),
        ("shift enter", ("shift", "enter"), 1),
        ("khoảng cách", ("space",), 1),
        ("dấu cách", ("space",), 1),
        ("cách ra", ("space",), 1),
        ("cách 3 cái", ("space",), 3),
        ("cách ba cái", ("space",), 3),
        ("thụt lề", ("tab",), 1),
        ("tab 2 lần", ("tab",), 2),
        ("lùi lề", ("shift", "tab"), 1),
        ("bỏ thụt lề", ("shift", "tab"), 1),
        ("shift tab 2 lần", ("shift", "tab"), 2),
        ("xóa", ("backspace",), 1),
        ("xóa lùi", ("backspace",), 1),
        ("xóa 3 ký tự", ("backspace",), 3),
        ("backspace 4 lần", ("backspace",), 4),
        ("xóa phải", ("delete",), 1),
        ("delete 2 lần", ("delete",), 2),
        ("xóa 2 từ", ("ctrl", "backspace"), 2),
        ("xóa ba từ", ("ctrl", "backspace"), 3),
        ("xóa từ phải", ("ctrl", "delete"), 1),
        ("xóa 2 từ phải", ("ctrl", "delete"), 2),
        ("đầu dòng", ("home",), 1),
        ("cuối dòng", ("end",), 1),
        ("lên trang", ("pageup",), 1),
        ("xuống trang", ("pagedown",), 1),
        ("trái 4 lần", ("left",), 4),
        ("sang phải 3 lần", ("right",), 3),
        ("lên 3 dòng", ("up",), 3),
        ("xuống 5 dòng", ("down",), 5),
        ("chọn từ trái", ("ctrl", "shift", "left"), 1),
        ("chọn 2 từ phải", ("ctrl", "shift", "right"), 2),
        ("chọn tới đầu dòng", ("shift", "home"), 1),
        ("chọn tới cuối dòng", ("shift", "end"), 1),
        ("đổi bộ gõ", ("ctrl", "shift"), 1),
    ],
)
def test_agent_keyboard_only_gaps_and_repeats(
    phrase: str,
    expected_keys: tuple[str, ...],
    expected_repeat: int,
) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(phrase)
    assert plan.is_executable, f"Expected executable plan for {phrase!r}, got {plan}"
    assert plan.safety == AgentSafetyLevel.GREEN
    assert len(plan.steps) == 1
    assert plan.steps[0].keys == expected_keys
    assert plan.steps[0].repeat == expected_repeat


def test_agent_multi_step_line_delete_select_and_special_symbols() -> None:
    eng = AgentCommandEngine()

    del_head = eng.plan("xóa tới đầu dòng")
    assert [s.keys for s in del_head.steps] == [("shift", "home"), ("backspace",)]
    assert del_head.safety == AgentSafetyLevel.GREEN

    del_tail = eng.plan("xóa tới cuối dòng")
    assert [s.keys for s in del_tail.steps] == [("shift", "end"), ("backspace",)]

    sel_line = eng.plan("chọn nguyên dòng")
    assert [s.keys for s in sel_line.steps] == [("home",), ("shift", "end")]

    for spoken, expected_sym in (
        ("a còng", "@"),
        ("dấu thăng", "#"),
        ("gạch chéo", "/"),
        ("gạch ngược", "\\"),
        ("gạch dưới", "_"),
        ("dấu sao", "*"),
        ("dấu bằng", "="),
    ):
        plan = eng.plan(spoken)
        assert plan.is_executable
        assert plan.safety == AgentSafetyLevel.GREEN
        assert len(plan.steps) == 1
        assert plan.steps[0].text == expected_sym
        assert plan.steps[0].keys == ()

    # Safety guards remain strictly enforced
    assert eng.plan("tắt máy tính").safety == AgentSafetyLevel.RED
    assert eng.plan("đóng cửa sổ").safety == AgentSafetyLevel.YELLOW
    assert eng.plan("xóa vĩnh viễn").safety == AgentSafetyLevel.YELLOW


# ---------------------------------------------------------------------------
# 4. Config Persistence & End-to-End Controller Integration
# ---------------------------------------------------------------------------


def test_config_roundtrip_v22_glossary_and_context_fields(tmp_path: Path) -> None:
    cfg_path = tmp_path / "desktop_config.json"
    cfg = DesktopConfig(
        glossary_enabled=True,
        domain_context_enabled=True,
        user_keywords=["PocketHID", "PSCAD", "TRV"],
        user_aliases={"pét cát": "PSCAD"},
    )
    save_config(cfg, config_path=cfg_path)
    loaded = load_config(config_path=cfg_path)
    assert loaded.glossary_enabled is True
    assert loaded.domain_context_enabled is True
    assert loaded.user_keywords == ["PocketHID", "PSCAD", "TRV"]
    assert loaded.user_aliases == {"pét cát": "PSCAD"}

    default_cfg = DesktopConfig()
    assert len(default_cfg.user_keywords) == len(DEFAULT_USER_KEYWORDS)
    assert default_cfg.user_aliases == DEFAULT_USER_ALIASES


def test_controller_end_to_end_glossary_context_and_repeatable_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "pockethid_desktop.app.get_foreground_window_title",
        lambda max_chars=64: "VS Code - PocketHID",
    )
    ai_editor = _CapturingTinyAiEditor()
    injector = _RecordingInjector()
    cfg = DesktopConfig(
        tiny_ai_mode="format",
        glossary_enabled=True,
        domain_context_enabled=True,
        append_trailing_space=True,
    )
    controller = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=injector,
        tiny_ai_editor=ai_editor,  # type: ignore[arg-type]
    )

    # 1. Dictation applies 0ms PersonalGlossary AND passes DomainContextWindow into Tiny AI
    res = controller.inject_remote_text("kiểm tra tia libya và concert windows không áp lực")
    assert res["action"] == "text"
    assert "Tiny LLM" in res["text"]
    assert "Context Window" in res["text"]
    assert "áp lực" in res["text"]
    assert len(ai_editor.calls) == 1
    assert "VS Code - PocketHID" in ai_editor.calls[0]["context_hint"]

    # Second sentence sees the first sentence in DomainContextWindow!
    controller.inject_remote_text("cập nhật rét mây")
    assert len(ai_editor.calls) == 2
    assert "Tiny LLM" in ai_editor.calls[1]["context_hint"]

    # 2. Agent executes repeat count AND special symbols via injector
    rep_res = controller.execute_agent_utterance("cách 3 cái", source="phone")
    assert rep_res["action"] == "agent_executed"
    assert injector.hotkeys == [("space",), ("space",), ("space",)]

    sym_res = controller.execute_agent_utterance("a còng", source="phone")
    assert sym_res["action"] == "agent_executed"
    assert injector.texts[-1] == "@"
