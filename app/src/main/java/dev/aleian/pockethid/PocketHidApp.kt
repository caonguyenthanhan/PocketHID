package dev.aleian.pockethid

import android.app.Application
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.stats.UsageStatsStore

class PocketHidApp : Application() {
    override fun onCreate() {
        super.onCreate()
        SettingsRepository.init(this)
        UsageStatsStore.init(this)
        dev.aleian.pockethid.audio.AudioFeedbackManager.init(this)
        dev.aleian.pockethid.haptic.HapticFeedbackManager.init(this)
    }
}
