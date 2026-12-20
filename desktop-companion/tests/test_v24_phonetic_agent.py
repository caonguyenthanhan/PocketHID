"""Unit tests for PocketHID v2.4.0 Tone-Insensitive Phonetic Agent engine."""

from __future__ import annotations

import time
import unicodedata

import pytest

from pockethid_desktop.agent_engine import (
    AgentCommandEngine,
    AgentSafetyLevel,
    _INTENT_TABLE,
    _TEXT_INTENT_TABLE,
    strip_vietnamese_tones,
)
from pockethid_desktop.stt_engine import AGENT_INITIAL_PROMPT


# ---------------------------------------------------------------------------
# 1. Tone-stripping utility
# ---------------------------------------------------------------------------


def test_strip_vietnamese_tones_normalizes_and_is_fast() -> None:
    assert strip_vietnamese_tones("cần cho dắt.") == "can cho dat"
    assert strip_vietnamese_tones("hân đu.") == "han du"
    assert strip_vietnamese_tones("Đóng cửa sổ!") == "dong cua so"
    assert strip_vietnamese_tones("  Cân   Trôn   Về,  ") == "can tron ve"
    assert strip_vietnamese_tones(unicodedata.normalize("NFD", "thu hồi")) == "thu hoi"

    # Must run comfortably under 1 ms per call
    start = time.perf_counter()
    for _ in range(100):
        strip_vietnamese_tones("cân trôn i dài")
    elapsed_ms = (time.perf_counter() - start) * 1000.0 / 100.0
    assert elapsed_ms < 1.0


def test_intent_tables_have_no_conflicting_toneless_collisions() -> None:
    seen_intents: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {}
    for k, v in _INTENT_TABLE.items():
        tk = strip_vietnamese_tones(k)
        if tk in seen_intents:
            existing_keys = [step[0] for step in seen_intents[tk]]
            new_keys = [step[0] for step in v]
            assert existing_keys == new_keys, (
                f"Conflicting toneless intent key {tk!r}: {existing_keys} vs {new_keys}"
            )
        seen_intents[tk] = v

    seen_syms: dict[str, str] = {}
    for k, v in _TEXT_INTENT_TABLE.items():
        tk = strip_vietnamese_tones(k)
        if tk in seen_syms:
            assert seen_syms[tk] == v[0], f"Conflicting toneless symbol {tk!r}"
        seen_syms[tk] = v[0]


# ---------------------------------------------------------------------------
# 2. Real-world desktop.log failures & chains
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected_keys"),
    [
        ("cần cho dắt.", [("ctrl", "z")]),
        ("hân đu.", [("ctrl", "z")]),
        ("thu hồi.", [("ctrl", "z")]),
        ("cân trôn a", [("ctrl", "a")]),
        ("cân trôn cơ", [("ctrl", "c")]),
        ("cân trôn i", [("ctrl", "i")]),
        ("cân trôn i dài", [("ctrl", "y")]),
        ("cân trôn oai", [("ctrl", "y")]),
        ("cân trôn về", [("ctrl", "v")]),
        ("cân trên vê", [("ctrl", "v")]),
        ("cân trên c", [("ctrl", "c")]),
        ("cân tôi xê", [("ctrl", "c")]),
        ("cân tôi v", [("ctrl", "v")]),
        ("cận tình về.", [("ctrl", "v")]),
        ("sếp inter", [("shift", "enter")]),
        ("shift inter", [("shift", "enter")]),
        ("ship enter", [("shift", "enter")]),
        ("xíp in tơ", [("shift", "enter")]),
        ("sip inter. of.........", [("shift", "enter")]),
        ("nhấn nút sếp và nút inter.", [("shift", "enter")]),
        ("cân tôi dắt", [("ctrl", "z")]),
        ("chọn hát", [("ctrl", "a")]),
        ("chọn hát rồi sao chép", [("ctrl", "a"), ("ctrl", "c")]),
        ("chọn hát rồi xóa", [("ctrl", "a"), ("backspace",)]),
        (
            "chọn hát rồi cắt rồi chuyển cửa sổ rồi dán",
            [("ctrl", "a"), ("ctrl", "x"), ("alt", "tab"), ("ctrl", "v")],
        ),
    ],
)
def test_real_world_desktop_log_utterances(
    utterance: str, expected_keys: list[tuple[str, ...]]
) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(utterance)
    assert plan.is_executable, f"Failed for {utterance!r}: {plan}"
    assert plan.tier == "tier1_instant"
    assert plan.safety == AgentSafetyLevel.GREEN
    assert [step.keys for step in plan.steps] == expected_keys


@pytest.mark.parametrize("utterance", ["inter", "in to", "in tờ", "in ter"])
def test_standalone_noisy_enter_aliases_do_not_fire_without_modifier(utterance: str) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(utterance)
    assert not plan.is_executable, f"Should NOT execute standalone {utterance!r}: {plan}"


# ---------------------------------------------------------------------------
# 3. Repeatable Undo / Redo / editing (accented & toneless)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected_keys", "expected_repeat"),
    [
        ("thu hồi 2 lần", ("ctrl", "z"), 2),
        ("hoàn tác 3 lần", ("ctrl", "z"), 3),
        ("làm lại 2 lần", ("ctrl", "y"), 2),
        ("thu hoi 2 lan", ("ctrl", "z"), 2),
        ("hoan tac ba lan", ("ctrl", "z"), 3),
        ("lam lai hai lan", ("ctrl", "y"), 2),
        ("hân đu 2 lần", ("ctrl", "z"), 2),
        ("han du 2 lan", ("ctrl", "z"), 2),
        ("rì đu 2 lần", ("ctrl", "y"), 2),
        ("ri du 2 lan", ("ctrl", "y"), 2),
        ("xoa 3 ky tu", ("backspace",), 3),
        ("xoa 2 tu", ("ctrl", "backspace"), 2),
    ],
)
def test_repeatable_undo_redo_and_toneless_repeats(
    utterance: str, expected_keys: tuple[str, ...], expected_repeat: int
) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(utterance)
    assert plan.is_executable, f"Failed for {utterance!r}: {plan}"
    assert plan.safety == AgentSafetyLevel.GREEN
    assert len(plan.steps) == 1
    assert plan.steps[0].keys == expected_keys
    assert plan.steps[0].repeat == expected_repeat


# ---------------------------------------------------------------------------
# 4. Natural synonyms & full tone-insensitive modifier/letter maps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected_keys"),
    [
        # Undo synonyms
        ("hoàn tác", ("ctrl", "z")),
        ("hoan tac", ("ctrl", "z")),
        ("thu hồi", ("ctrl", "z")),
        ("thu hoi", ("ctrl", "z")),
        ("quay lại", ("ctrl", "z")),
        ("quay lai", ("ctrl", "z")),
        ("lùi lại", ("ctrl", "z")),
        ("lui lai", ("ctrl", "z")),
        ("bỏ bước vừa rồi", ("ctrl", "z")),
        ("bo buoc vua roi", ("ctrl", "z")),
        ("undo", ("ctrl", "z")),
        ("hân đu", ("ctrl", "z")),
        ("ân đu", ("ctrl", "z")),
        ("ăn đu", ("ctrl", "z")),
        ("un đu", ("ctrl", "z")),
        # Redo synonyms
        ("làm lại", ("ctrl", "y")),
        ("lam lai", ("ctrl", "y")),
        ("tiến tới", ("ctrl", "y")),
        ("tien toi", ("ctrl", "y")),
        ("khôi phục thao tác", ("ctrl", "y")),
        ("khoi phuc thao tac", ("ctrl", "y")),
        ("redo", ("ctrl", "y")),
        ("rì đu", ("ctrl", "y")),
        ("ri du", ("ctrl", "y")),
        # Select All synonyms
        ("chọn tất cả", ("ctrl", "a")),
        ("chon tat ca", ("ctrl", "a")),
        ("chọn hết", ("ctrl", "a")),
        ("chon het", ("ctrl", "a")),
        ("chọn hát", ("ctrl", "a")),
        ("chon hat", ("ctrl", "a")),
        ("bôi đen hết", ("ctrl", "a")),
        ("boi den het", ("ctrl", "a")),
        ("bôi đen tất cả", ("ctrl", "a")),
        ("tô đen hết", ("ctrl", "a")),
        # Copy / Paste / Cut / Save / Format (accented & toneless)
        ("sao chep", ("ctrl", "c")),
        ("cóp y", ("ctrl", "c")),
        ("dan vao", ("ctrl", "v")),
        ("pết", ("ctrl", "v")),
        ("cat bo", ("ctrl", "x")),
        ("luu tep", ("ctrl", "s")),
        ("in nghieng", ("ctrl", "i")),
        ("in dam", ("ctrl", "b")),
        ("gach chan", ("ctrl", "u")),
        # Modifier aliases
        ("can cho z", ("ctrl", "z")),
        ("can tron c", ("ctrl", "c")),
        ("can tren v", ("ctrl", "v")),
        ("can toi a", ("ctrl", "a")),
        ("con tron s", ("ctrl", "s")),
        ("con tro b", ("ctrl", "b")),
        ("khon tro u", ("ctrl", "u")),
        ("con trol i", ("ctrl", "i")),
        ("can trol y", ("ctrl", "y")),
        ("con cho dat", ("ctrl", "z")),
        ("uyn do v", ("win", "v")),
        ("win do d", ("win", "d")),
        ("cua so e", ("win", "e")),
        ("sip tab", ("shift", "tab")),
        ("xip enter", ("shift", "enter")),
        ("sep enter", ("shift", "enter")),
        ("on tab", ("alt", "tab")),
        # Letter maps (including z vs d, c, v, a, x, y vs i, s, w)
        ("ctrl giat", ("ctrl", "z")),
        ("ctrl det", ("ctrl", "z")),
        ("ctrl giet", ("ctrl", "z")),
        ("ctrl zet", ("ctrl", "z")),
        ("ctrl dep", ("ctrl", "z")),
        ("ctrl ret", ("ctrl", "z")),
        ("ctrl d", ("ctrl", "d")),
        ("ctrl de", ("ctrl", "d")),
        ("ctrl do", ("ctrl", "d")),
        ("ctrl đi", ("ctrl", "d")),
        ("ctrl di", ("ctrl", "j")),  # exact NFC keeps di -> j
        ("ctrl xi", ("ctrl", "c")),
        ("ctrl se", ("ctrl", "c")),
        ("ctrl xo", ("ctrl", "c")),
        ("ctrl xay", ("ctrl", "c")),
        ("ctrl xai", ("ctrl", "c")),
        ("ctrl vi", ("ctrl", "v")),
        ("ctrl vo", ("ctrl", "v")),
        ("ctrl vay", ("ctrl", "v")),
        ("ctrl ay", ("ctrl", "a")),
        ("ctrl ai", ("ctrl", "a")),
        ("ctrl ich", ("ctrl", "x")),
        ("ctrl it", ("ctrl", "x")),
        ("ctrl ech", ("ctrl", "x")),
        ("ctrl i", ("ctrl", "i")),
        ("ctrl i dai", ("ctrl", "y")),
        ("ctrl oai", ("ctrl", "y")),
        ("ctrl et", ("ctrl", "s")),
        ("ctrl es", ("ctrl", "s")),
        ("ctrl xet", ("ctrl", "s")),
        ("ctrl so", ("ctrl", "s")),
        ("ctrl dup", ("ctrl", "w")),
        ("ctrl ve kep", ("ctrl", "w")),
        ("ctrl ve dup", ("ctrl", "w")),
        ("ctrl dap liu", ("ctrl", "w")),
        ("ctrl dup bo liu", ("ctrl", "w")),
        ("ctrl to", ("ctrl", "t")),
        ("bam can cho dat", ("ctrl", "z")),
    ],
)
def test_natural_synonyms_and_toneless_hotkey_maps(
    utterance: str, expected_keys: tuple[str, ...]
) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(utterance)
    assert plan.is_executable, f"Failed for {utterance!r}: {plan}"
    assert plan.safety == AgentSafetyLevel.GREEN
    assert [step.keys for step in plan.steps] == [expected_keys]


# ---------------------------------------------------------------------------
# 5. Negative false-positive guards & Red/Yellow safety guards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utterance",
    [
        "tôi",
        "cơ",
        "hát",
        "chị",
        "cân tôi",
        "cân trên tôi",
        "tôi thích thì tôi nói sao chép còn tôi không thích thì tôi nói cân trên tôi",
        "an",
        "on",
        "con chó",
        "dắt",
        "đu",
        "ai",
        "xê",
        "về",
    ],
)
def test_negative_false_positive_guards(utterance: str) -> None:
    eng = AgentCommandEngine()
    plan = eng.plan(utterance)
    assert plan.tier == "unmatched", f"False positive for {utterance!r}: {plan}"
    assert not plan.is_executable
    assert plan.steps == ()


def test_red_and_yellow_safety_guards_preserved() -> None:
    eng = AgentCommandEngine()

    for red_cmd in (
        "tắt máy",
        "tat may",
        "shutdown",
        "khởi động lại",
        "khoi dong lai",
        "format ổ c",
        "mở powershell",
    ):
        plan = eng.plan(red_cmd)
        assert plan.safety == AgentSafetyLevel.RED, f"Expected RED for {red_cmd!r}: {plan}"
        assert plan.tier == "blocked"
        assert not plan.is_executable

    for yellow_cmd, expected in (
        ("đóng cửa sổ", ("alt", "f4")),
        ("dong cua so", ("alt", "f4")),
        ("xóa vĩnh viễn", ("shift", "delete")),
        ("xoa vinh vien", ("shift", "delete")),
        ("alt f4", ("alt", "f4")),
        ("on ep 4", ("alt", "f4")),
        ("win l", ("win", "l")),
        ("cua so l", ("win", "l")),
        ("win r", ("win", "r")),
        ("win x", ("win", "x")),
        ("shift delete", ("shift", "delete")),
        ("xip deo", ("shift", "delete")),
    ):
        plan = eng.plan(yellow_cmd)
        assert plan.safety == AgentSafetyLevel.YELLOW, f"Expected YELLOW for {yellow_cmd!r}: {plan}"
        assert [step.keys for step in plan.steps] == [expected]


def test_agent_initial_prompt_includes_v24_terms() -> None:
    for term in (
        "Ctrl+Z",
        "Ctrl+Y",
        "Ctrl+A",
        "Ctrl+C",
        "Ctrl+V",
        "thu hồi",
        "hoàn tác",
        "chọn hết",
        "sao chép",
        "dán",
    ):
        assert term in AGENT_INITIAL_PROMPT, f"Missing {term!r} in AGENT_INITIAL_PROMPT"
