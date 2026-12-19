"""Standard Intel/DVI IMA-ADPCM 4-bit audio codec for Bluetooth voice streaming.

Implements the exact bit-level wire contract shared with PocketHID Android so
16 kHz mono 16-bit PCM voice audio compresses 4:1 (~64 kbps / 8 KB/s) for
reliable real-time streaming over Bluetooth RFCOMM even when the phone screen
is locked.

Block wire format:
- First PCM sample is carried uncompressed in the block header as signed int16
  ``predictor`` with initial ``step_index`` in ``0..88``.
- Remaining ``samples - 1`` 4-bit ADPCM nibbles are packed 2 per byte,
  **low nibble first, high nibble second**:
  ``byte = (n0 & 0x0F) | ((n1 & 0x0F) << 4)``.
"""

from __future__ import annotations

from typing import Any, NamedTuple, Sequence

import numpy as np

INDEX_TABLE: tuple[int, ...] = (
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8,
)

STEP_TABLE: tuple[int, ...] = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)


class ImaAdpcmBlock(NamedTuple):
    """Encoded Intel/DVI IMA-ADPCM audio block."""

    data: bytes
    predictor: int
    step_index: int
    samples: int


def _clamp_int16(value: int) -> int:
    if value > 32767:
        return 32767
    if value < -32768:
        return -32768
    return value


def _clamp_step_index(index: int) -> int:
    if index < 0:
        return 0
    if index > 88:
        return 88
    return index


def encode_ima_adpcm_block(
    pcm16_samples: Sequence[int] | Any,
    *,
    initial_step_index: int = 0,
) -> ImaAdpcmBlock:
    """Encode a mono 16-bit PCM sample block into Intel/DVI IMA-ADPCM 4-bit bytes.

    Args:
        pcm16_samples: Signed 16-bit integer samples (sequence or numpy array).
            Float arrays in ``[-1.0, 1.0]`` are NOT implicitly scaled; pass int16
            samples in ``[-32768, 32767]``.
        initial_step_index: Initial IMA step table index (clamped to ``0..88``).

    Returns:
        ``ImaAdpcmBlock(data, predictor, step_index, samples)`` where ``data``
        packs ``samples - 1`` nibbles (low nibble first, high nibble second).
    """
    if hasattr(pcm16_samples, "tolist"):
        raw_list = [int(v) for v in np.asarray(pcm16_samples).reshape(-1).tolist()]
    else:
        raw_list = [int(v) for v in pcm16_samples]

    num_samples = len(raw_list)
    start_index = _clamp_step_index(int(initial_step_index))
    if num_samples == 0:
        return ImaAdpcmBlock(
            data=b"",
            predictor=0,
            step_index=start_index,
            samples=0,
        )

    predictor = _clamp_int16(raw_list[0])
    init_predictor = predictor
    index = start_index

    if num_samples == 1:
        return ImaAdpcmBlock(
            data=b"",
            predictor=init_predictor,
            step_index=start_index,
            samples=1,
        )

    out = bytearray((num_samples - 1 + 1) // 2)
    out_pos = 0
    low_nibble = True
    current_byte = 0

    for sample in raw_list[1:]:
        target = _clamp_int16(sample)
        step = STEP_TABLE[index]
        diff = target - predictor

        nibble = 0
        if diff < 0:
            nibble = 8
            diff = -diff

        vpdiff = step >> 3
        if diff >= step:
            nibble |= 4
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            nibble |= 2
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            nibble |= 1
            vpdiff += step

        if nibble & 8:
            predictor -= vpdiff
        else:
            predictor += vpdiff
        predictor = _clamp_int16(predictor)

        index = _clamp_step_index(index + INDEX_TABLE[nibble])

        if low_nibble:
            current_byte = nibble & 0x0F
            low_nibble = False
        else:
            out[out_pos] = current_byte | ((nibble & 0x0F) << 4)
            out_pos += 1
            low_nibble = True

    if not low_nibble:
        out[out_pos] = current_byte

    return ImaAdpcmBlock(
        data=bytes(out),
        predictor=init_predictor,
        step_index=start_index,
        samples=num_samples,
    )


def decode_ima_adpcm_block(
    data: bytes | bytearray,
    predictor: int,
    step_index: int,
    num_samples: int,
    *,
    as_float32: bool = True,
) -> np.ndarray:
    """Decode an Intel/DVI IMA-ADPCM 4-bit block back into mono PCM audio.

    Args:
        data: Packed ADPCM bytes (low nibble first, high nibble second).
        predictor: First signed int16 PCM sample of the block.
        step_index: Initial IMA step table index (``0..88``).
        num_samples: Total number of PCM samples in this block (including ``predictor``).
        as_float32: When True (default), returns ``numpy.ndarray`` float32 in
            ``[-1.0, 1.0]``. When False, returns ``numpy.ndarray`` int16.

    Returns:
        1D ``numpy.ndarray`` of length ``num_samples``.

    Raises:
        TypeError: If ``data`` is not ``bytes`` or ``bytearray``.
        ValueError: If ``num_samples < 0`` or ``data`` has fewer nibbles than
            ``num_samples - 1``.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError(f"data must be bytes or bytearray, got {type(data).__name__}.")
    if isinstance(num_samples, bool) or not isinstance(num_samples, int) or num_samples < 0:
        raise ValueError(f"num_samples must be a non-negative integer, got {num_samples!r}.")

    dtype = np.float32 if as_float32 else np.int16
    if num_samples == 0:
        return np.empty(0, dtype=dtype)

    remaining = num_samples - 1
    needed_bytes = (remaining + 1) // 2
    if len(data) < needed_bytes:
        raise ValueError(
            f"IMA-ADPCM block truncated: need {needed_bytes} bytes for "
            f"{num_samples} samples, got {len(data)}."
        )

    pred = _clamp_int16(int(predictor))
    index = _clamp_step_index(int(step_index))
    pcm = [0] * num_samples
    pcm[0] = pred

    for i in range(remaining):
        byte_val = data[i >> 1]
        nibble = (byte_val & 0x0F) if (i & 1) == 0 else ((byte_val >> 4) & 0x0F)
        step = STEP_TABLE[index]

        vpdiff = step >> 3
        if nibble & 4:
            vpdiff += step
        if nibble & 2:
            vpdiff += step >> 1
        if nibble & 1:
            vpdiff += step >> 2

        if nibble & 8:
            pred -= vpdiff
        else:
            pred += vpdiff
        if pred > 32767:
            pred = 32767
        elif pred < -32768:
            pred = -32768

        index += INDEX_TABLE[nibble]
        if index < 0:
            index = 0
        elif index > 88:
            index = 88

        pcm[i + 1] = pred

    if not as_float32:
        return np.asarray(pcm, dtype=np.int16)

    arr = np.asarray(pcm, dtype=np.float32) / np.float32(32768.0)
    return np.clip(arr, -1.0, 1.0).astype(np.float32, copy=False)
