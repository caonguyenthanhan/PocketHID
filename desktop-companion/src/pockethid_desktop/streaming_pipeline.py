"""Streaming dictation primitives: VAD segmentation, Local Agreement, and ordered parallel queue.

Designed so recording NEVER blocks waiting for STT decoding:
- ``EnergyVadSegmenter`` splits continuous 16kHz mono float32 audio on short pauses
  (default ``0.95s``) and emits lightweight preview snapshots (~``1.5s``).
- ``LocalAgreementStabilizer`` (adapted from ``ufal/whisper_streaming``) locks any
  word prefix confirmed across two consecutive hypotheses so Live-Type edits only
  the unstable tail without flickering or backspacing settled text.
- ``OrderedSegmentQueue`` decodes finalized segments concurrently on a worker
  executor while delivering results strictly in speaking order (``seq 0, 1, 2...``).
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
import threading
from typing import Callable, TypeVar
import unicodedata

import numpy as np

T = TypeVar("T")


@dataclass(frozen=True)
class SegmentPayload:
    """One finalized speech segment ready for asynchronous decoding."""

    seq: int
    pcm: np.ndarray
    sample_rate: int
    duration_s: float


class EnergyVadSegmenter:
    """Low-overhead RMS energy VAD segmenter with preview window callbacks.

    Splits audio when trailing silence exceeds ``pause_ms`` (clamped to
    ``300–2500ms``) or when accumulated speech reaches ``max_segment_s``.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        pause_ms: int = 950,
        preview_interval_ms: int = 1500,
        min_speech_ms: int = 350,
        max_segment_s: float = 15.0,
        energy_threshold: float = 0.012,
        on_preview: Callable[[np.ndarray], None] | None = None,
        on_segment: Callable[[SegmentPayload], None] | None = None,
    ) -> None:
        self._sr = max(8000, int(sample_rate))
        self._pause_samples = int(self._sr * (max(300, min(2500, int(pause_ms))) / 1000.0))
        self._preview_samples = int(
            self._sr * (max(400, min(5000, int(preview_interval_ms))) / 1000.0)
        )
        self._min_speech_samples = int(self._sr * (max(100, int(min_speech_ms)) / 1000.0))
        self._max_segment_samples = int(self._sr * max(2.0, float(max_segment_s)))
        self._threshold = max(0.001, float(energy_threshold))
        self._on_preview = on_preview
        self._on_segment = on_segment

        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._total_samples = 0
        self._speech_samples = 0
        self._silence_samples = 0
        self._samples_since_preview = 0
        self._seq = 0

    def reset(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._total_samples = 0
            self._speech_samples = 0
            self._silence_samples = 0
            self._samples_since_preview = 0
            self._seq = 0

    def feed(self, samples: np.ndarray) -> list[SegmentPayload]:
        """Feed a chunk of mono float32 samples; returns any segments finalized now."""
        if samples is None or samples.size == 0:
            return []
        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)

        rms = float(np.sqrt(np.mean(np.square(arr)))) if arr.size else 0.0
        is_voiced = rms >= self._threshold

        finalized: list[SegmentPayload] = []
        preview_audio: np.ndarray | None = None

        with self._lock:
            if not is_voiced and self._speech_samples == 0:
                # Ignore leading silence before speech starts (keep a tiny tail for attack).
                tail = arr[-min(arr.size, self._sr // 5) :]
                self._chunks = [tail]
                self._total_samples = int(tail.size)
                return []

            self._chunks.append(arr)
            self._total_samples += int(arr.size)
            self._samples_since_preview += int(arr.size)

            if is_voiced:
                self._speech_samples += int(arr.size)
                self._silence_samples = 0
            else:
                self._silence_samples += int(arr.size)

            hit_pause = (
                self._speech_samples >= self._min_speech_samples
                and self._silence_samples >= self._pause_samples
            )
            hit_max = self._total_samples >= self._max_segment_samples

            if hit_pause or hit_max:
                seg = self._pop_segment_locked()
                if seg is not None:
                    finalized.append(seg)
            elif (
                self._speech_samples >= self._min_speech_samples
                and self._samples_since_preview >= self._preview_samples
                and self._on_preview is not None
            ):
                self._samples_since_preview = 0
                preview_audio = np.concatenate(self._chunks)

        if preview_audio is not None and self._on_preview is not None:
            self._on_preview(preview_audio)
        for seg in finalized:
            if self._on_segment is not None:
                self._on_segment(seg)
        return finalized

    def flush(self) -> SegmentPayload | None:
        """Finalize any remaining spoken audio at the end of a recording session."""
        with self._lock:
            if self._speech_samples < max(1, self._min_speech_samples // 2):
                self._chunks.clear()
                self._total_samples = 0
                self._speech_samples = 0
                self._silence_samples = 0
                self._samples_since_preview = 0
                return None
            seg = self._pop_segment_locked()
        if seg is not None and self._on_segment is not None:
            self._on_segment(seg)
        return seg

    def _pop_segment_locked(self) -> SegmentPayload | None:
        if not self._chunks:
            return None
        pcm = np.concatenate(self._chunks)
        seq = self._seq
        self._seq += 1
        self._chunks.clear()
        self._total_samples = 0
        self._speech_samples = 0
        self._silence_samples = 0
        self._samples_since_preview = 0
        return SegmentPayload(
            seq=seq,
            pcm=pcm,
            sample_rate=self._sr,
            duration_s=pcm.size / max(1, self._sr),
        )


class LocalAgreementStabilizer:
    """Two-hypothesis Local Agreement stabilizer for jitter-free Live-Type.

    Any word prefix matching across two consecutive partial hypotheses becomes
    *committed* and will never be rewritten/backspaced by later partial revisions.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._committed_words: list[str] = []
        self._prev_tail_words: list[str] = []

    @property
    def committed_text(self) -> str:
        with self._lock:
            return " ".join(self._committed_words)

    def reset(self) -> None:
        with self._lock:
            self._committed_words.clear()
            self._prev_tail_words.clear()

    def update(self, hypothesis: str) -> tuple[str, str]:
        """Update with a new partial hypothesis; returns ``(committed, full_stabilized)``."""
        clean = " ".join(unicodedata.normalize("NFC", hypothesis or "").split())
        words = clean.split(" ") if clean else []

        with self._lock:
            if not words:
                return " ".join(self._committed_words), " ".join(self._committed_words)

            # Compare only the part after already-committed words so committed text never drifts.
            if len(words) >= len(self._committed_words):
                tail = words[len(self._committed_words) :]
            else:
                tail = words

            if self._prev_tail_words:
                lcp = 0
                limit = min(len(self._prev_tail_words), len(tail))
                while lcp < limit and self._prev_tail_words[lcp] == tail[lcp]:
                    lcp += 1
                # Confirm all agreeing words except the very last word (often mid-utterance).
                confirm_count = lcp - 1 if lcp > 1 else (lcp if len(tail) == lcp and lcp >= 2 else 0)
                if confirm_count > 0:
                    self._committed_words.extend(tail[:confirm_count])
                    tail = tail[confirm_count:]

            self._prev_tail_words = list(tail)
            committed = " ".join(self._committed_words)
            full_words = self._committed_words + tail
            return committed, " ".join(full_words)

    def finalize(self, final_text: str) -> str:
        """Reset state and return normalized final text."""
        clean = " ".join(unicodedata.normalize("NFC", final_text or "").split())
        self.reset()
        return clean


class OrderedSegmentQueue:
    """Runs segment decoders concurrently while delivering outputs strictly in ``seq`` order."""

    def __init__(
        self,
        *,
        decode_fn: Callable[[SegmentPayload], T],
        on_result: Callable[[SegmentPayload, T], None],
        on_error: Callable[[SegmentPayload, Exception], None] | None = None,
        max_workers: int = 2,
    ) -> None:
        self._decode_fn = decode_fn
        self._on_result = on_result
        self._on_error = on_error
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, int(max_workers)),
            thread_name_prefix="pockethid-seg",
        )
        self._lock = threading.Lock()
        self._next_seq = 0
        self._ready: dict[int, tuple[SegmentPayload, T | None, Exception | None]] = {}
        self._futures: list[Future[None]] = []
        self._closed = False

    def submit(self, segment: SegmentPayload) -> None:
        """Enqueue a segment for parallel decoding without blocking the caller."""
        with self._lock:
            if self._closed:
                return
        fut = self._executor.submit(self._run_one, segment)
        with self._lock:
            self._futures.append(fut)

    def _run_one(self, segment: SegmentPayload) -> None:
        value: T | None = None
        err: Exception | None = None
        try:
            value = self._decode_fn(segment)
        except Exception as exc:
            err = exc

        to_emit: list[tuple[SegmentPayload, T | None, Exception | None]] = []
        with self._lock:
            self._ready[segment.seq] = (segment, value, err)
            while self._next_seq in self._ready:
                to_emit.append(self._ready.pop(self._next_seq))
                self._next_seq += 1

        for seg, val, exc in to_emit:
            if exc is not None:
                if self._on_error is not None:
                    self._on_error(seg, exc)
            else:
                self._on_result(seg, val)  # type: ignore[arg-type]

    def drain(self, timeout_s: float = 30.0) -> None:
        """Wait for all submitted segments to finish and emit in order."""
        with self._lock:
            futs = list(self._futures)
        for fut in futs:
            fut.result(timeout=timeout_s)
        with self._lock:
            self._futures.clear()

    def close(self, *, wait: bool = True) -> None:
        with self._lock:
            self._closed = True
        self._executor.shutdown(wait=wait)
