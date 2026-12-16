package dev.aleian.pockethid.haptic

import android.content.Context
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

object HapticFeedbackManager {
    @Volatile
    private var controller: IHapticFeedbackController? = null

    @Volatile
    private var dispatcher: CoroutineDispatcher = Dispatchers.IO

    @Volatile
    private var scope: CoroutineScope = CoroutineScope(dispatcher + SupervisorJob())

    fun init(context: Context) {
        if (controller == null) {
            controller = HapticFeedbackController(context.applicationContext)
        }
    }

    fun play(event: HapticEvent) {
        scope.launch {
            controller?.play(event)
        }
    }

    // For tests
    fun setController(newController: IHapticFeedbackController) {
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
