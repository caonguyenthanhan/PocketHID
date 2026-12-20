package dev.aleian.pockethid.voice

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

enum class VoiceState {
    IDLE,
    LISTENING,
    PROCESSING,
    RESULT,
    ERROR,
    UNAVAILABLE
}

class VoiceInputController(
    private val platform: IVoicePlatform
) : RecognitionListener {

    private val _state = MutableStateFlow(VoiceState.IDLE)
    val state: StateFlow<VoiceState> = _state.asStateFlow()

    private val _transcript = MutableStateFlow("")
    val transcript: StateFlow<String> = _transcript.asStateFlow()

    private val _partialTranscript = MutableStateFlow("")
    val partialTranscript: StateFlow<String> = _partialTranscript.asStateFlow()

    private val _lastHypotheses = MutableStateFlow<List<String>>(emptyList())
    val lastHypotheses: StateFlow<List<String>> = _lastHypotheses.asStateFlow()

    private var speechRecognizer: ISpeechRecognizer? = null
    private var finishingForCommit: Boolean = false
    private var _lastErrorCode: Int? = null

    val isFinishingForCommit: Boolean
        get() = finishingForCommit

    val lastErrorCode: Int?
        get() = _lastErrorCode

    init {
        initializeRecognizer()
    }

    private fun initializeRecognizer() {
        if (!platform.isRecognitionAvailable()) {
            _state.value = VoiceState.UNAVAILABLE
        } else {
            speechRecognizer = platform.createRecognizer()
            speechRecognizer?.setRecognitionListener(this)
        }
    }

    fun startListening(languageCode: String = "en-US", silenceTimeoutMs: Long = 1500L) {
        if (_state.value == VoiceState.UNAVAILABLE) return
        
        if (!platform.checkAudioPermission()) {
            finishingForCommit = false
            _lastErrorCode = SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS
            _state.value = VoiceState.ERROR
            return
        }

        finishingForCommit = false
        _lastErrorCode = null
        _transcript.value = ""
        _partialTranscript.value = ""
        _lastHypotheses.value = emptyList()
        _state.value = VoiceState.LISTENING

        try {
            speechRecognizer?.let { platform.startListening(it, languageCode, silenceTimeoutMs, preferOffline = false) }
        } catch (e: Exception) {
            finishingForCommit = false
            _state.value = VoiceState.ERROR
        }
    }

    /**
     * Signals the recognizer to finish capturing and commit the spoken utterance
     * instead of discarding it. Pairs with [commitPendingPartialIfNeeded] for rescue
     * if Android STT errors or stalls after `stopListening()`.
     */
    fun finishListening() {
        if (_state.value == VoiceState.UNAVAILABLE) return
        if (_state.value != VoiceState.LISTENING && _state.value != VoiceState.PROCESSING) return

        finishingForCommit = true
        _state.value = VoiceState.PROCESSING
        try {
            speechRecognizer?.stopListening()
        } catch (_: Exception) {
            if (!commitPendingPartialIfNeeded()) {
                finishingForCommit = false
                _state.value = VoiceState.IDLE
            }
        }
    }

    /**
     * Rescues the last non-blank partial transcript and emits [VoiceState.RESULT]
     * when Android STT fails or times out after [finishListening].
     *
     * @return `true` if a pending partial transcript was committed as [VoiceState.RESULT].
     */
    fun commitPendingPartialIfNeeded(): Boolean {
        if (_state.value == VoiceState.UNAVAILABLE) return false
        if (_state.value == VoiceState.RESULT) {
            finishingForCommit = false
            return false
        }
        val rescued = _partialTranscript.value.trim()
        if (rescued.isBlank()) return false

        finishingForCommit = false
        _partialTranscript.value = ""
        _transcript.value = rescued
        _state.value = VoiceState.RESULT
        return true
    }

    fun cancel() {
        if (_state.value == VoiceState.UNAVAILABLE) return
        finishingForCommit = false
        _lastErrorCode = null
        speechRecognizer?.cancel()
        _state.value = VoiceState.IDLE
        _transcript.value = ""
        _partialTranscript.value = ""
    }

    fun cleanup() {
        finishingForCommit = false
        _lastErrorCode = null
        speechRecognizer?.destroy()
        speechRecognizer = null
        _state.value = VoiceState.IDLE
        _transcript.value = ""
        _partialTranscript.value = ""
    }

    override fun onReadyForSpeech(params: Bundle?) {}
    override fun onBeginningOfSpeech() {}
    override fun onRmsChanged(rmsdB: Float) {}
    override fun onBufferReceived(buffer: ByteArray?) {}

    override fun onEndOfSpeech() {
        if (_state.value == VoiceState.LISTENING) {
            _state.value = VoiceState.PROCESSING
        }
    }

    override fun onError(error: Int) {
        if (_state.value == VoiceState.UNAVAILABLE) return

        // Rescue last partial transcript if user explicitly chose Finish & Commit
        if (finishingForCommit && commitPendingPartialIfNeeded()) {
            _lastErrorCode = null
            return
        }

        finishingForCommit = false
        _lastErrorCode = error
        _partialTranscript.value = ""

        // Handle common cancellation or no-match errors gracefully
        if (error == SpeechRecognizer.ERROR_CLIENT || error == SpeechRecognizer.ERROR_NO_MATCH) {
            _state.value = VoiceState.IDLE
        } else {
            _state.value = VoiceState.ERROR
        }
    }

    override fun onResults(results: Bundle?) {
        if (_state.value == VoiceState.UNAVAILABLE) return

        val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
            ?.map { it.trim() }
            ?.filter { it.isNotEmpty() }
            ?.distinct()
            ?.take(3)
            .orEmpty()
        _lastHypotheses.value = matches
        val text = matches.firstOrNull() ?: ""
        
        processResultText(text)
    }

    fun processResultText(text: String) {
        if (_state.value == VoiceState.UNAVAILABLE) return
        val wasFinishing = finishingForCommit
        val pendingPartial = _partialTranscript.value.trim()
        finishingForCommit = false
        _lastErrorCode = null
        _partialTranscript.value = ""

        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            if (wasFinishing && pendingPartial.isNotEmpty()) {
                _transcript.value = pendingPartial
                _state.value = VoiceState.RESULT
            } else {
                _state.value = VoiceState.ERROR
            }
        } else {
            _transcript.value = trimmed
            _state.value = VoiceState.RESULT
        }
    }

    fun processPartialText(text: String) {
        if (_state.value == VoiceState.UNAVAILABLE) return
        val normalized = text.trim()
        _partialTranscript.value = normalized
        _transcript.value = normalized
    }

    override fun onPartialResults(partialResults: Bundle?) {
        val matches = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
        val text = matches?.firstOrNull() ?: ""
        processPartialText(text)
    }

    override fun onEvent(eventType: Int, params: Bundle?) {}
}
