package dev.aleian.pockethid.stats

import android.app.ActivityManager
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Debug
import android.os.PowerManager
import dev.aleian.pockethid.time.MonotonicClock
import dev.aleian.pockethid.time.SystemMonotonicClock
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.roundToInt

/**
 * Snapshot of real measured Android phone resource telemetry.
 *
 * [batteryDrainPerHr] is `null` while charging or before at least 2 minutes of continuous
 * non-charging observation have elapsed — never fabricated or hardcoded.
 */
data class PhoneTelemetrySnapshot(
    val batteryPct: Int,
    val charging: Boolean,
    val batteryTempC: Float,
    val batteryDrainPerHr: Float?,
    val appRamMb: Float,
    val sysRamUsedGb: Float,
    val sysRamTotalGb: Float,
    val sysRamUsedPct: Float,
    val screenLocked: Boolean
)

/**
 * Pure JVM estimator for real non-charging battery drain (`%/hr`).
 * Uses [MonotonicClock] so wall-clock/NTP jumps never corrupt measurements.
 */
class BatteryDrainEstimator(
    private val clock: MonotonicClock = SystemMonotonicClock,
    private val minWindowMs: Long = MIN_MEASUREMENT_WINDOW_MS
) {
    companion object {
        const val MIN_MEASUREMENT_WINDOW_MS: Long = 120_000L // 2 minutes
    }

    private var anchorBatteryPct: Int? = null
    private var anchorElapsedMs: Long = 0L

    @Synchronized
    fun recordSample(batteryPct: Int, charging: Boolean): Float? {
        val clampedPct = batteryPct.coerceIn(0, 100)
        val nowMs = clock.elapsedRealtimeMs()

        if (charging) {
            anchorBatteryPct = null
            anchorElapsedMs = 0L
            return null
        }

        val currentAnchor = anchorBatteryPct
        if (currentAnchor == null || clampedPct > currentAnchor) {
            anchorBatteryPct = clampedPct
            anchorElapsedMs = nowMs
            return null
        }

        val elapsedMs = nowMs - anchorElapsedMs
        if (elapsedMs < minWindowMs) {
            return null
        }

        val droppedPct = (currentAnchor - clampedPct).coerceAtLeast(0)
        val rawRate = (droppedPct.toFloat() * 3_600_000f) / elapsedMs.toFloat()
        return ((rawRate * 10f).roundToInt() / 10f).coerceAtLeast(0f)
    }

    @Synchronized
    fun reset() {
        anchorBatteryPct = null
        anchorElapsedMs = 0L
    }
}

/**
 * Reads REAL device RAM, battery, temperature, lock-screen state, and measured non-charging
 * battery drain rate on Android.
 */
object DeviceTelemetryTracker {

    private val drainEstimator = BatteryDrainEstimator(SystemMonotonicClock)

    private val _snapshot = MutableStateFlow<PhoneTelemetrySnapshot?>(null)
    val snapshot: StateFlow<PhoneTelemetrySnapshot?> = _snapshot.asStateFlow()

    fun sample(context: Context): PhoneTelemetrySnapshot {
        val appContext = context.applicationContext ?: context

        // 1. Real App RAM (PSS in MB)
        val memInfo = Debug.MemoryInfo()
        Debug.getMemoryInfo(memInfo)
        val appRamMb = round1(memInfo.totalPss.coerceAtLeast(0) / 1024f)

        // 2. Real System RAM (ActivityManager.MemoryInfo)
        val am = appContext.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
        val sysMem = ActivityManager.MemoryInfo()
        am?.getMemoryInfo(sysMem)
        val totalBytes = sysMem.totalMem.coerceAtLeast(1L)
        val availBytes = sysMem.availMem.coerceIn(0L, totalBytes)
        val usedBytes = totalBytes - availBytes
        val bytesPerGb = 1024.0 * 1024.0 * 1024.0
        val sysRamTotalGb = round1((totalBytes / bytesPerGb).toFloat())
        val sysRamUsedGb = round1((usedBytes / bytesPerGb).toFloat())
        val sysRamUsedPct = round1(((usedBytes.toDouble() / totalBytes.toDouble()) * 100.0).toFloat())

        // 3. Real Battery %, Charging & Temperature
        val batteryIntent = runCatching {
            appContext.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        }.getOrNull()
        val level = batteryIntent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = batteryIntent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val batteryPct = if (level >= 0 && scale > 0) {
            ((level * 100) / scale).coerceIn(0, 100)
        } else {
            0
        }
        val status = batteryIntent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val plugged = batteryIntent?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0
        val charging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
            status == BatteryManager.BATTERY_STATUS_FULL ||
            plugged > 0
        val tempTenths = batteryIntent?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0
        val batteryTempC = round1(tempTenths / 10f)

        // 4. Real Lock-Screen / Interactive State
        val km = appContext.getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager
        val pm = appContext.getSystemService(Context.POWER_SERVICE) as? PowerManager
        val screenLocked = (km?.isKeyguardLocked == true) || (pm?.isInteractive == false)

        // 5. Real Measured Non-Charging Battery Drain (%/hr)
        val drainPerHr = drainEstimator.recordSample(batteryPct = batteryPct, charging = charging)

        val result = PhoneTelemetrySnapshot(
            batteryPct = batteryPct,
            charging = charging,
            batteryTempC = batteryTempC,
            batteryDrainPerHr = drainPerHr,
            appRamMb = appRamMb,
            sysRamUsedGb = sysRamUsedGb,
            sysRamTotalGb = sysRamTotalGb,
            sysRamUsedPct = sysRamUsedPct,
            screenLocked = screenLocked
        )
        _snapshot.value = result
        return result
    }

    private fun round1(value: Float): Float = (value * 10f).roundToInt() / 10f
}
