"""AI-ARCH-02 unit tests: feedback loop, semantic guards, non-cascading glossary,
mid-chain negation, and FasterWhisperEngine metadata/thresholds.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from pockethid_desktop.agent_engine import AgentCommandEngine, AgentSafetyLevel
from pockethid_desktop.audio_recorder import encode_pcm16_wav
from pockethid_desktop.context_glossary import PersonalGlossary
from pockethid_desktop.eval_log import EvalTraceLogger
from pockethid_desktop.stt_engine import (
    DEFAULT_COMPRESSION_RATIO_THRESHOLD,
    DEFAULT_LOG_PROB_THRESHOLD,
    DEFAULT_NO_SPEECH_THRESHOLD,
    FasterWhisperEngine,
)
from pockethid_desktop.shadow_eval import (
    OUTCOME_FALSE_CORRECTION,
    OUTCOME_INSUFFICIENT_EVIDENCE,
    OUTCOME_MISMATCH_OR_PARTIAL,
    OUTCOME_MISSED_FIX,
    OUTCOME_SAFE_ABSTENTION,
    OUTCOME_TRUE_FIX,
    classify_shadow_outcome,
    summarize_shadow_traces,
)
from pockethid_desktop.tiny_ai_editor import check_ai_edit_reason
from pockethid_desktop.voice_commands import (
    CommandAction,
    DictationText,
    VoiceCommand,
    VoiceCommandParser,
    apply_inline_punctuation,
)


def test_eval_log_distinguishes_ai_output_from_user_feedback_and_shadow(
    tmp_path: Path,
) -> None:
    path = tmp_path / "eval.jsonl"
    logger = EvalTraceLogger(log_path=path, enabled=True)
    t0 = int(time.time())
    entry = logger.record(
        source="phone",
        capture_mode="dictation",
        window_title="Jira - QA Testing",
        decision="text",
        raw_text="tạo chắc list",
        after_glossary="tạo chắc list",
        final_text="tạo chắc list",
        stt_model="mad1999/pho-whisper-small-ct2",
        stt_elapsed_ms=2500.0,
        stt_avg_logprob=-0.31,
        stt_hypotheses=["tạo chắc list", "tạo checklist"],
        shadow_proposal={"candidate": "tạo checklist", "confidence": 0.88, "reason": "qa_domain"},
        total_ms=2510.0,
        timestamp=t0,
        trace_id="abc123",
    )
    assert entry is not None and entry.user_status == "pending"

    updated = logger.record_feedback(
        "abc123",
        user_status="edited",
        user_edited="tạo checklist",
        feedback_ts=t0 + 4,
    )
    assert updated is True
    rows = logger.list_entries(now_ts=t0 + 4)
    assert len(rows) == 1
    assert rows[0]["final_text"] == "tạo chắc list"
    assert rows[0]["user_status"] == "edited"
    assert rows[0]["user_edited"] == "tạo checklist"
    assert rows[0]["shadow_proposal"]["candidate"] == "tạo checklist"
    assert rows[0]["stt_hypotheses"] == ["tạo chắc list", "tạo checklist"]
    assert rows[0]["ttcr_ms"] == pytest.approx(6510.0)


def test_tiny_ai_blocks_vi_word_number_unit_and_acronym_changes() -> None:
    # Exact reproduction of Qwen2.5-0.5B bug ("năm giờ" -> "1 giờ")
    assert check_ai_edit_reason(
        "Chiều nay tôi gửi báo cáo cho sếp trước năm giờ.",
        "Chiều nay tôi gửi báo cáo cho sếp trước 1 giờ.",
    ) == (None, "number_changed")
    # Equivalent numeric rewrite ("năm giờ" -> "5 giờ") is preserved
    assert check_ai_edit_reason(
        "Chiều nay gửi báo cáo trước năm giờ.",
        "Chiều nay gửi báo cáo trước 5 giờ.",
    ) == ("Chiều nay gửi báo cáo trước 5 giờ.", "")
    # Unit change
    assert check_ai_edit_reason(
        "Thanh cái 220kV mất áp.",
        "Thanh cái 220MW mất áp.",
    ) == (None, "number_changed")
    # Acronym / entity drop
    assert check_ai_edit_reason(
        "Kiểm tra ngắn mạch trong PSCAD ngay.",
        "Kiểm tra ngắn mạch trong phần mềm ngay.",
    ) == (None, "entity_changed")
    # Tech fix from lowercase phonetic phrase is still allowed
    assert check_ai_edit_reason(
        "Dùng tini ai để kiểm tra câu này.",
        "Dùng Tiny AI để kiểm tra câu này.",
    ) == ("Dùng Tiny AI để kiểm tra câu này.", "")


def test_personal_glossary_single_pass_does_not_cascade_replacements() -> None:
    g = PersonalGlossary(
        aliases={"alpha": "beta", "beta": "gamma"},
        include_defaults=False,
        enabled=True,
    )
    assert g.apply("alpha và beta") == "beta và gamma"


def test_agent_rejects_mid_chain_negation_and_ambiguous_single_words() -> None:
    engine = AgentCommandEngine(ai_fallback_enabled=False)
    for phrase in (
        "chọn tất cả rồi đừng xóa",
        "sao chép rồi không dán",
        "sếp",
        "áp",
        "clip",
        "game",
    ):
        plan = engine.plan(phrase)
        assert plan.steps == ()
        assert plan.safety == AgentSafetyLevel.GREEN
        assert plan.tier == "unmatched"


def test_faster_whisper_transcribe_with_meta_and_thresholds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class _FakeModel:
        def transcribe(self, _buf: object, **kwargs: object):
            captured.update(kwargs)
            segs = [
                SimpleNamespace(
                    text="Xin chào", avg_logprob=-0.2, no_speech_prob=0.05, compression_ratio=1.1
                ),
                SimpleNamespace(
                    text="PocketHID", avg_logprob=-0.4, no_speech_prob=0.1, compression_ratio=1.2
                ),
            ]
            return segs, SimpleNamespace(language="vi")

    engine = FasterWhisperEngine(model_size="Systran/faster-whisper-small", device="cpu")
    monkeypatch.setattr(engine, "_get_model", lambda: _FakeModel())
    wav = encode_pcm16_wav([0.0, 0.2, -0.2, 0.1], sample_rate=16000)

    meta = engine.transcribe_with_meta(wav, language="vi")
    assert meta.text == "Xin chào PocketHID"
    assert meta.detected_language == "vi"
    assert meta.avg_logprob == pytest.approx(-0.3)
    assert meta.no_speech_prob == pytest.approx(0.1)
    assert meta.compression_ratio == pytest.approx(1.2)
    assert captured["no_speech_threshold"] == DEFAULT_NO_SPEECH_THRESHOLD
    assert captured["log_prob_threshold"] == DEFAULT_LOG_PROB_THRESHOLD
    assert captured["compression_ratio_threshold"] == DEFAULT_COMPRESSION_RATIO_THRESHOLD


def test_vi_04_xuong_hang_removed_inline_but_kept_standalone_and_agent() -> None:
    prose = "hôm nay kho cần xuống hàng ở cửa số ba trước năm giờ chiều"
    assert apply_inline_punctuation(prose) == prose

    parser = VoiceCommandParser(enable_commands=True, enable_inline_punctuation=True)
    # Inline "xuống dòng" still works
    res_inline = parser.parse("xin chào xuống dòng tạm biệt")
    assert isinstance(res_inline, DictationText)
    assert res_inline.text == "xin chào\nTạm biệt"

    # Standalone command "xuống hàng" still triggers ENTER
    res_cmd = parser.parse("xuống hàng")
    assert isinstance(res_cmd, CommandAction)
    assert res_cmd.command == VoiceCommand.ENTER

    # Agent standalone "xuống hàng" still maps to Enter
    plan = AgentCommandEngine(ai_fallback_enabled=False).plan("xuống hàng")
    assert [s.keys for s in plan.steps] == [("enter",)]


def test_shadow_eval_separates_mismatch_insufficient_and_ttcr_kinds() -> None:
    traces = [
        # True fix: AI suggested checklist, user edited to checklist
        {
            "final_text": "tạo chắc list",
            "user_status": "edited",
            "user_edited": "tạo checklist",
            "user_feedback_ts": 105,
            "ttcr_ms": 5000.0,
            "shadow_proposal": {"candidate": "tạo checklist", "would_abstain": False, "latency_ms": 2.0},
        },
        # False correction: AI suggested ghim, user accepted game unchanged
        {
            "final_text": "chơi game",
            "user_status": "accepted",
            "user_feedback_ts": 102,
            "ttcr_ms": 2000.0,
            "shadow_proposal": {"candidate": "chơi ghim", "would_abstain": False, "latency_ms": 3.0},
        },
        # Mismatch/partial: NOT lumped into false_correction!
        {
            "final_text": "cái áp mới",
            "user_status": "edited",
            "user_edited": "cái ứng dụng mới",
            "user_feedback_ts": 106,
            "ttcr_ms": 6000.0,
            "shadow_proposal": {"candidate": "cái app mới", "would_abstain": False, "latency_ms": 1.5},
        },
        # Safe abstention
        {
            "final_text": "cắt clip video",
            "user_status": "accepted",
            "user_feedback_ts": 101,
            "ttcr_ms": 1000.0,
            "shadow_proposal": {"candidate": "", "would_abstain": True, "latency_ms": 1.0},
        },
        # Missed fix
        {
            "final_text": "chạy ét táp",
            "user_status": "edited",
            "user_edited": "chạy ETAP",
            "user_feedback_ts": 108,
            "ttcr_ms": 8000.0,
            "shadow_proposal": {"candidate": "", "would_abstain": True, "latency_ms": 1.2},
        },
        # Insufficient evidence: pending & rejected_undo without target text
        {
            "final_text": "câu chưa duyệt",
            "user_status": "pending",
            "shadow_proposal": {"candidate": "câu khác", "would_abstain": False, "latency_ms": 1.1},
        },
        {
            "final_text": "câu undo",
            "user_status": "rejected_undo",
            "shadow_proposal": {"candidate": "câu sửa", "would_abstain": False, "latency_ms": 1.0},
        },
    ]

    assert [classify_shadow_outcome(t) for t in traces] == [
        OUTCOME_TRUE_FIX,
        OUTCOME_FALSE_CORRECTION,
        OUTCOME_MISMATCH_OR_PARTIAL,
        OUTCOME_SAFE_ABSTENTION,
        OUTCOME_MISSED_FIX,
        OUTCOME_INSUFFICIENT_EVIDENCE,
        OUTCOME_INSUFFICIENT_EVIDENCE,
    ]
    summary = summarize_shadow_traces(traces, estimated_ttcr_s=4.2)
    assert summary["evaluable_traces"] == 5
    assert summary["insufficient_evidence"] == 2
    assert summary["counts"][OUTCOME_FALSE_CORRECTION] == 1
    assert summary["counts"][OUTCOME_MISMATCH_OR_PARTIAL] == 1
    assert summary["ttcr_measured_samples"] == 5
    assert summary["ttcr_measured_ms_median"] == pytest.approx(5000.0)
    assert summary["ttcr_estimated_s"] == pytest.approx(4.2)


def test_auto_silence_recorder_state_machine() -> None:
    import importlib.util

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "record_eval_corpus.py"
    spec = importlib.util.spec_from_file_location("record_eval_corpus", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    st: dict[str, float | bool] = {"elapsed_s": 0.0, "silence_s": 0.0, "has_speech": False}
    # Quiet before speech does not stop early
    for _ in range(5):
        assert mod.should_stop_on_silence(
            100.0, st, speech_threshold=350.0, silence_seconds=0.3, chunk_seconds=0.1,
            max_seconds=10.0, wait_speech_timeout_s=5.0,
        ) is False
    # Speech detected
    assert mod.should_stop_on_silence(
        900.0, st, speech_threshold=350.0, silence_seconds=0.3, chunk_seconds=0.1,
        max_seconds=10.0, wait_speech_timeout_s=5.0,
    ) is False
    # 0.3s trailing silence stops automatically
    assert mod.should_stop_on_silence(
        50.0, st, speech_threshold=350.0, silence_seconds=0.3, chunk_seconds=0.1,
        max_seconds=10.0, wait_speech_timeout_s=5.0,
    ) is False
    assert mod.should_stop_on_silence(
        50.0, st, speech_threshold=350.0, silence_seconds=0.3, chunk_seconds=0.1,
        max_seconds=10.0, wait_speech_timeout_s=5.0,
    ) is False
    assert mod.should_stop_on_silence(
        50.0, st, speech_threshold=350.0, silence_seconds=0.3, chunk_seconds=0.1,
        max_seconds=10.0, wait_speech_timeout_s=5.0,
    ) is True

