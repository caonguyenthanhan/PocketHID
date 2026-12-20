package dev.aleian.pockethid.voice

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.SpeechRecognizer

interface ISpeechRecognizer {
    fun setRecognitionListener(listener: RecognitionListener)
    fun stopListening()
    fun cancel()
    fun destroy()
}

class AndroidSpeechRecognizer(val recognizer: SpeechRecognizer) : ISpeechRecognizer {
    override fun setRecognitionListener(listener: RecognitionListener) {
        recognizer.setRecognitionListener(listener)
    }
    override fun stopListening() {
        recognizer.stopListening()
    }
    override fun cancel() {
        recognizer.cancel()
    }
    override fun destroy() {
        recognizer.destroy()
    }
}

interface IVoicePlatform {
    fun isRecognitionAvailable(): Boolean
    fun createRecognizer(): ISpeechRecognizer?
    fun checkAudioPermission(): Boolean
    fun startListening(
        recognizer: ISpeechRecognizer,
        languageCode: String,
        silenceTimeoutMs: Long = 1500L,
        preferOffline: Boolean = false
    )
}

class AndroidVoicePlatform(private val context: Context) : IVoicePlatform {
    override fun isRecognitionAvailable(): Boolean {
        return SpeechRecognizer.isRecognitionAvailable(context)
    }
    override fun createRecognizer(): ISpeechRecognizer? {
        return SpeechRecognizer.createSpeechRecognizer(context)?.let { AndroidSpeechRecognizer(it) }
    }
    override fun checkAudioPermission(): Boolean {
        return androidx.core.content.ContextCompat.checkSelfPermission(context, android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED
    }
    override fun startListening(
        recognizer: ISpeechRecognizer,
        languageCode: String,
        silenceTimeoutMs: Long,
        preferOffline: Boolean
    ) {
        val clampedSilenceMs = silenceTimeoutMs.coerceIn(800L, 10000L)
        val intent = Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, languageCode)
            putExtra("android.speech.extra.LANGUAGE_PREFERENCE", languageCode)
            putExtra("android.speech.extra.ONLY_RETURN_LANGUAGE_PREFERENCE", true)
            putExtra(android.speech.RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            if (preferOffline) {
                putExtra(android.speech.RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            }
            putExtra(
                android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS,
                clampedSilenceMs
            )
            putExtra(
                android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS,
                clampedSilenceMs + 250L
            )
            putExtra(
                android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS,
                1500L
            )
            putExtra(android.speech.RecognizerIntent.EXTRA_MAX_RESULTS, 3)
        }
        if (recognizer as? AndroidSpeechRecognizer != null) {
            recognizer.recognizer.startListening(intent)
        }
    }
}
