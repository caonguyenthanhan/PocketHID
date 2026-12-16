package dev.aleian.pockethid.time

fun interface MonotonicClock {
    fun elapsedRealtimeMs(): Long
}

object SystemMonotonicClock : MonotonicClock {
    override fun elapsedRealtimeMs(): Long {
        return try {
            val rt = android.os.SystemClock.elapsedRealtime()
            if (rt > 0L) rt else System.nanoTime() / 1_000_000L
        } catch (_: Throwable) {
            System.nanoTime() / 1_000_000L
        }
    }
}
