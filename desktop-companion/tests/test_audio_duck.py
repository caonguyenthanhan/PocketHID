"""Unit and controller integration tests for AudioDuckManager."""

from __future__ import annotations

import json
from pathlib import Path

from pockethid_desktop.audio_duck import AudioDuckManager, EndpointSnapshot


class FakeEndpointBackend:
    """In-memory mock of the Windows audio endpoint."""

    def __init__(
        self,
        *,
        endpoint_id: str = "spk-1",
        muted: bool = False,
        volume: float = 0.70,
        is_headphone: bool = False,
    ) -> None:
        self.endpoint_id = endpoint_id
        self.muted = muted
        self.volume = volume
        self.is_headphone = is_headphone
        self.mute_calls: list[bool] = []
        self.volume_calls: list[float] = []

    def get_snapshot(self) -> EndpointSnapshot | None:
        return EndpointSnapshot(
            endpoint_id=self.endpoint_id,
            muted=self.muted,
            volume=self.volume,
            is_headphone=self.is_headphone,
        )

    def set_mute(self, muted: bool) -> bool:
        self.muted = bool(muted)
        self.mute_calls.append(self.muted)
        return True

    def set_volume(self, level: float) -> bool:
        self.volume = max(0.0, min(1.0, float(level)))
        self.volume_calls.append(self.volume)
        return True


def test_keep_mode_never_touches_endpoint(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.80)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="keep") is False
    assert mgr.is_active is False
    assert backend.mute_calls == []
    assert backend.volume_calls == []
    assert mgr.release("pc") is False


def test_mute_mode_mutes_and_restores_cleanly(tmp_path: Path) -> None:
    state_file = tmp_path / "duck.json"
    backend = FakeEndpointBackend(muted=False, volume=0.65)
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    assert mgr.acquire("pc", mode="mute") is True
    assert backend.muted is True
    assert mgr.is_active is True
    assert state_file.exists()

    assert mgr.release("pc") is True
    assert backend.muted is False
    assert mgr.is_active is False
    assert not state_file.exists()


def test_already_muted_speaker_is_never_unmuted(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=True, volume=0.50)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="mute") is False
    assert mgr.release("pc") is False
    assert backend.muted is True
    assert backend.mute_calls == []


def test_duck_mode_lowers_to_10_percent_and_restores(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.75)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="duck") is True
    assert abs(backend.volume - 0.10) < 1e-6

    assert mgr.release("pc") is True
    assert abs(backend.volume - 0.75) < 1e-6


def test_duck_mode_keeps_volume_already_at_or_below_10_percent(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.08)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="duck") is False
    assert backend.volume_calls == []
    assert abs(backend.volume - 0.08) < 1e-6


def test_exclude_headphones_skips_mute_and_duck(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.70, is_headphone=True)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="mute", exclude_headphones=True) is False
    assert backend.mute_calls == []
    mgr.release("pc")

    assert mgr.acquire("pc", mode="mute", exclude_headphones=False) is True
    assert backend.muted is True
    mgr.release("pc")
    assert backend.muted is False


def test_respects_manual_unmute_during_recording(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="mute") is True
    # User unmutes manually mid-recording
    backend.muted = False
    assert mgr.release("pc") is False
    assert backend.mute_calls == [True]


def test_respects_manual_volume_change_during_duck(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.80)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("pc", mode="duck") is True
    # User manually turns volume up to 50% mid-recording
    backend.volume = 0.50
    assert mgr.release("pc") is False
    assert abs(backend.volume - 0.50) < 1e-6


def test_phone_to_pc_fallback_holds_mute_continuously(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("phone_audio", mode="mute") is True
    assert backend.mute_calls == [True]

    # Mic-busy fallback acquires "pc" BEFORE releasing "phone_audio"
    assert mgr.acquire("pc", mode="mute") is True
    assert mgr.release("phone_audio") is False
    assert backend.muted is True
    assert backend.mute_calls == [True]  # Zero unmute blip!

    # Releasing "pc" restores audio once
    assert mgr.release("pc") is True
    assert backend.muted is False
    assert backend.mute_calls == [True, False]


def test_crash_recovery_skips_changed_endpoint(tmp_path: Path) -> None:
    state_file = tmp_path / "duck.json"
    state_file.write_text(
        json.dumps(
            {
                "endpoint_id": "spk-old",
                "prev_muted": False,
                "prev_volume": 0.70,
                "applied_mode": "mute",
                "applied_muted": True,
                "applied_volume": 0.70,
            }
        ),
        encoding="utf-8",
    )
    backend = FakeEndpointBackend(endpoint_id="hp-new", muted=True, volume=0.40)
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    assert mgr.recover_stale_state() is False
    assert backend.muted is True  # Did NOT touch new device!
    assert not state_file.exists()


def test_crash_recovery_respects_manual_volume_after_crash(tmp_path: Path) -> None:
    state_file = tmp_path / "duck.json"
    state_file.write_text(
        json.dumps(
            {
                "endpoint_id": "spk-1",
                "prev_muted": False,
                "prev_volume": 0.80,
                "applied_mode": "duck",
                "applied_muted": False,
                "applied_volume": 0.10,
            }
        ),
        encoding="utf-8",
    )
    backend = FakeEndpointBackend(endpoint_id="spk-1", muted=False, volume=0.45)
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    assert mgr.recover_stale_state() is False
    assert abs(backend.volume - 0.45) < 1e-6  # Kept user's post-crash adjustment!
    assert not state_file.exists()


def test_crash_recovery_restores_matching_muted_state(tmp_path: Path) -> None:
    state_file = tmp_path / "duck.json"
    state_file.write_text(
        json.dumps(
            {
                "endpoint_id": "spk-1",
                "prev_muted": False,
                "prev_volume": 0.70,
                "applied_mode": "mute",
                "applied_muted": True,
                "applied_volume": 0.70,
            }
        ),
        encoding="utf-8",
    )
    backend = FakeEndpointBackend(endpoint_id="spk-1", muted=True, volume=0.70)
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    assert mgr.recover_stale_state() is True
    assert backend.muted is False
    assert not state_file.exists()
