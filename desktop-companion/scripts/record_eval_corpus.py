"""Low-friction interactive WAV recorder for PocketHID STT evaluation corpus.

Minimizes Owner clicks:
- Default ``--auto-silence`` mode: press Enter ONCE to begin the whole session;
  each prompt starts automatically, stops after ``--silence-seconds`` of
  quiet following speech, saves 16 kHz mono PCM16 .wav STRICTLY OUTSIDE the
  git repo (~/.pockethid/eval_audio/), and advances to the next sentence.
- Manual mode (``--manual``): press Enter to start and stop each prompt.
- Supports ``--resume`` (default skip already-recorded WAVs) and ``--redo <id>``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import wave

SAMPLE_RATE = 16000


def _write_wav(path: Path, pcm_int16_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_int16_bytes)


def should_stop_on_silence(
    rms_int16: float,
    state: dict[str, float | bool],
    *,
    speech_threshold: float,
    silence_seconds: float,
    chunk_seconds: float,
    max_seconds: float,
    wait_speech_timeout_s: float,
) -> bool:
    """Pure state-machine deciding when auto-silence recording finishes."""
    elapsed = float(state.get("elapsed_s", 0.0)) + chunk_seconds
    state["elapsed_s"] = elapsed
    has_speech = bool(state.get("has_speech", False))
    silence_s = float(state.get("silence_s", 0.0))

    if rms_int16 >= speech_threshold:
        state["has_speech"] = True
        state["silence_s"] = 0.0
    elif has_speech:
        silence_s += chunk_seconds
        state["silence_s"] = silence_s
        if silence_s >= silence_seconds:
            return True
    elif elapsed >= wait_speech_timeout_s:
        return True

    return elapsed >= max_seconds


def _record_auto_silence(
    sample_rate: int = SAMPLE_RATE,
    *,
    device: str | int | None = None,
    speech_threshold: float = 350.0,
    silence_seconds: float = 1.6,
    max_seconds: float = 20.0,
    wait_speech_timeout_s: float = 8.0,
) -> tuple[bytes, bool]:
    """Record until speech finishes with ``silence_seconds`` of quiet."""
    import numpy as np
    import sounddevice as sd

    chunk_frames = sample_rate // 10  # 100 ms
    chunk_seconds = chunk_frames / float(sample_rate)
    state: dict[str, float | bool] = {"elapsed_s": 0.0, "silence_s": 0.0, "has_speech": False}
    chunks: list[np.ndarray] = []

    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        blocksize=chunk_frames,
        device=device,
    ) as stream:
        while True:
            data, _overflowed = stream.read(chunk_frames)
            frame = data.copy()
            chunks.append(frame)
            rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            if should_stop_on_silence(
                rms,
                state,
                speech_threshold=speech_threshold,
                silence_seconds=silence_seconds,
                chunk_seconds=chunk_seconds,
                max_seconds=max_seconds,
                wait_speech_timeout_s=wait_speech_timeout_s,
            ):
                break

    if not chunks or not bool(state.get("has_speech", False)):
        return b"", False
    return np.concatenate(chunks, axis=0).tobytes(), True


def _record_until_enter(sample_rate: int = SAMPLE_RATE, device: str | int | None = None) -> bytes:
    import numpy as np
    import sounddevice as sd

    chunks: list[np.ndarray] = []

    def _cb(indata, _frames, _time_info, _status) -> None:
        chunks.append(indata.copy())

    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        device=device,
        callback=_cb,
    ):
        input("   🔴 Đang thu... bấm Enter để dừng: ")
    if not chunks:
        return b""
    return np.concatenate(chunks, axis=0).tobytes()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--seed",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "docs" / "eval_seed_context.json",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path.home() / ".pockethid" / "eval_audio",
    )
    ap.add_argument("--resume", action="store_true", help="Skip cases whose WAV already exists")
    ap.add_argument("--redo", type=str, default="", help="Re-record a single case ID")
    ap.add_argument("--manual", action="store_true", help="Press Enter to start and stop each prompt")
    ap.add_argument("--silence-seconds", type=float, default=1.6)
    ap.add_argument("--speech-threshold", type=float, default=350.0)
    ap.add_argument("--device", type=str, default="", help="Optional sounddevice input name/index")
    args = ap.parse_args()

    seed = json.loads(args.seed.read_text(encoding="utf-8"))
    cases = list(seed.get("cases", []))
    if args.redo:
        cases = [c for c in cases if c["id"] == args.redo]
        if not cases:
            sys.exit(f"Case ID not found: {args.redo}")

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.jsonl"

    existing: dict[str, dict] = {}
    if manifest_path.exists():
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                obj = json.loads(line)
                existing[obj["id"]] = obj

    device: str | int | None = None
    if args.device.strip():
        device = int(args.device) if args.device.strip().isdigit() else args.device.strip()

    pending = [
        c
        for c in cases
        if args.redo
        or not (args.resume and (out_dir / f"{c['id']}.wav").exists() and c["id"] in existing)
    ]
    print(f"Thu âm corpus ({len(pending)}/{len(cases)} câu cần thu) -> {out_dir}")
    if not pending:
        print("Tất cả câu đã thu xong!")
        return

    if not args.manual:
        print("Chế độ AUTO-SILENCE: chỉ bấm Enter 1 lần để bắt đầu, sau đó đọc tự nhiên từng câu.")
        print(f"Tự dừng sau {args.silence_seconds}s im lặng. Bấm Ctrl+C để tạm dừng (chạy lại với --resume).\n")
        input("Bấm Enter để bắt đầu phiên thu âm: ")

    try:
        for idx, c in enumerate(pending, 1):
            wav_path = out_dir / f"{c['id']}.wav"
            prompt = c.get("spoken_prompt") or c.get("expected") or c.get("stt_text", "")
            print(f"\n[{idx}/{len(pending)}] {c['id']} ({c.get('category', '')} | {c.get('domain', 'general')} | {c['mode']})")
            print(f"   Đọc: \"{prompt}\"")
            if args.manual:
                cmd = input("   Enter để thu (s=skip, q=quit): ").strip().lower()
                if cmd == "q":
                    break
                if cmd == "s":
                    continue
                pcm_bytes = _record_until_enter(SAMPLE_RATE, device=device)
                has_speech = len(pcm_bytes) >= SAMPLE_RATE // 2
            else:
                print("   🔴 Đang nghe...")
                pcm_bytes, has_speech = _record_auto_silence(
                    SAMPLE_RATE,
                    device=device,
                    speech_threshold=args.speech_threshold,
                    silence_seconds=args.silence_seconds,
                )

            if not has_speech or len(pcm_bytes) < SAMPLE_RATE // 2:
                print("   ⚠️ Chưa phát hiện giọng nói (bỏ qua; chạy lại --resume hoặc --redo để thu).")
                continue
            _write_wav(wav_path, pcm_bytes, SAMPLE_RATE)
            dur_s = round(len(pcm_bytes) / float(SAMPLE_RATE * 2), 2)
            print(f"   ✅ Đã lưu {wav_path.name} ({dur_s}s)")
            existing[c["id"]] = {
                "id": c["id"],
                "audio_path": str(wav_path),
                "reference": c.get("expected", prompt) if c["mode"] == "dictation" else prompt,
                "category": c.get("category", "general"),
                "domain": c.get("domain", "general"),
                "mode": c["mode"],
                "language": "vi",
                "duration_s": dur_s,
            }
            if not args.manual:
                time.sleep(0.35)
    except KeyboardInterrupt:
        print("\nĐã tạm dừng thu âm (chạy lại với --resume để thu tiếp).")
    finally:
        ordered_ids = [c["id"] for c in seed.get("cases", [])]
        lines = [
            json.dumps(existing[cid], ensure_ascii=False)
            for cid in ordered_ids
            if cid in existing
        ]
        manifest_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        print(f"\nManifest: {manifest_path} ({len(lines)} câu đã lưu)")


if __name__ == "__main__":
    main()
