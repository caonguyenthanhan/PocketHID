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
    assert state_file.exists()  # Kept recovery file for when original device returns!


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


def test_propvariant_size_is_24_bytes_on_x64() -> None:
    import ctypes
    from pockethid_desktop.audio_duck import _PROPVARIANT

    assert ctypes.sizeof(_PROPVARIANT) == 24


def test_acquire_aborts_if_state_file_cannot_be_written(tmp_path: Path) -> None:
    # Passing a directory as state_path forces os.replace/write to fail.
    bad_path = tmp_path / "is_a_dir"
    bad_path.mkdir()
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    mgr = AudioDuckManager(backend=backend, state_path=bad_path)

    assert mgr.acquire("pc", mode="mute") is False
    assert backend.muted is False
    assert backend.mute_calls == []
    assert mgr.is_active is False


def test_crash_recovery_skips_unmute_when_volume_changed_to_95_percent(tmp_path: Path) -> None:
    state_file = tmp_path / "duck.json"
    state_file.write_text(
        json.dumps(
            {
                "endpoint_id": "spk-1",
                "prev_muted": False,
                "prev_volume": 0.40,
                "applied_mode": "mute",
                "applied_muted": True,
                "applied_volume": 0.40,
            }
        ),
        encoding="utf-8",
    )
    backend = FakeEndpointBackend(endpoint_id="spk-1", muted=True, volume=0.95)
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    assert mgr.recover_stale_state() is False
    assert backend.muted is True  # Must NOT blast speakers at 95%!
    assert not state_file.exists()


def test_recovery_keeps_state_file_when_snapshot_or_restore_fails(tmp_path: Path) -> None:
    class FlakyBackend(FakeEndpointBackend):
        def __init__(self) -> None:
            super().__init__(endpoint_id="spk-1", muted=True, volume=0.70)
            self.fail_snapshot = True
            self.fail_restore = False

        def get_snapshot(self):
            if self.fail_snapshot:
                return None
            return super().get_snapshot()

        def set_mute(self, muted: bool) -> bool:
            if self.fail_restore:
                return False
            return super().set_mute(muted)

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
    backend = FlakyBackend()
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    # 1. Endpoint unreadable -> keep recovery file
    assert mgr.recover_stale_state() is False
    assert state_file.exists()

    # 2. Restore call fails -> keep recovery file
    backend.fail_snapshot = False
    backend.fail_restore = True
    assert mgr.recover_stale_state() is False
    assert state_file.exists()

    # 3. Retry succeeds -> restores and removes file
    backend.fail_restore = False
    assert mgr.recover_stale_state() is True
    assert backend.muted is False
    assert not state_file.exists()


def test_handoff_lease_prevents_blip_between_audio_end_and_mic_busy(tmp_path: Path) -> None:
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    mgr = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert mgr.acquire("phone_audio", mode="mute") is True
    # audio_end(commit=False) holds handoff lease before releasing phone_audio
    mgr.hold_handoff(timeout_s=2.0)
    assert mgr.release("phone_audio") is False
    assert backend.muted is True
    assert backend.mute_calls == [True]

    # mic_busy fallback acquires pc and clears handoff -> zero unmute blip
    assert mgr.acquire("pc", mode="mute") is True
    assert mgr.release_handoff() is False
    assert backend.muted is True
    assert backend.mute_calls == [True]

    # Finally pc ends -> single clean restore
    assert mgr.release("pc") is True
    assert backend.muted is False
    assert backend.mute_calls == [True, False]


def test_controller_pwa_typing_does_not_duck_but_android_stt_does(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    cfg = DesktopConfig(audio_duck_mode="mute")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    recorder = MagicMock()
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=recorder,
        injector=MagicMock(),
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    # iPhone PWA typing MUST NOT mute speakers
    ctrl.update_phone_status("listening", partial_text="hello", source="pwa_typing")
    assert backend.muted is False
    assert backend.mute_calls == []

    # Android STT listening DOES mute speakers (when phone is registered), and error releases cleanly
    ctrl.register_phone("Pixel Test", transport="lan")
    ctrl.update_phone_status("listening", partial_text="xin chào")
    assert backend.muted is True
    ctrl.update_phone_status("error", error="mic failed")
    assert backend.muted is False


def test_cancel_during_handoff_blocks_late_mic_busy(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import AppState, DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    recorder = MagicMock()
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=recorder,
        injector=MagicMock(),
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    ctrl.register_phone("Pixel Test", transport="lan")
    ctrl.begin_phone_audio_stream(sample_rate=16000, language="vi", mode="dictation")
    assert backend.muted is True

    # Phone sends audio_end(commit=False) -> enters 2s handoff window
    ctrl.finish_phone_audio_stream(commit=False)
    assert backend.muted is True

    # User hits Cancel during the 2s handoff window!
    ctrl.cancel_recording()
    assert backend.muted is False

    # Late mic_busy MUST NOT auto-start PC mic or re-mute speakers!
    res = ctrl.update_phone_status("mic_busy", error="call")
    assert res["fallback_to_pc"] is False
    assert ctrl.state == AppState.IDLE
    assert recorder.start.call_count == 0
    assert backend.muted is False


def test_final_android_result_without_idle_releases_mute(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    injector = MagicMock()
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=MagicMock(),
        injector=injector,
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    ctrl.register_phone("Pixel Test", transport="lan")

    # Dictation final text without processing/idle
    ctrl.update_phone_status("listening", partial_text="xin chào")
    assert backend.muted is True
    ctrl.inject_remote_text("xin chào")
    assert backend.muted is False

    # Agent final utterance without processing/idle
    ctrl.update_phone_status("listening", partial_text="xuống hàng")
    assert backend.muted is True
    ctrl.execute_agent_utterance("xuống hàng", source="phone")
    assert backend.muted is False


def test_finish_voice_delivery_failure_and_timeout_release_mute(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=MagicMock(),
        injector=MagicMock(),
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    ctrl.register_phone("Pixel Test", transport="lan")
    ctrl.update_phone_status("listening", partial_text="đang nói")
    assert backend.muted is True

    # Simulate finish_voice failing to deliver (unregistered/dead socket)
    ctrl.phone_session.send_command = MagicMock(return_value=False)  # type: ignore[method-assign]
    ctrl.stop_recording()
    assert backend.muted is False


def test_handoff_expiry_emits_audio_ducked_false_to_pill(tmp_path: Path) -> None:
    import time as _time
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    events = []
    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=MagicMock(),
        injector=MagicMock(),
        on_state_change=events.append,
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    assert ctrl.audio_duck.acquire("phone_audio", mode="mute") is True
    ctrl.audio_duck.hold_handoff(
        timeout_s=0.12,
        on_expire=ctrl._on_audio_duck_handoff_expired,
    )
    ctrl.audio_duck.release("phone_audio")
    _time.sleep(0.25)

    assert backend.muted is False
    assert events
    assert events[-1].audio_ducked is False


def test_legacy_unregistered_pwa_without_source_does_not_duck(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=MagicMock(),
        injector=MagicMock(),
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    # Phone NOT registered (old iPhone Safari PWA typing without source field)
    ctrl.update_phone_status("listening", partial_text="gõ tay")
    assert backend.muted is False
    assert backend.mute_calls == []

    # Registered iPhone Safari PWA typing without source field MUST NOT mute
    ctrl.register_phone("iPhone Safari PWA", transport="lan")
    ctrl.update_phone_status("listening", partial_text="gõ tay trên safari")
    assert backend.muted is False
    assert backend.mute_calls == []


def test_toggle_recording_finish_voice_failure_releases_mute_all_modes(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    import pytest
    from pockethid_desktop.app import DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    for mode, use_pcm in (
        ("dictation", False),
        ("dictation", True),
        ("agent", False),
        ("agent", True),
    ):
        cfg = DesktopConfig(audio_duck_mode="mute", mic_source="phone")
        stt = MagicMock()
        stt.name = "mock"
        stt.is_loaded = True
        ctrl = DesktopCompanionController(
            config=cfg,
            stt_engine=stt,
            recorder=MagicMock(),
            injector=MagicMock(),
            config_path=tmp_path / f"cfg_{mode}_{use_pcm}.json",
        )
        backend = FakeEndpointBackend(muted=False, volume=0.70)
        ctrl.audio_duck = AudioDuckManager(
            backend=backend,
            state_path=tmp_path / f"duck_{mode}_{use_pcm}.json",
        )
        ctrl.register_phone("Pixel Test", transport="bluetooth")
        if use_pcm:
            ctrl.begin_phone_audio_stream(sample_rate=16000, language="vi", mode=mode)
        else:
            ctrl.update_phone_status("listening", partial_text="test")
        assert backend.muted is True, f"Expected mute active for {mode}/{use_pcm}"

        ctrl.phone_session.send_command = MagicMock(return_value=False)  # type: ignore[method-assign]
        ctrl.toggle_recording(mode=mode)
        assert backend.muted is False, f"Mute leaked for toggle_recording({mode}, pcm={use_pcm})"
        assert not ctrl.audio_duck.is_active


def test_multi_device_switch_restores_original_endpoint_without_touching_new(tmp_path: Path) -> None:
    class MultiDeviceBackend:
        def __init__(self) -> None:
            self.devices: dict[str, EndpointSnapshot] = {
                "spk-1": EndpointSnapshot("spk-1", muted=False, volume=0.70, is_headphone=False),
                "hp-1": EndpointSnapshot("hp-1", muted=False, volume=0.55, is_headphone=True),
            }
            self.default_id = "spk-1"

        def get_snapshot(self, endpoint_id: str | None = None) -> EndpointSnapshot | None:
            target = endpoint_id or self.default_id
            return self.devices.get(target)

        def set_mute(self, muted: bool, endpoint_id: str | None = None) -> bool:
            target = endpoint_id or self.default_id
            cur = self.devices.get(target)
            if cur is None:
                return False
            self.devices[target] = EndpointSnapshot(cur.endpoint_id, bool(muted), cur.volume, cur.is_headphone)
            return True

        def set_volume(self, level: float, endpoint_id: str | None = None) -> bool:
            target = endpoint_id or self.default_id
            cur = self.devices.get(target)
            if cur is None:
                return False
            self.devices[target] = EndpointSnapshot(cur.endpoint_id, cur.muted, float(level), cur.is_headphone)
            return True

    state_file = tmp_path / "duck.json"

    # 1. Mute speakers -> switch to headphones -> stop -> speakers restored, headphones untouched
    b1 = MultiDeviceBackend()
    m1 = AudioDuckManager(backend=b1, state_path=state_file)
    assert m1.acquire("pc", mode="mute") is True
    assert b1.devices["spk-1"].muted is True
    b1.default_id = "hp-1"
    assert m1.release("pc") is True
    assert b1.devices["spk-1"].muted is False
    assert b1.devices["hp-1"].muted is False
    assert abs(b1.devices["hp-1"].volume - 0.55) < 1e-6
    assert not state_file.exists()

    # 2. Duck speakers 70% -> 10% -> switch to headphones -> stop -> speakers 70%, headphones 55%
    b2 = MultiDeviceBackend()
    m2 = AudioDuckManager(backend=b2, state_path=state_file)
    assert m2.acquire("pc", mode="duck") is True
    assert abs(b2.devices["spk-1"].volume - 0.10) < 1e-6
    b2.default_id = "hp-1"
    assert m2.release("pc") is True
    assert abs(b2.devices["spk-1"].volume - 0.70) < 1e-6
    assert abs(b2.devices["hp-1"].volume - 0.55) < 1e-6
    assert not state_file.exists()

    # 3. Crash while switched to headphones -> restart -> speakers restored, headphones untouched
    b3 = MultiDeviceBackend()
    b3.devices["spk-1"] = EndpointSnapshot("spk-1", muted=True, volume=0.70, is_headphone=False)
    b3.default_id = "hp-1"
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
    m3 = AudioDuckManager(backend=b3, state_path=state_file)
    assert m3.recover_stale_state() is True
    assert b3.devices["spk-1"].muted is False
    assert b3.devices["hp-1"].muted is False
    assert not state_file.exists()


def test_three_device_unplugged_a_keeps_recovery_while_muting_b(tmp_path: Path) -> None:
    class ThreeDeviceBackend:
        def __init__(self) -> None:
            self.devices: dict[str, EndpointSnapshot] = {
                "spk-a": EndpointSnapshot("spk-a", muted=False, volume=0.70, is_headphone=False),
                "spk-b": EndpointSnapshot("spk-b", muted=False, volume=0.60, is_headphone=False),
                "spk-c": EndpointSnapshot("spk-c", muted=False, volume=0.50, is_headphone=False),
            }
            self.default_id = "spk-a"
            self.unplugged: set[str] = set()

        def get_snapshot(self, endpoint_id: str | None = None) -> EndpointSnapshot | None:
            target = endpoint_id or self.default_id
            if target in self.unplugged:
                return None
            return self.devices.get(target)

        def set_mute(self, muted: bool, endpoint_id: str | None = None) -> bool:
            target = endpoint_id or self.default_id
            if target in self.unplugged:
                return False
            cur = self.devices.get(target)
            if cur is None:
                return False
            self.devices[target] = EndpointSnapshot(cur.endpoint_id, bool(muted), cur.volume, cur.is_headphone)
            return True

        def set_volume(self, level: float, endpoint_id: str | None = None) -> bool:
            target = endpoint_id or self.default_id
            if target in self.unplugged:
                return False
            cur = self.devices.get(target)
            if cur is None:
                return False
            self.devices[target] = EndpointSnapshot(cur.endpoint_id, cur.muted, float(level), cur.is_headphone)
            return True

    state_file = tmp_path / "duck_multi.json"
    backend = ThreeDeviceBackend()
    mgr = AudioDuckManager(backend=backend, state_path=state_file)

    # 1. Start recording on Speaker A -> A gets muted
    assert mgr.acquire("pc", mode="mute") is True
    assert backend.devices["spk-a"].muted is True

    # 2. Unplug Speaker A while muted & switch default to Speaker B
    backend.unplugged.add("spk-a")
    backend.default_id = "spk-b"
    assert mgr.release("pc") is False  # A unreachable -> kept in recovery map
    assert mgr.is_active is False
    assert state_file.exists()

    # 3. Start NEW recording on Speaker B -> B MUST get muted AND A's record MUST NOT be overwritten!
    assert mgr.acquire("pc", mode="mute") is True
    assert backend.devices["spk-b"].muted is True
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert "spk-a" in saved["records"]
    assert "spk-b" in saved["records"]

    # 4. Stop recording on B -> B restores immediately, A stays pending until reconnected
    assert mgr.release("pc") is True
    assert backend.devices["spk-b"].muted is False
    assert state_file.exists()

    # 5. Reconnect A while B is actively recording -> recover_inactive_pending()
    #    MUST restore A without unmuting B!
    assert mgr.acquire("pc", mode="mute") is True
    assert backend.devices["spk-b"].muted is True
    backend.unplugged.discard("spk-a")
    assert mgr.recover_inactive_pending() is True
    assert backend.devices["spk-a"].muted is False
    assert backend.devices["spk-b"].muted is True  # Active B untouched!
    assert state_file.exists()
    saved_after = json.loads(state_file.read_text(encoding="utf-8"))
    assert "spk-a" not in saved_after["records"]
    assert "spk-b" in saved_after["records"]

    # 6. Finish recording on B -> B restores cleanly and file disappears
    assert mgr.release("pc") is True
    assert backend.devices["spk-b"].muted is False
    assert not state_file.exists()


def test_recorder_stop_error_emits_audio_ducked_false(tmp_path: Path) -> None:
    from unittest.mock import MagicMock
    from pockethid_desktop.app import AppState, DesktopCompanionController
    from pockethid_desktop.config import DesktopConfig

    events = []
    cfg = DesktopConfig(audio_duck_mode="mute", mic_source="pc")
    stt = MagicMock()
    stt.name = "mock"
    stt.is_loaded = True
    recorder = MagicMock()
    recorder.stop.side_effect = RuntimeError("device lost")
    ctrl = DesktopCompanionController(
        config=cfg,
        stt_engine=stt,
        recorder=recorder,
        injector=MagicMock(),
        on_state_change=events.append,
        config_path=tmp_path / "cfg.json",
    )
    backend = FakeEndpointBackend(muted=False, volume=0.70)
    ctrl.audio_duck = AudioDuckManager(backend=backend, state_path=tmp_path / "duck.json")

    ctrl.start_recording()
    assert backend.muted is True
    ctrl.stop_recording()
    assert backend.muted is False
    error_events = [e for e in events if e.state == AppState.ERROR]
    assert error_events
    assert error_events[-1].audio_ducked is False

