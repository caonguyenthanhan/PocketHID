"""Safe Windows system audio ducking / muting during active voice capture.

Design invariants:
1. Controlled via ref-counted named leases (e.g. ``"pc"``, ``"phone_audio"``),
   NEVER by UI state events (so typing in iPhone PWA never mutes PC audio).
2. Acquiring a second lease before releasing the first (e.g. Phone -> PC
   mic-busy fallback) keeps audio muted/ducked seamlessly without any blip.
3. Persists a crash-recovery snapshot containing ``endpoint_id``, original
   mute/volume, and applied mute/volume. On both normal restore and startup
   recovery, it skips restoring if:
   - the default output endpoint changed,
   - the speaker was already muted / <= duck level before capture, or
   - the user manually changed mute or volume in the meantime.
4. Uses pure stdlib ``ctypes`` COM on Windows (no extra dependencies or drivers)
   and degrades gracefully to a no-op on non-Windows or unsupported hardware.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

logger = logging.getLogger(__name__)

AUDIO_DUCK_MODES: frozenset[str] = frozenset({"keep", "duck", "mute"})
DUCK_TARGET_VOLUME: float = 0.10
VOLUME_EPSILON: float = 0.02
STATE_FILENAME: str = "audio_duck_state.json"

# Windows EndpointFormFactor enum values (mmdeviceapi.h)
_FORM_FACTOR_HEADPHONES = 3
_FORM_FACTOR_HEADSET = 5


@dataclass(frozen=True)
class EndpointSnapshot:
    """Point-in-time state of the default Windows audio render endpoint."""

    endpoint_id: str
    muted: bool
    volume: float  # scalar in [0.0, 1.0]
    is_headphone: bool = False


class EndpointBackend(Protocol):
    """Abstract interface over the OS audio endpoint (mocked in unit tests)."""

    def get_snapshot(self) -> EndpointSnapshot | None: ...

    def set_mute(self, muted: bool) -> bool: ...

    def set_volume(self, level: float) -> bool: ...


class _NoOpBackend:
    """Fallback backend used on non-Windows platforms."""

    def get_snapshot(self) -> EndpointSnapshot | None:
        return None

    def set_mute(self, muted: bool) -> bool:
        return False

    def set_volume(self, level: float) -> bool:
        return False


def _build_windows_backend() -> EndpointBackend:
    if sys.platform != "win32":
        return _NoOpBackend()
    return _WindowsComEndpointBackend()


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, value: str) -> "_GUID":
        import uuid

        u = uuid.UUID(value)
        data4 = (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:])
        return cls(u.time_low, u.time_mid, u.time_hi_version, data4)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT(ctypes.Structure):
    # Exact Windows x64 PROPVARIANT size: 8-byte header + 16-byte union = 24 bytes.
    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("wReserved1", ctypes.c_uint16),
        ("wReserved2", ctypes.c_uint16),
        ("wReserved3", ctypes.c_uint16),
        ("uintVal", ctypes.c_uint32),
        ("_pad1", ctypes.c_uint32),
        ("_pad2", ctypes.c_uint64),
    ]


_CLSID_MMDeviceEnumerator = _GUID.from_string("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _GUID.from_string("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAudioEndpointVolume = _GUID.from_string("5CDF2C82-841E-4546-9722-0CF74078229A")
_PKEY_AUDIO_ENDPOINT_FORM_FACTOR = _PROPERTYKEY(
    _GUID.from_string("1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E"),
    0,
)
_CLSCTX_ALL = 23
_E_RENDER = 0
_E_CONSOLE = 0
_STGM_READ = 0


def _vtable_func(ptr: ctypes.c_void_p, index: int, restype, *argtypes):
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return proto(vtable[index])


def _com_release(ptr: ctypes.c_void_p | None) -> None:
    if ptr and ptr.value:
        try:
            release = _vtable_func(ptr, 2, ctypes.c_ulong)
            release(ptr)
        except Exception:
            pass


class _WindowsComEndpointBackend:
    """Minimal pure-ctypes WASAPI IAudioEndpointVolume backend (Windows 10/11)."""

    def _with_endpoint(self, fn, endpoint_id: str | None = None):
        ole32 = ctypes.windll.ole32
        coinit_hr = ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
        did_init = coinit_hr in (0, 1)  # S_OK or S_FALSE
        enumerator = ctypes.c_void_p()
        device = ctypes.c_void_p()
        volume = ctypes.c_void_p()
        try:
            hr = ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MMDeviceEnumerator),
                None,
                _CLSCTX_ALL,
                ctypes.byref(_IID_IMMDeviceEnumerator),
                ctypes.byref(enumerator),
            )
            if hr != 0 or not enumerator.value:
                return None

            if endpoint_id:
                # IMMDeviceEnumerator::GetDevice (vtable idx 5) targets exact endpoint by ID
                # even if the user switched default output to headphones mid-recording.
                get_device = _vtable_func(
                    enumerator,
                    5,
                    ctypes.c_long,
                    ctypes.c_wchar_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                hr = get_device(enumerator, endpoint_id, ctypes.byref(device))
            else:
                # IMMDeviceEnumerator::GetDefaultAudioEndpoint (vtable idx 4)
                get_default = _vtable_func(
                    enumerator,
                    4,
                    ctypes.c_long,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                hr = get_default(enumerator, _E_RENDER, _E_CONSOLE, ctypes.byref(device))
            if hr != 0 or not device.value:
                return None

            # IMMDevice::Activate (vtable idx 3)
            activate = _vtable_func(
                device,
                3,
                ctypes.c_long,
                ctypes.POINTER(_GUID),
                ctypes.c_uint32,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            )
            hr = activate(
                device,
                ctypes.byref(_IID_IAudioEndpointVolume),
                _CLSCTX_ALL,
                None,
                ctypes.byref(volume),
            )
            if hr != 0 or not volume.value:
                return None

            return fn(device, volume, ole32)
        except Exception:
            logger.debug("Windows COM audio endpoint call failed", exc_info=True)
            return None
        finally:
            _com_release(volume)
            _com_release(device)
            _com_release(enumerator)
            if did_init:
                try:
                    ole32.CoUninitialize()
                except Exception:
                    pass

    def get_snapshot(self, endpoint_id: str | None = None) -> EndpointSnapshot | None:
        def _read(device, volume, ole32):
            # IMMDevice::GetId (vtable idx 5)
            id_ptr = ctypes.c_wchar_p()
            get_id = _vtable_func(device, 5, ctypes.c_long, ctypes.POINTER(ctypes.c_wchar_p))
            resolved_id = ""
            if get_id(device, ctypes.byref(id_ptr)) == 0 and id_ptr.value:
                resolved_id = str(id_ptr.value)
                ole32.CoTaskMemFree(id_ptr)

            # IAudioEndpointVolume::GetMute (vtable idx 15)
            muted_val = ctypes.c_int(0)
            get_mute = _vtable_func(volume, 15, ctypes.c_long, ctypes.POINTER(ctypes.c_int))
            if get_mute(volume, ctypes.byref(muted_val)) != 0:
                return None

            # IAudioEndpointVolume::GetMasterVolumeLevelScalar (vtable idx 9)
            vol_val = ctypes.c_float(0.0)
            get_vol = _vtable_func(volume, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
            if get_vol(volume, ctypes.byref(vol_val)) != 0:
                return None

            is_headphone = False
            prop_store = ctypes.c_void_p()
            try:
                # IMMDevice::OpenPropertyStore (vtable idx 4)
                open_props = _vtable_func(
                    device,
                    4,
                    ctypes.c_long,
                    ctypes.c_uint32,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                if open_props(device, _STGM_READ, ctypes.byref(prop_store)) == 0 and prop_store.value:
                    pv = _PROPVARIANT()
                    # IPropertyStore::GetValue (vtable idx 5)
                    get_value = _vtable_func(
                        prop_store,
                        5,
                        ctypes.c_long,
                        ctypes.POINTER(_PROPERTYKEY),
                        ctypes.POINTER(_PROPVARIANT),
                    )
                    if get_value(prop_store, ctypes.byref(_PKEY_AUDIO_ENDPOINT_FORM_FACTOR), ctypes.byref(pv)) == 0:
                        if pv.uintVal in (_FORM_FACTOR_HEADPHONES, _FORM_FACTOR_HEADSET):
                            is_headphone = True
            except Exception:
                pass
            finally:
                _com_release(prop_store)

            return EndpointSnapshot(
                endpoint_id=resolved_id,
                muted=bool(muted_val.value),
                volume=max(0.0, min(1.0, float(vol_val.value))),
                is_headphone=is_headphone,
            )

        return self._with_endpoint(_read, endpoint_id=endpoint_id)

    def set_mute(self, muted: bool, endpoint_id: str | None = None) -> bool:
        def _write(_device, volume, _ole32):
            # IAudioEndpointVolume::SetMute (vtable idx 14)
            fn = _vtable_func(volume, 14, ctypes.c_long, ctypes.c_int, ctypes.c_void_p)
            return fn(volume, 1 if muted else 0, None) == 0

        return bool(self._with_endpoint(_write, endpoint_id=endpoint_id))

    def set_volume(self, level: float, endpoint_id: str | None = None) -> bool:
        clamped = max(0.0, min(1.0, float(level)))

        def _write(_device, volume, _ole32):
            # IAudioEndpointVolume::SetMasterVolumeLevelScalar (vtable idx 7)
            fn = _vtable_func(volume, 7, ctypes.c_long, ctypes.c_float, ctypes.c_void_p)
            return fn(volume, ctypes.c_float(clamped), None) == 0

        return bool(self._with_endpoint(_write, endpoint_id=endpoint_id))


def default_state_path() -> Path:
    return Path.home() / ".pockethid" / STATE_FILENAME


class AudioDuckManager:
    """Thread-safe lease-based audio muter/ducker with crash recovery."""

    def __init__(
        self,
        *,
        backend: EndpointBackend | None = None,
        state_path: Path | None = None,
    ) -> None:
        self._backend: EndpointBackend = backend if backend is not None else _build_windows_backend()
        self._state_path: Path = state_path if state_path is not None else default_state_path()
        self._lock = threading.Lock()
        self._leases: set[str] = set()
        self._active_endpoints: set[str] = set()
        self._pending_records: dict[str, dict] = {}
        self._handoff_timer: threading.Timer | None = None

    @property
    def is_active(self) -> bool:
        with self._lock:
            return bool(self._active_endpoints)

    def _cancel_handoff_timer_locked(self) -> None:
        if self._handoff_timer is not None:
            self._handoff_timer.cancel()
            self._handoff_timer = None

    def _load_records_from_disk_locked(self) -> dict[str, dict]:
        if not self._state_path.exists():
            return {}
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
        except Exception:
            self._remove_state_file()
            return {}
        if not isinstance(raw, dict):
            self._remove_state_file()
            return {}
        if isinstance(raw.get("records"), dict):
            out: dict[str, dict] = {}
            for key, rec in raw["records"].items():
                if isinstance(rec, dict):
                    ep_id = str(rec.get("endpoint_id", key))
                    out[ep_id] = rec
            return out
        # Backwards compatibility with legacy single-record format.
        if "applied_mode" in raw:
            ep_id = str(raw.get("endpoint_id", ""))
            return {ep_id: raw}
        return {}

    def _persist_records_locked(self, records: dict[str, dict]) -> bool:
        if not records:
            self._remove_state_file()
            return True
        return self._write_state_file({"records": records})

    def _write_state_file(self, data: dict) -> bool:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._state_path)
            return True
        except Exception:
            logger.debug("Failed to persist audio duck recovery state", exc_info=True)
            return False

    def _remove_state_file(self) -> None:
        try:
            if self._state_path.exists():
                self._state_path.unlink()
        except Exception:
            logger.debug("Failed to remove audio duck recovery state", exc_info=True)

    def _backend_get_snapshot(self, endpoint_id: str | None = None) -> EndpointSnapshot | None:
        if endpoint_id:
            try:
                return self._backend.get_snapshot(endpoint_id=endpoint_id)  # type: ignore[call-arg]
            except TypeError:
                return self._backend.get_snapshot()
        return self._backend.get_snapshot()

    def _backend_set_mute(self, muted: bool, endpoint_id: str | None = None) -> bool:
        if endpoint_id:
            try:
                return self._backend.set_mute(muted, endpoint_id=endpoint_id)  # type: ignore[call-arg]
            except TypeError:
                return self._backend.set_mute(muted)
        return self._backend.set_mute(muted)

    def _backend_set_volume(self, level: float, endpoint_id: str | None = None) -> bool:
        if endpoint_id:
            try:
                return self._backend.set_volume(level, endpoint_id=endpoint_id)  # type: ignore[call-arg]
            except TypeError:
                return self._backend.set_volume(level)
        return self._backend.set_volume(level)

    def _restore_from_record(self, record: dict, *, context: str) -> tuple[bool, bool]:
        """Restore the exact original endpoint by ``endpoint_id`` without touching a new device.

        Returns ``(restored, should_delete_state_file)``. Keeps the recovery
        file when the original endpoint is unreachable or the restore call fails
        so a future release/startup can retry cleanly.
        """
        saved_id = str(record.get("endpoint_id", "")).strip()
        target_id = saved_id or None

        cur = self._backend_get_snapshot(target_id)
        if cur is None:
            logger.warning(
                "Audio duck (%s): original endpoint %r unreachable; keeping recovery file",
                context,
                saved_id,
            )
            return False, False

        if saved_id and cur.endpoint_id != saved_id:
            logger.info(
                "Audio duck (%s): original endpoint %r not active (got %r); keeping recovery file",
                context,
                saved_id,
                cur.endpoint_id,
            )
            return False, False

        applied_mode = str(record.get("applied_mode", ""))
        prev_muted = bool(record.get("prev_muted", False))
        prev_volume = float(record.get("prev_volume", 1.0))
        applied_volume = float(record.get("applied_volume", prev_volume))

        if prev_muted:
            # Never unmute a speaker that was already muted beforehand.
            return False, True

        if applied_mode == "mute":
            if not cur.muted:
                logger.info("Audio duck (%s): user unmuted manually; respecting change", context)
                return False, True
            if abs(cur.volume - prev_volume) > VOLUME_EPSILON:
                logger.info(
                    "Audio duck (%s): user changed volume while muted (%.2f -> %.2f); skipping auto-unmute",
                    context,
                    prev_volume,
                    cur.volume,
                )
                return False, True
            if not self._backend_set_mute(False, target_id):
                logger.warning("Audio duck (%s): set_mute(False) failed; keeping recovery file", context)
                return False, False
            return True, True

        if applied_mode == "duck":
            if cur.muted != prev_muted:
                logger.info("Audio duck (%s): user changed mute while ducked; respecting change", context)
                return False, True
            if abs(cur.volume - applied_volume) > VOLUME_EPSILON:
                logger.info(
                    "Audio duck (%s): user changed volume manually (%.2f vs %.2f); respecting change",
                    context,
                    cur.volume,
                    applied_volume,
                )
                return False, True
            if not self._backend_set_volume(prev_volume, target_id):
                logger.warning("Audio duck (%s): set_volume(%.2f) failed; keeping recovery file", context, prev_volume)
                return False, False
            return True, True

        return False, True

    def _restore_pending_locked(self, *, context: str, skip_active: bool = False) -> bool:
        any_restored = False
        remaining: dict[str, dict] = {}
        for ep_id, record in list(self._pending_records.items()):
            if skip_active and ep_id in self._active_endpoints:
                remaining[ep_id] = record
                continue
            restored, should_delete = self._restore_from_record(record, context=context)
            if restored:
                any_restored = True
            if not should_delete:
                remaining[ep_id] = record
        self._pending_records = remaining
        self._persist_records_locked(self._pending_records)
        return any_restored

    def recover_inactive_pending(self) -> bool:
        """Restore only pending endpoints that are NOT currently active in this session.

        Safe to call while another endpoint (e.g. Speaker B) is actively muted/ducked
        for an ongoing recording session.
        """
        with self._lock:
            if not self._pending_records:
                return False
            return self._restore_pending_locked(
                context="inactive-pending-recovery",
                skip_active=True,
            )

    def recover_stale_state(self) -> bool:
        """Recover audio left muted/ducked by a previous crashed process."""
        with self._lock:
            if not self._state_path.exists():
                return False
            disk_records = self._load_records_from_disk_locked()
            if not disk_records:
                return False
            for ep_id, rec in disk_records.items():
                if ep_id not in self._pending_records:
                    self._pending_records[ep_id] = rec
            return self._restore_pending_locked(context="crash-recovery")

    def acquire(
        self,
        lease: str,
        *,
        mode: str = "keep",
        exclude_headphones: bool = True,
    ) -> bool:
        """Acquire a named capture lease and apply mute/duck on the current endpoint.

        Supports multiple endpoints independently: if Speaker A is unplugged
        while still pending recovery, a new session on Speaker B still mutes B
        without overwriting A's recovery record.
        """
        norm_mode = (mode or "keep").strip().lower()
        with self._lock:
            self._leases.add(lease)
            if norm_mode not in ("duck", "mute"):
                return bool(self._active_endpoints)

            snap = self._backend.get_snapshot()
            if snap is None:
                return bool(self._active_endpoints)
            if snap.endpoint_id in self._active_endpoints:
                return True
            if exclude_headphones and snap.is_headphone:
                logger.debug("Audio duck skipped: active output is headphones/headset")
                return bool(self._active_endpoints)
            if snap.muted:
                # Already muted before capture started; never touch or unmute later.
                return bool(self._active_endpoints)

            record = {
                "endpoint_id": snap.endpoint_id,
                "prev_muted": snap.muted,
                "prev_volume": snap.volume,
                "applied_mode": norm_mode,
                "applied_muted": False,
                "applied_volume": snap.volume,
                "pid": os.getpid(),
                "created_at": time.time(),
            }

            if norm_mode == "mute":
                record["applied_muted"] = True
                staged = dict(self._pending_records)
                staged[snap.endpoint_id] = record
                if not self._persist_records_locked(staged):
                    logger.warning("Audio duck skipped: failed to persist recovery state")
                    return bool(self._active_endpoints)
                if not self._backend_set_mute(True, snap.endpoint_id or None):
                    self._persist_records_locked(self._pending_records)
                    return bool(self._active_endpoints)
                self._pending_records = staged
                self._active_endpoints.add(snap.endpoint_id)
                return True

            # norm_mode == "duck"
            if snap.volume <= DUCK_TARGET_VOLUME + 1e-6:
                # Already at or below 10%; keep as-is.
                return bool(self._active_endpoints)
            record["applied_volume"] = DUCK_TARGET_VOLUME
            staged = dict(self._pending_records)
            staged[snap.endpoint_id] = record
            if not self._persist_records_locked(staged):
                logger.warning("Audio duck skipped: failed to persist recovery state")
                return bool(self._active_endpoints)
            if not self._backend_set_volume(DUCK_TARGET_VOLUME, snap.endpoint_id or None):
                self._persist_records_locked(self._pending_records)
                return bool(self._active_endpoints)
            self._pending_records = staged
            self._active_endpoints.add(snap.endpoint_id)
            return True

    def hold_handoff(
        self,
        lease: str = "phone_handoff",
        *,
        timeout_s: float = 2.0,
        on_expire: Callable[[], None] | None = None,
    ) -> None:
        """Hold an existing mute/duck briefly across phone->PC fallback handoff."""
        with self._lock:
            if not self._active_endpoints:
                return
            self._cancel_handoff_timer_locked()
            self._leases.add(lease)

            def _expire() -> None:
                self.release(lease)
                if on_expire is not None:
                    try:
                        on_expire()
                    except Exception:
                        logger.debug("Audio duck handoff on_expire callback failed", exc_info=True)

            timer = threading.Timer(max(0.1, float(timeout_s)), _expire)
            timer.daemon = True
            self._handoff_timer = timer
            timer.start()

    def release_handoff(self, lease: str = "phone_handoff") -> bool:
        """Cancel the handoff timer and release the grace lease immediately."""
        with self._lock:
            self._cancel_handoff_timer_locked()
        return self.release(lease)

    def release(self, lease: str) -> bool:
        """Release a named lease; restores all reachable pending endpoints when last lease exits."""
        with self._lock:
            if lease == "phone_handoff":
                self._cancel_handoff_timer_locked()
            self._leases.discard(lease)
            if self._leases or (not self._active_endpoints and not self._pending_records):
                return False
            self._active_endpoints.clear()
            return self._restore_pending_locked(context="release")

    def release_all(self) -> bool:
        """Force-release all leases (e.g. during graceful shutdown)."""
        with self._lock:
            self._cancel_handoff_timer_locked()
            self._leases.clear()
            if not self._active_endpoints and not self._pending_records:
                return False
            self._active_endpoints.clear()
            return self._restore_pending_locked(context="shutdown")
