package dev.aleian.pockethid.audio

import android.content.Context
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

object AudioFeedbackManager {
    @Volatile
    private var controller: IAudioFeedbackController? = null

    @Volatile
    private var dispatcher: CoroutineDispatcher = Dispatchers.IO

    @Volatile
    private var scope: CoroutineScope = CoroutineScope(dispatcher + SupervisorJob())

    fun init(context: Context) {
        if (controller == null) {
            controller = AudioFeedbackController(context.applicationContext)
        }
    }

    fun play(event: AudioEvent) {
        scope.launch {
            controller?.play(event)
        }
    }

    // For tests
    fun setController(newController: IAudioFeedbackController) {
        controller = newController
    }

    fun setDispatcher(newDispatcher: CoroutineDispatcher) {
        dispatcher = newDispatcher
        scope.cancel()
        scope = CoroutineScope(newDispatcher + SupervisorJob())
    }

    fun resetDispatcher() {
        setDispatcher(Dispatchers.IO)
    }

    fun resetControllerForTest() {
        controller = null
    }
}
