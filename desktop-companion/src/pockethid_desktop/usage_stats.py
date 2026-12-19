"""Thread-safe persistent usage, hardware telemetry, battery drain, and ROI tracker.

Stores daily activity buckets atomically in ``~/.pockethid/usage_stats.json``
(with injectable ``stats_path``, ``clock``, and ``date_provider`` for
deterministic tests), estimates real non-charging battery drain (``%/hr``) ONLY
over intervals >= 2 minutes, and calculates productivity ROI (estimated minutes
saved vs. 40 WPM manual typing).
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
import json
import logging
from pathlib import Path
import secrets
import threading
import time
from typing import Any, Callable, Iterable, Mapping

from pockethid_desktop.win32_system import (
    get_laptop_battery_info,
    get_process_memory_mb,
    get_system_memory_info,
)

logger = logging.getLogger(__name__)

MANUAL_TYPING_WPM: float = 40.0
MIN_BATTERY_DRAIN_INTERVAL_SECONDS: float = 120.0
_MAX_ACTIVITY_TICK_DELTA_SECONDS: float = 3600.0
_AUTO_PERSIST_INTERVAL_SECONDS: float = 60.0

_BUCKET_FLOAT_KEYS: tuple[str, ...] = (
    "active_seconds",
    "connected_seconds",
    "recording_seconds_pc",
    "recording_seconds_phone",
)
_BUCKET_INT_KEYS: tuple[str, ...] = (
    "utterances_pc",
    "utterances_phone",
    "words_pc",
    "words_phone",
    "commands_count",
    "ai_edits_count",
)


def _empty_day_bucket() -> dict[str, Any]:
    bucket: dict[str, Any] = {}
    for k in _BUCKET_FLOAT_KEYS:
        bucket[k] = 0.0
    for k in _BUCKET_INT_KEYS:
        bucket[k] = 0
    return bucket


def _sanitize_bucket(raw: Any) -> dict[str, Any]:
    bucket = _empty_day_bucket()
    if not isinstance(raw, Mapping):
        return bucket
    for k in _BUCKET_FLOAT_KEYS:
        val = raw.get(k, 0.0)
        try:
            f = float(val)
            bucket[k] = max(0.0, f) if f == f else 0.0
        except (TypeError, ValueError):
            bucket[k] = 0.0
    for k in _BUCKET_INT_KEYS:
        val = raw.get(k, 0)
        try:
            bucket[k] = max(0, int(val))
        except (TypeError, ValueError):
            bucket[k] = 0
    return bucket


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        num = float(val)
        return num if num == num else default
    except (TypeError, ValueError):
        return default


def _safe_opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if num == num else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any, default: int = -1) -> int:
    if isinstance(val, bool):
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


class _BatteryDrainEstimator:
    """Computes real non-charging battery drain (%/hr) strictly over >= 2 min."""

    def __init__(self, *, min_interval_s: float = MIN_BATTERY_DRAIN_INTERVAL_SECONDS) -> None:
        self._min_interval_s = float(min_interval_s)
        self._start_time: float | None = None
        self._start_pct: int | None = None
        self._last_rate: float | None = None

    @property
    def rate_per_hr(self) -> float | None:
        return self._last_rate

    def reset(self) -> None:
        self._start_time = None
        self._start_pct = None
        self._last_rate = None

    def record(self, battery_pct: int, charging: bool, now: float) -> float | None:
        if charging or not (0 <= battery_pct <= 100):
            self.reset()
            return None

        if self._start_time is None or self._start_pct is None or battery_pct > self._start_pct:
            self._start_time = now
            self._start_pct = battery_pct
            self._last_rate = None
            return None

        elapsed = now - self._start_time
        if elapsed < self._min_interval_s:
            self._last_rate = None
            return None

        drop = max(0, self._start_pct - battery_pct)
        rate = round((drop / elapsed) * 3600.0, 2)
        self._last_rate = rate
        return rate


class UsageStatsTracker:
    """Thread-safe daily usage, hardware telemetry, and productivity ROI tracker."""

    def __init__(
        self,
        *,
        stats_path: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        date_provider: Callable[[], date] = date.today,
    ) -> None:
        """Initialize the tracker and load any persisted daily buckets.

        Args:
            stats_path: Target JSON path (e.g. ``~/.pockethid/usage_stats.json``).
                When ``None``, runs purely in-memory without writing to disk.
            clock: Monotonic clock callable (injectable for deterministic tests).
            date_provider: Calendar date callable (injectable for multi-day tests).
        """
        self._stats_path = stats_path
        self._clock = clock
        self._date_provider = date_provider
        self._lock = threading.Lock()

        self._days: dict[str, dict[str, Any]] = {}
        now = self._clock()
        self._last_tick_mono: float = now
        self._last_persist_mono: float = now

        self._laptop_drain = _BatteryDrainEstimator()
        self._phone_drain = _BatteryDrainEstimator()
        self._phone_telemetry: dict[str, Any] = {
            "battery_pct": -1,
            "charging": False,
            "battery_temp_c": None,
            "battery_drain_per_hr": None,
            "app_ram_mb": 0.0,
            "sys_ram_used_gb": 0.0,
            "sys_ram_total_gb": 0.0,
            "sys_ram_used_pct": 0.0,
            "screen_locked": False,
            "updated_at": 0.0,
        }

        if self._stats_path is not None:
            self._load_from_disk()

    @property
    def stats_path(self) -> Path | None:
        """Return configured persistence path (or ``None`` if in-memory only)."""
        return self._stats_path

    def _today_key(self) -> str:
        return self._date_provider().isoformat()

    def _get_or_create_day_locked(self, day_key: str) -> dict[str, Any]:
        bucket = self._days.get(day_key)
        if bucket is None:
            bucket = _empty_day_bucket()
            self._days[day_key] = bucket
        return bucket

    def _load_from_disk(self) -> None:
        assert self._stats_path is not None
        if not self._stats_path.exists():
            return
        try:
            raw = json.loads(self._stats_path.read_text(encoding="utf-8-sig"))
        except Exception:
            logger.warning(
                "Could not read usage stats from %s; starting fresh.",
                self._stats_path,
                exc_info=True,
            )
            return
        if not isinstance(raw, dict):
            return
        raw_days = raw.get("days", {})
        if not isinstance(raw_days, dict):
            return
        for key, value in raw_days.items():
            if isinstance(key, str) and len(key) == 10:
                self._days[key] = _sanitize_bucket(value)

    def _save_locked(self) -> None:
        if self._stats_path is None:
            return
        try:
            self._stats_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 1,
                "days": {k: self._days[k] for k in sorted(self._days.keys())},
            }
            content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            tmp = self._stats_path.with_name(
                f"{self._stats_path.name}.{secrets.token_hex(4)}.tmp"
            )
            tmp.write_text(content, encoding="utf-8")
            tmp.replace(self._stats_path)
            self._last_persist_mono = self._clock()
        except OSError:
            logger.debug("Failed to persist usage stats to %s", self._stats_path, exc_info=True)

    def flush(self) -> None:
        """Atomically persist current statistics to disk."""
        with self._lock:
            self._save_locked()

    def tick_activity(
        self,
        *,
        phone_connected: bool = False,
        persist: bool = False,
    ) -> None:
        """Accumulate elapsed active/connected seconds into today's bucket."""
        with self._lock:
            now = self._clock()
            delta = now - self._last_tick_mono
            if delta < 0.0:
                delta = 0.0
            elif delta > _MAX_ACTIVITY_TICK_DELTA_SECONDS:
                delta = _MAX_ACTIVITY_TICK_DELTA_SECONDS
            self._last_tick_mono = now

            if delta > 0.0:
                bucket = self._get_or_create_day_locked(self._today_key())
                bucket["active_seconds"] = round(bucket["active_seconds"] + delta, 3)
                if phone_connected:
                    bucket["connected_seconds"] = round(
                        bucket["connected_seconds"] + delta, 3
                    )

            if persist or (now - self._last_persist_mono) >= _AUTO_PERSIST_INTERVAL_SECONDS:
                self._save_locked()

    def record_utterance(
        self,
        *,
        source: str,
        text: str,
        recording_seconds: float = 0.0,
        ai_edited: bool = False,
    ) -> None:
        """Record a completed dictated utterance (PC or Phone) and persist."""
        words = len(text.strip().split()) if isinstance(text, str) else 0
        rec_s = max(0.0, float(recording_seconds))
        src = "phone" if str(source).strip().lower() == "phone" else "pc"

        with self._lock:
            bucket = self._get_or_create_day_locked(self._today_key())
            if src == "phone":
                bucket["utterances_phone"] += 1
                bucket["words_phone"] += words
                bucket["recording_seconds_phone"] = round(
                    bucket["recording_seconds_phone"] + rec_s, 3
                )
            else:
                bucket["utterances_pc"] += 1
                bucket["words_pc"] += words
                bucket["recording_seconds_pc"] = round(
                    bucket["recording_seconds_pc"] + rec_s, 3
                )
            if ai_edited:
                bucket["ai_edits_count"] += 1
            self._save_locked()

    def record_command(
        self,
        *,
        source: str = "pc",
        recording_seconds: float = 0.0,
    ) -> None:
        """Record an executed voice command and optional recording time."""
        rec_s = max(0.0, float(recording_seconds))
        src = "phone" if str(source).strip().lower() == "phone" else "pc"

        with self._lock:
            bucket = self._get_or_create_day_locked(self._today_key())
            bucket["commands_count"] += 1
            if rec_s > 0.0:
                key = (
                    "recording_seconds_phone"
                    if src == "phone"
                    else "recording_seconds_pc"
                )
                bucket[key] = round(bucket[key] + rec_s, 3)
            self._save_locked()

    def record_laptop_battery_sample(
        self, battery_pct: int, charging: bool
    ) -> float | None:
        """Record a laptop battery sample; return measured %/hr drain or ``None``."""
        with self._lock:
            return self._laptop_drain.record(
                int(battery_pct), bool(charging), self._clock()
            )

    def record_phone_battery_sample(
        self, battery_pct: int, charging: bool
    ) -> float | None:
        """Record a phone battery sample; return measured %/hr drain or ``None``."""
        with self._lock:
            return self._phone_drain.record(
                int(battery_pct), bool(charging), self._clock()
            )

    def update_phone_telemetry(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Store the latest live phone RAM/battery/lock-screen telemetry snapshot."""
        if not isinstance(payload, Mapping):
            raise TypeError("phone telemetry payload must be a mapping.")

        battery_pct = _safe_int(payload.get("battery_pct", -1), -1)
        if not (0 <= battery_pct <= 100):
            battery_pct = -1
        charging = bool(payload.get("charging", False))
        battery_temp_c = _safe_opt_float(payload.get("battery_temp_c"))
        reported_drain = _safe_opt_float(payload.get("battery_drain_per_hr"))
        if reported_drain is not None and (reported_drain < 0.0 or charging):
            reported_drain = None

        app_ram_mb = max(0.0, round(_safe_float(payload.get("app_ram_mb", 0.0)), 1))
        sys_ram_used_gb = max(
            0.0, round(_safe_float(payload.get("sys_ram_used_gb", 0.0)), 2)
        )
        sys_ram_total_gb = max(
            0.0, round(_safe_float(payload.get("sys_ram_total_gb", 0.0)), 2)
        )
        sys_ram_used_pct = max(
            0.0,
            min(100.0, round(_safe_float(payload.get("sys_ram_used_pct", 0.0)), 1)),
        )
        screen_locked = bool(payload.get("screen_locked", False))

        with self._lock:
            now = self._clock()
            measured_drain = self._phone_drain.record(battery_pct, charging, now)
            effective_drain = (
                round(reported_drain, 2)
                if reported_drain is not None
                else measured_drain
            )
            self._phone_telemetry = {
                "battery_pct": battery_pct,
                "charging": charging,
                "battery_temp_c": (
                    round(battery_temp_c, 1) if battery_temp_c is not None else None
                ),
                "battery_drain_per_hr": effective_drain,
                "app_ram_mb": app_ram_mb,
                "sys_ram_used_gb": sys_ram_used_gb,
                "sys_ram_total_gb": sys_ram_total_gb,
                "sys_ram_used_pct": sys_ram_used_pct,
                "screen_locked": screen_locked,
                "updated_at": now,
            }
            return dict(self._phone_telemetry)

    def _aggregate_keys_locked(self, keys: Iterable[str]) -> dict[str, Any]:
        totals = _empty_day_bucket()
        for key in keys:
            bucket = self._days.get(key)
            if bucket is None:
                continue
            for fk in _BUCKET_FLOAT_KEYS:
                totals[fk] += float(bucket.get(fk, 0.0))
            for ik in _BUCKET_INT_KEYS:
                totals[ik] += int(bucket.get(ik, 0))

        total_words = totals["words_pc"] + totals["words_phone"]
        total_utterances = totals["utterances_pc"] + totals["utterances_phone"]
        total_rec_s = totals["recording_seconds_pc"] + totals["recording_seconds_phone"]
        estimated_saved = max(
            0.0, (total_words / MANUAL_TYPING_WPM) - (total_rec_s / 60.0)
        )

        return {
            "active_seconds": round(totals["active_seconds"], 1),
            "active_minutes": round(totals["active_seconds"] / 60.0, 1),
            "connected_seconds": round(totals["connected_seconds"], 1),
            "connected_minutes": round(totals["connected_seconds"] / 60.0, 1),
            "recording_seconds_pc": round(totals["recording_seconds_pc"], 1),
            "recording_seconds_phone": round(totals["recording_seconds_phone"], 1),
            "recording_seconds_total": round(total_rec_s, 1),
            "utterances_pc": totals["utterances_pc"],
            "utterances_phone": totals["utterances_phone"],
            "total_utterances": total_utterances,
            "words_pc": totals["words_pc"],
            "words_phone": totals["words_phone"],
            "total_words": total_words,
            "commands_count": totals["commands_count"],
            "ai_edits_count": totals["ai_edits_count"],
            "estimated_minutes_saved": round(estimated_saved, 2),
        }

    def get_summary(
        self,
        *,
        phone_connected: bool = False,
        phone_device: str = "",
        phone_transport: str = "",
        laptop_ram_mb: float | None = None,
        laptop_sys_mem: Mapping[str, float] | None = None,
        laptop_battery: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return aggregated today/7-day/all-time ROI stats and live device telemetry."""
        self.tick_activity(phone_connected=phone_connected, persist=False)

        app_ram = (
            float(laptop_ram_mb)
            if laptop_ram_mb is not None
            else get_process_memory_mb()
        )
        sys_mem = (
            dict(laptop_sys_mem)
            if laptop_sys_mem is not None
            else get_system_memory_info()
        )
        bat_info = (
            dict(laptop_battery)
            if laptop_battery is not None
            else get_laptop_battery_info()
        )

        bat_pct = _safe_int(bat_info.get("battery_pct", -1), -1)
        bat_charging = bool(bat_info.get("charging", False))
        has_battery = bool(bat_info.get("has_battery", bat_pct >= 0))

        with self._lock:
            laptop_drain = self._laptop_drain.record(
                bat_pct, bat_charging, self._clock()
            )
            today_dt = self._date_provider()
            today_key = today_dt.isoformat()
            last_7_dates = [today_dt - timedelta(days=offset) for offset in range(6, -1, -1)]
            last_7_keys = [d.isoformat() for d in last_7_dates]

            today_agg = self._aggregate_keys_locked([today_key])
            week_agg = self._aggregate_keys_locked(last_7_keys)
            all_agg = self._aggregate_keys_locked(self._days.keys())

            daily_series: list[dict[str, Any]] = []
            for d in last_7_dates:
                iso = d.isoformat()
                day_agg = self._aggregate_keys_locked([iso])
                daily_series.append(
                    {
                        "date": iso,
                        "label": d.strftime("%d/%m"),
                        "words": day_agg["total_words"],
                        "words_pc": day_agg["words_pc"],
                        "words_phone": day_agg["words_phone"],
                        "active_minutes": day_agg["active_minutes"],
                        "saved_minutes": day_agg["estimated_minutes_saved"],
                    }
                )

            phone_snap = dict(self._phone_telemetry)

        return {
            "today": today_agg,
            "last_7_days": week_agg,
            "all_time": all_agg,
            "daily_series": daily_series,
            "laptop": {
                "app_ram_mb": round(app_ram, 1),
                "sys_ram_used_gb": round(_safe_float(sys_mem.get("used_gb", 0.0)), 2),
                "sys_ram_total_gb": round(_safe_float(sys_mem.get("total_gb", 0.0)), 2),
                "sys_ram_used_pct": round(_safe_float(sys_mem.get("used_pct", 0.0)), 1),
                "battery_pct": bat_pct,
                "charging": bat_charging,
                "has_battery": has_battery,
                "battery_drain_per_hr": laptop_drain,
            },
            "phone": {
                "connected": bool(phone_connected),
                "device_name": str(phone_device or ""),
                "transport": str(phone_transport or ""),
                **phone_snap,
            },
        }

    def export_csv(self, dest_path: Path) -> Path:
        """Export daily usage and ROI statistics to a UTF-8-SIG CSV file."""
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        headers = [
            "date",
            "active_minutes",
            "connected_minutes",
            "recording_seconds_pc",
            "recording_seconds_phone",
            "utterances_pc",
            "utterances_phone",
            "words_pc",
            "words_phone",
            "total_words",
            "commands_count",
            "ai_edits_count",
            "estimated_minutes_saved",
        ]
        with self._lock:
            sorted_keys = sorted(self._days.keys())
            rows = [
                (key, self._aggregate_keys_locked([key])) for key in sorted_keys
            ]

        with target.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            for day_key, agg in rows:
                writer.writerow(
                    [
                        day_key,
                        agg["active_minutes"],
                        agg["connected_minutes"],
                        agg["recording_seconds_pc"],
                        agg["recording_seconds_phone"],
                        agg["utterances_pc"],
                        agg["utterances_phone"],
                        agg["words_pc"],
                        agg["words_phone"],
                        agg["total_words"],
                        agg["commands_count"],
                        agg["ai_edits_count"],
                        agg["estimated_minutes_saved"],
                    ]
                )
        return target

    def reset(self) -> None:
        """Clear all recorded daily usage statistics and persist empty state."""
        with self._lock:
            self._days.clear()
            self._last_tick_mono = self._clock()
            self._laptop_drain.reset()
            self._phone_drain.reset()
            self._save_locked()
