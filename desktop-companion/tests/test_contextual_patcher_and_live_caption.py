"""Tests for real-time Live Caption streaming, domain glossary packs, and safe patch-only AI."""

from __future__ import annotations

import base64
import time
from typing import Any

from fastapi.testclient import TestClient
import numpy as np
import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.context_glossary import build_effective_glossary
from pockethid_desktop.contextual_patcher import (
    apply_safe_patches,
    parse_patch_response,
)
from pockethid_desktop.service_api import create_service_app
from pockethid_desktop.stt_engine import SttResult


class _StreamingFakeSTT(FakeSTTEngine):
    def __init__(self, reply: str) -> None:
        super().__init__(transcript=reply)
        self.reply = reply
        self.preview_calls = 0

    def transcribe_pcm_float32(
        self,
        samples: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str = "vi",
    ) -> SttResult:
        _ = (samples, sample_rate, language)
        self.preview_calls += 1
        return SttResult(text=self.reply, detected_language="vi", elapsed_ms=12.0)


def test_contextual_patcher_safety_guards() -> None:
    # Valid patch applies cleanly
    text = "Hôm nay tôi mở ét táp để kiểm tra lai cop sen."
    patches = parse_patch_response('[{"from": "ét táp", "to": "ETAP"}, {"from": "lai cop sen", "to": "Live Caption"}]')
    out, decisions = apply_safe_patches(text, patches)
    assert out == "Hôm nay tôi mở ETAP để kiểm tra Live Caption."
    assert all(d.applied for d in decisions)

    # Numbers / electrical units / codes are strictly protected
    elec = "Đường dây 110 kV tần số 50 Hz bảo vệ 87T theo IEC 60909."
    for bad in (
        [{"from": "110 kV", "to": "220 kV"}],
        [{"from": "50 Hz", "to": "60 Hz"}],
        [{"from": "87T", "to": "87B"}],
        [{"from": "IEC 60909", "to": "IEEE 1584"}],
    ):
        patched, decs = apply_safe_patches(elec, bad)
        assert patched == elec
        assert decs[0].applied is False
        assert decs[0].reason == "protected_number_or_unit"

    # Negations are strictly protected
    neg = "Tôi chưa cho phép phát hành phiên bản này."
    patched, decs = apply_safe_patches(neg, [{"from": "chưa cho phép", "to": "cho phép"}])
    assert patched == neg
    assert decs[0].applied is False
    assert decs[0].reason == "protected_negation"

    # Prompt leaks and malformed JSON fail closed
    assert parse_patch_response("not json at all") == []
    patched, decs = apply_safe_patches(
        "Tôi đang mở lai cop sen.",
        [{"from": "lai cop sen", "to": "Mạch câu trước: abc"}],
    )
    assert patched == "Tôi đang mở lai cop sen."
    assert decs[0].reason == "prompt_leak"

    # Rewriting most of the sentence is rejected
    short = "Tôi muốn thử nghiệm tính năng."
    patched, decs = apply_safe_patches(
        short,
        [{"from": "muốn thử nghiệm tính năng", "to": "đề nghị hủy bỏ"}],
    )
    assert patched == short
    assert decs[0].applied is False


def test_domain_glossary_packs_precedence_and_preservation() -> None:
    kws, aliases = build_effective_glossary(
        enabled_packs=["programming_ai"],
        custom_packs=[
            {
                "id": "design",
                "name": "UI Design",
                "enabled": True,
                "keywords": ["Figma"],
                "aliases": {"phích ma": "Figma", "lai cop sen": "Custom Caption"},
            }
        ],
        user_keywords=["PocketHID"],
        user_aliases={"lai cop sen": "Live Caption Pro"},
    )
    assert "Live Caption" in kws
    assert "Figma" in kws
    assert aliases["phích ma"] == "Figma"
    # Precedence: user_aliases > custom_packs > builtin_packs
    assert aliases["lai cop sen"] == "Live Caption Pro"
    # Ambiguous single word 'áp' must NOT be in default programming_ai pack
    assert "áp" not in aliases


def test_phone_lock_screen_and_pc_mic_emit_live_caption_before_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    cfg = DesktopConfig(
        lan_token="p" * 32,
        stt_backend="sherpa_zipformer",
        streaming_vad_enabled=True,
        streaming_preview_interval_ms=400,
        live_type_enabled=False,
        enabled_glossary_packs=["programming_ai"],
    )
    stt = _StreamingFakeSTT("Tôi đang kiểm tra lai cop sen")
    events: list[dict[str, Any]] = []
    ctrl = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=stt,
        injector=FakeTextInjector(),
    )
    ctrl.add_listener(
        lambda ev: events.append(
            {"state": ev.state.value, "live_caption": ev.live_caption, "message": ev.message}
        )
    )

    # 1) Lock-screen phone audio chunks emit live_caption BEFORE finish_phone_audio_stream()
    res = ctrl.begin_phone_audio_stream(sample_rate=16000, mode="dictation", session_id="s-lock")
    assert res["ok"] is True
    voiced_bytes = base64.b64encode(bytes([0x55] * 4000)).decode("ascii")  # ~8000 samples @ 16kHz
    assert ctrl.append_phone_audio_chunk(
        seq=0, data_b64=voiced_bytes, predictor=1000, step_index=20, samples=8000
    ) is True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not any(e["live_caption"] for e in events):
        time.sleep(0.02)
    captions = [e["live_caption"] for e in events if e["live_caption"]]
    assert captions, "Expected real-time live_caption before finish_phone_audio_stream()"
    assert captions[-1] == "Tôi đang kiểm tra Live Caption"
    assert "SttResult(" not in captions[-1]
    ctrl.finish_phone_audio_stream(commit=False, session_id="s-lock")

    # 2) PC Mic live chunks also emit live_caption during RECORDING
    events.clear()
    assert ctrl.start_recording() == "recording"
    chunk = np.full(8000, 0.08, dtype=np.float32)
    ctrl.handle_pc_audio_chunk(chunk, 16000)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not any(e["live_caption"] for e in events):
        time.sleep(0.02)
    pc_captions = [e["live_caption"] for e in events if e["live_caption"]]
    assert pc_captions, "Expected real-time live_caption for PC Mic during recording"
    assert pc_captions[-1] == "Tôi đang kiểm tra Live Caption"
    assert "SttResult(" not in pc_captions[-1]
    ctrl.stop_recording()


def test_glossary_packs_and_patch_mode_api(tmp_path) -> None:
    cfg = DesktopConfig(lan_token="p" * 32)
    ctrl = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=FakeTextInjector(),
        config_path=tmp_path / "desktop_config.json",
    )
    token = "t" * 32
    headers = {"X-PocketHID-Service-Token": token}
    client = TestClient(create_service_app(controller=ctrl, service_token=token))

    r_get = client.get("/api/glossary", headers=headers)
    assert r_get.status_code == 200
    data = r_get.json()
    assert data["enabled_glossary_packs"] == ["programming_ai"]
    assert any(p["id"] == "programming_ai" for p in data["builtin_glossary_packs"])

    r_save = client.post(
        "/api/glossary",
        headers=headers,
        json={
            "enabled_glossary_packs": ["programming_ai", "electrical_eng"],
            "custom_glossary_packs": [
                {
                    "id": "my-team",
                    "name": "My Team",
                    "enabled": True,
                    "keywords": ["PocketDesktop"],
                    "aliases": {"pô két đét tốp": "PocketDesktop"},
                }
            ],
        },
    )
    assert r_save.status_code == 200
    assert ctrl.glossary.apply("mở ét táp và pô két đét tốp") == "mở ETAP và PocketDesktop"

    r_set = client.post("/api/settings", headers=headers, json={"tiny_ai_mode": "patch"})
    assert r_set.status_code == 200
    assert ctrl.config.tiny_ai_mode == "patch"


def test_stream_preview_live_type_commit_does_not_duplicate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    editor_buf: list[str] = []

    from pockethid_desktop.live_typer import _tail_digest

    def _fake_tail_digest(_hwnd: int, _focus: int, sel: int, length: int) -> str:
        raw = "".join(editor_buf)
        start = max(0, sel - length)
        return _tail_digest(raw[start:sel])

    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 100)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: (100, 101, 101, 200))
    monkeypatch.setattr(
        "pockethid_desktop.app.get_foreground_region_token",
        lambda: (100, 101, 101, 200, 10 + len(editor_buf), 12, len(editor_buf), len(editor_buf)),
    )
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_edit_tail_digest", _fake_tail_digest)

    class _BufInjector(FakeTextInjector):
        def inject_text(self, text: str) -> None:
            super().inject_text(text)
            editor_buf.extend(list(text))

        def send_backspaces(self, count: int) -> None:
            for _ in range(max(0, count)):
                if editor_buf:
                    editor_buf.pop()

        def replace_live_text(self, backspaces: int, text: str) -> None:
            self.send_backspaces(backspaces)
            self.inject_text(text)

    cfg = DesktopConfig(
        lan_token="p" * 32,
        stt_backend="sherpa_zipformer",
        streaming_vad_enabled=True,
        streaming_preview_interval_ms=400,
        live_type_enabled=True,
        live_type_allow_unverified_apps=True,
        append_trailing_space=False,
        inline_voice_punctuation=False,
        enabled_glossary_packs=["programming_ai"],
    )
    stt = _StreamingFakeSTT("Tôi đang thử lai cop sen")
    inj = _BufInjector()
    ctrl = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=stt,
        injector=inj,
        config_path=tmp_path / "desktop_config.json",
    )

    res = ctrl.begin_phone_audio_stream(sample_rate=16000, mode="dictation", session_id="s-dedup")
    assert res["ok"] is True
    voiced_bytes = base64.b64encode(bytes([0x55] * 4000)).decode("ascii")
    assert ctrl.append_phone_audio_chunk(
        seq=0, data_b64=voiced_bytes, predictor=1000, step_index=20, samples=8000
    ) is True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not editor_buf:
        time.sleep(0.02)
    assert "".join(editor_buf) == "Tôi đang thử Live Caption"
    assert "SttResult(" not in "".join(editor_buf)

    # Final commit must replace cleanly with ZERO duplication!
    stt.transcript = "Tôi đang thử lai cop sen xong"
    ctrl.finish_phone_audio_stream(commit=True, session_id="s-dedup")
    assert ctrl.wait_until_idle(timeout=3.0)
    assert "".join(editor_buf) == "Tôi đang thử Live Caption xong"


def test_real_zipformer_engine_never_leaks_repr_or_all_caps() -> None:
    from pockethid_desktop.sherpa_stt_engine import (
        SherpaZipformerEngine,
        is_sherpa_model_ready,
        is_sherpa_package_installed,
    )

    if not (is_sherpa_package_installed() and is_sherpa_model_ready()):
        pytest.skip("Real sherpa-onnx Zipformer model not installed in this environment.")

    engine = SherpaZipformerEngine()
    silence = np.zeros(16000, dtype=np.float32)
    res = engine.transcribe_pcm_float32(silence, sample_rate=16000, language="vi")
    assert isinstance(res, SttResult)
    assert res.text == ""
    assert "SttResult(" not in res.text
    assert "<" not in res.text
    engine.unload()

