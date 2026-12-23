"""Tests for sherpa-onnx Zipformer engine, VAD segmenter, Local Agreement, ordered queue, and Pill detach mode."""

from __future__ import annotations

import io
from pathlib import Path
import threading
import time
import wave

from fastapi.testclient import TestClient
import numpy as np
import pytest

from conftest import FakeAudioRecorder, FakeSTTEngine, FakeTextInjector
from pockethid_desktop.app import DesktopCompanionController
from pockethid_desktop.config import DesktopConfig
from pockethid_desktop.live_typer import InPlaceLiveTyper
from pockethid_desktop.service_api import create_service_app
from pockethid_desktop.sherpa_stt_engine import (
    REQUIRED_MODEL_FILES,
    SherpaZipformerEngine,
    is_sherpa_model_ready,
)
from pockethid_desktop.streaming_pipeline import (
    EnergyVadSegmenter,
    LocalAgreementStabilizer,
    OrderedSegmentQueue,
    SegmentPayload,
)


def _make_wav(samples: np.ndarray, sr: int = 16000) -> bytes:
    pcm16 = np.clip(samples * 32767.0, -32768.0, 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def test_energy_vad_segmenter_splits_on_pause_and_emits_preview() -> None:
    sr = 16000
    previews: list[int] = []
    segments: list[SegmentPayload] = []
    seg = EnergyVadSegmenter(
        sample_rate=sr,
        pause_ms=800,
        preview_interval_ms=600,
        min_speech_ms=200,
        max_segment_s=10.0,
        energy_threshold=0.02,
        on_preview=lambda pcm: previews.append(int(pcm.size)),
        on_segment=segments.append,
    )

    silence = np.zeros(int(sr * 0.2), dtype=np.float32)
    voice = np.full(int(sr * 0.2), 0.1, dtype=np.float32)

    # Leading silence ignored
    assert seg.feed(silence) == []
    assert seg.feed(silence) == []
    # 0.8s voice triggers at least one preview
    for _ in range(4):
        seg.feed(voice)
    assert len(previews) >= 1
    # 0.8s silence finalizes segment 0
    for _ in range(4):
        seg.feed(silence)
    assert len(segments) == 1
    assert segments[0].seq == 0
    # Next utterance + flush produces segment 1
    seg.feed(voice)
    seg.feed(voice)
    flushed = seg.flush()
    assert flushed is not None
    assert flushed.seq == 1
    assert len(segments) == 2


def test_local_agreement_stabilizer_and_live_typer_prefix_lock() -> None:
    stab = LocalAgreementStabilizer()
    c1, f1 = stab.update("xin chào mọi người")
    assert c1 == ""
    assert f1 == "xin chào mọi người"

    c2, f2 = stab.update("xin chào mọi người hôm nay")
    assert c2 == "xin chào mọi"
    assert f2 == "xin chào mọi người hôm nay"

    # Once prefix is locked in LiveTyper, a noisy revision cannot backspace through it.
    tok = [100, 101, 101, 200]
    typer = InPlaceLiveTyper(get_focus_token=lambda: tuple(tok), max_backspaces=120)
    assert typer.plan_partial("xin chào mọi người") == (0, "xin chào mọi người")
    typer.lock_committed_prefix(c2)  # "xin chào mọi"
    bs, _ins = typer.plan_partial("một hai ba bốn")
    # Should never backspace past the locked prefix length ("xin chào mọi" = 12 chars)
    assert bs <= len("xin chào mọi người") - len(c2)

    assert stab.finalize("xin chào mọi người hôm nay.") == "xin chào mọi người hôm nay."
    assert stab.committed_text == ""


def test_ordered_segment_queue_delivers_strictly_in_sequence_order() -> None:
    gate = threading.Event()
    delivered: list[tuple[int, str]] = []

    def _decode(seg: SegmentPayload) -> str:
        if seg.seq == 0:
            gate.wait(timeout=2.0)  # Force seg 0 to finish AFTER seg 1
        return f"text-{seg.seq}"

    q = OrderedSegmentQueue(
        decode_fn=_decode,
        on_result=lambda seg, txt: delivered.append((seg.seq, txt)),
        max_workers=2,
    )
    q.submit(SegmentPayload(seq=0, pcm=np.zeros(10, dtype=np.float32), sample_rate=16000, duration_s=0.1))
    q.submit(SegmentPayload(seq=1, pcm=np.zeros(10, dtype=np.float32), sample_rate=16000, duration_s=0.1))
    time.sleep(0.05)
    assert delivered == []  # seg 1 finished, waiting for seg 0!
    gate.set()
    q.drain(timeout_s=3.0)
    q.close()
    assert delivered == [(0, "text-0"), (1, "text-1")]


def test_sherpa_zipformer_engine_mock_transcribe_and_unload(tmp_path: Path) -> None:
    model_dir = tmp_path / "zipformer"
    assert is_sherpa_model_ready(model_dir) is False
    model_dir.mkdir()
    for fname in REQUIRED_MODEL_FILES:
        (model_dir / fname).write_bytes(b"ok")
    assert is_sherpa_model_ready(model_dir) is True

    class _FakeStream:
        def __init__(self) -> None:
            self.samples = 0
            self.result = type("R", (), {"text": "Xin chào PocketHID"})()

        def accept_waveform(self, _sr: int, arr: np.ndarray) -> None:
            self.samples = int(arr.size)

    class _FakeRecognizer:
        def create_stream(self) -> _FakeStream:
            return _FakeStream()

        def decode_stream(self, _stream: _FakeStream) -> None:
            pass

    engine = SherpaZipformerEngine(
        model_dir=model_dir,
        recognizer_factory=lambda _d, _t: _FakeRecognizer(),
    )
    wav = _make_wav(np.full(1600, 0.1, dtype=np.float32), sr=16000)
    silent_wav = _make_wav(np.zeros(1600, dtype=np.float32), sr=16000)
    assert engine.is_loaded is False
    assert engine.transcribe(silent_wav, language="vi") == ""
    assert engine.transcribe(wav, language="vi") == "Xin chào PocketHID"
    assert engine.is_loaded is True
    engine.unload()
    assert engine.is_loaded is False

    # Stray '<' emitted on pure silence must be filtered to empty string.
    class _SilentStream:
        result = type("R", (), {"text": "<"})()

        def accept_waveform(self, _sr: int, _arr: np.ndarray) -> None:
            pass

    class _SilentRec:
        def create_stream(self) -> _SilentStream:
            return _SilentStream()

        def decode_stream(self, _s: _SilentStream) -> None:
            pass

    silent_engine = SherpaZipformerEngine(
        model_dir=model_dir,
        recognizer_factory=lambda _d, _t: _SilentRec(),
    )
    assert silent_engine.transcribe(wav, language="vi") == ""

    # ALL-CAPS vocabulary output is normalized to sentence case.
    class _CapsStream:
        result = type("R", (), {"text": "XIN CHÀO MỌI NGƯỜI"})()

        def accept_waveform(self, _sr: int, _arr: np.ndarray) -> None:
            pass

    class _CapsRec:
        def create_stream(self) -> _CapsStream:
            return _CapsStream()

        def decode_stream(self, _s: _CapsStream) -> None:
            pass

    caps_engine = SherpaZipformerEngine(
        model_dir=model_dir,
        recognizer_factory=lambda _d, _t: _CapsRec(),
    )
    assert caps_engine.transcribe(wav, language="vi") == "Xin chào mọi người"

    # Factory creates SherpaZipformerEngine cleanly from DesktopConfig.
    from pockethid_desktop.stt_engine import create_stt_engine

    built = create_stt_engine(DesktopConfig(stt_backend="sherpa_zipformer"))
    assert isinstance(built, SherpaZipformerEngine)


def test_pill_detach_mode_buffers_all_segments_without_typing_and_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pockethid_desktop.app.is_non_text_shell_window", lambda: False)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_window_hwnd", lambda: 100)
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_focus_token", lambda: (100, 101, 101, 200))
    monkeypatch.setattr("pockethid_desktop.app.get_foreground_region_token", lambda: (100, 101, 101, 200, 10, 12, 0, 0))

    cfg = DesktopConfig(
        lan_token="p" * 32,
        live_type_enabled=True,
        live_type_allow_unverified_apps=True,
        append_trailing_space=False,
    )
    inj = FakeTextInjector()
    ctrl = DesktopCompanionController(
        config=cfg,
        recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine(),
        injector=inj,
    )
    token = "t" * 32
    headers = {"X-PocketHID-Service-Token": token}
    app = create_service_app(controller=ctrl, service_token=token)
    client = TestClient(app)

    # User switches to Chuyển tab mode via API
    r_on = client.post("/api/action/detach-pill", headers=headers, json={"detached": True})
    assert r_on.status_code == 200
    assert r_on.json()["pill_detached"] is True

    # Incoming partials and finals MUST NOT touch the active window injector!
    ctrl.update_phone_status("listening", partial_text="đoạn một", session_id="d1")
    ctrl.inject_remote_text("Đoạn một hoàn chỉnh.", session_id="d1")
    ctrl.update_phone_status("listening", partial_text="đoạn hai", session_id="d2")
    ctrl.inject_remote_text("Đoạn hai hoàn chỉnh.", session_id="d2")
    assert inj.texts == []
    assert ctrl.get_detached_buffer_text() == "Đoạn một hoàn chỉnh. Đoạn hai hoàn chỉnh."
    assert ctrl.get_status()["detached_count"] == 2

    # Settings API accepts sherpa_zipformer & VAD parameters
    r_set = client.post(
        "/api/settings",
        headers=headers,
        json={
            "stt_backend": "sherpa_zipformer",
            "streaming_vad_enabled": True,
            "streaming_pause_ms": 800,
        },
    )
    assert r_set.status_code == 200
    assert ctrl.config.stt_backend == "sherpa_zipformer"
    assert ctrl.config.streaming_pause_ms == 800

    # Clear buffer works cleanly
    r_clr = client.post("/api/action/clear-detached-buffer", headers=headers)
    assert r_clr.status_code == 200
    assert ctrl.get_detached_buffer_text() == ""

    # Turn detach mode off -> resumes normal typing
    r_off = client.post("/api/action/detach-pill", headers=headers, json={"detached": False})
    assert r_off.status_code == 200
    assert r_off.json()["pill_detached"] is False
    ctrl.update_phone_status("listening", partial_text="", session_id="d3")
    ctrl.inject_remote_text("Bình thường", session_id="d3")
    assert inj.texts == ["Bình thường"]
