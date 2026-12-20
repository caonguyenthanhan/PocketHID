package dev.aleian.pockethid.voice

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.NoiseSuppressor
import android.util.Base64
import android.util.Log
import androidx.core.content.ContextCompat
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.time.SystemMonotonicClock
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Tier-2 Lock-Screen audio streamer using Android [AudioRecord] + 4:1 [ImaAdpcmCodec]
 * over Bluetooth Classic RFCOMM to PocketHID Desktop Companion's offline PhoWhisper/Whisper STT.
 *
 * Works reliably even when the phone screen is locked or turned off and Android/Google
 * `SpeechRecognizer` is restricted by keyguard or OEM power policies.
 */
class LockScreenAudioStreamer(
    private val context: Context,
    private val scope: CoroutineScope
) {
    companion object {
        private const val TAG = "LockScreenAudioStreamer"
        const val SAMPLE_RATE_HZ: Int = 16_000
        const val CHUNK_SAMPLES: Int = 1_600 // 100 ms per chunk -> ~800 B ADPCM (~8 KB/s)
        const val MAX_STREAM_SECONDS: Long = 120L
    }

    private val streaming = AtomicBoolean(false)
    private var captureJob: Job? = null

    @Volatile
    private var audioRecord: AudioRecord? = null

    @Volatile
    private var activeNoiseSuppressor: NoiseSuppressor? = null

    @Volatile
    private var startElapsedMs: Long = 0L

    @Volatile
    private var activeSessionId: String = ""

    val isStreaming: Boolean
        get() = streaming.get()

    fun hasMicPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    @SuppressLint("MissingPermission")
    suspend fun start(
        language: String = "vi",
        mode: String = "dictation",
        sessionId: String = "",
        onAutoStopped: (suspend (Long) -> Unit)? = null,
        onMicBusy: (suspend (String) -> Unit)? = null
    ): Boolean {
        if (!hasMicPermission()) return false
        if (!BluetoothVoiceBridge.isConnected) return false
        val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
        val preflightBusyReason = audioManager?.let {
            runCatching {
                MicBusyPolicy.detectCallOrMuteReason(it.mode, it.isMicrophoneMute)
            }.getOrNull()
        }
        if (preflightBusyReason != null) {
            Log.w(TAG, "Phone mic busy ($preflightBusyReason); skipping AudioRecord and audio_start")
            onMicBusy?.invoke(preflightBusyReason)
            return false
        }
        if (!streaming.compareAndSet(false, true)) return true

        val minBufBytes = AudioRecord.getMinBufferSize(
            SAMPLE_RATE_HZ,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        )
        if (minBufBytes <= 0) {
            streaming.set(false)
            return false
        }

        val bufferBytes = maxOf(minBufBytes * 2, CHUNK_SAMPLES * 2 * 4)
        val recorder = createRecorder(bufferBytes)
        if (recorder == null) {
            streaming.set(false)
            return false
        }

        val sid = sessionId.trim().ifBlank { VoiceSessionId.next("aud") }
        val startedOnPc = BluetoothVoiceBridge.sendAudioStart(
            sampleRate = SAMPLE_RATE_HZ,
            language = language,
            mode = mode,
            sessionId = sid
        )
        if (!startedOnPc) {
            runCatching { recorder.release() }
            streaming.set(false)
            return false
        }

        activeSessionId = sid
        audioRecord = recorder
        startElapsedMs = SystemMonotonicClock.elapsedRealtimeMs()

        var noiseSuppressor: NoiseSuppressor? = null
        try {
            if (NoiseSuppressor.isAvailable()) {
                noiseSuppressor = NoiseSuppressor.create(recorder.audioSessionId)?.apply {
                    enabled = true
                }
            }
        } catch (e: Throwable) {
            Log.w(TAG, "Optional hardware NoiseSuppressor unavailable: ${e.message}")
            runCatching { noiseSuppressor?.release() }
            noiseSuppressor = null
        }
        activeNoiseSuppressor = noiseSuppressor

        try {
            recorder.startRecording()
        } catch (e: Exception) {
            Log.e(TAG, "AudioRecord.startRecording failed", e)
            runCatching { noiseSuppressor?.release() }
            if (activeNoiseSuppressor === noiseSuppressor) {
                activeNoiseSuppressor = null
            }
            runCatching { recorder.release() }
            audioRecord = null
            activeSessionId = ""
            streaming.set(false)
            BluetoothVoiceBridge.sendAudioEnd(commit = false, sessionId = sid)
            return false
        }

        captureJob = scope.launch(Dispatchers.IO) {
            val pcmChunk = ShortArray(CHUNK_SAMPLES)
            val silenceTracker = MicBusyPolicy.SilenceStreakTracker()
            var seq = 0
            var adpcmStepIndex = 0
            var reachedMaxDuration = false
            var micBusyReason: String? = null
            try {
                while (isActive && streaming.get()) {
                    var filled = 0
                    while (filled < CHUNK_SAMPLES && isActive && streaming.get()) {
                        val read = recorder.read(pcmChunk, filled, CHUNK_SAMPLES - filled)
                        if (read < 0) {
                            Log.w(TAG, "AudioRecord.read returned error code $read")
                            break
                        }
                        if (read == 0) continue
                        filled += read
                    }

                    if (filled > 0) {
                        if (silenceTracker.observe(pcmChunk, filled)) {
                            Log.w(
                                TAG,
                                "Detected ${silenceTracker.maxSilentChunks} consecutive silent PCM chunks; aborting stream as ${MicBusyPolicy.REASON_SILENCED_BY_OS}"
                            )
                            if (streaming.compareAndSet(true, false)) {
                                micBusyReason = MicBusyPolicy.REASON_SILENCED_BY_OS
                            }
                            break
                        }
                        val slice = if (filled == CHUNK_SAMPLES) pcmChunk else pcmChunk.copyOf(filled)
                        val encoded = ImaAdpcmCodec.encodeBlock(slice, initialStepIndex = adpcmStepIndex)
                        adpcmStepIndex = encoded.nextStepIndex
                        val b64 = Base64.encodeToString(encoded.data, Base64.NO_WRAP)
                        val sent = BluetoothVoiceBridge.sendAudioChunk(
                            seq = seq++,
                            dataBase64 = b64,
                            predictor = encoded.predictor,
                            stepIndex = encoded.stepIndex,
                            samples = encoded.samples
                        )
                        if (!sent) {
                            Log.w(TAG, "BT RFCOMM sendAudioChunk failed; aborting stream")
                            streaming.set(false)
                            break
                        }
                    }

                    val elapsedSec = (SystemMonotonicClock.elapsedRealtimeMs() - startElapsedMs) / 1000L
                    if (elapsedSec >= MAX_STREAM_SECONDS) {
                        reachedMaxDuration = true
                        streaming.set(false)
                        break
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Error in lock-screen audio capture loop", e)
            } finally {
                runCatching { noiseSuppressor?.release() }
                if (activeNoiseSuppressor === noiseSuppressor) {
                    activeNoiseSuppressor = null
                }
                releaseRecorder(recorder)
                val busy = micBusyReason
                if (busy != null) {
                    withContext(NonCancellable) {
                        BluetoothVoiceBridge.sendAudioEnd(commit = false, sessionId = sid)
                        onMicBusy?.invoke(busy)
                    }
                } else if (reachedMaxDuration) {
                    val durSec = computeDurationSeconds()
                    BluetoothVoiceBridge.sendAudioEnd(commit = true, sessionId = sid)
                    onAutoStopped?.invoke(durSec)
                }
            }
        }

        return true
    }

    /**
     * Stops streaming and sends `audio_end(commit)` to Desktop Companion.
     * Returns elapsed recording duration in seconds.
     */
    suspend fun stop(commit: Boolean): Long {
        val wasStreaming = streaming.getAndSet(false)
        val sid = activeSessionId
        activeSessionId = ""
        val job = captureJob
        captureJob = null
        val rec = audioRecord
        if (rec != null) {
            runCatching { rec.stop() }
        }
        job?.cancel()
        withContext(Dispatchers.IO) {
            runCatching { job?.join() }
            val ns = activeNoiseSuppressor
            if (ns != null) {
                runCatching { ns.release() }
                if (activeNoiseSuppressor === ns) {
                    activeNoiseSuppressor = null
                }
            }
            if (rec != null) {
                releaseRecorder(rec)
            }
        }
        val durationSec = computeDurationSeconds()
        if (wasStreaming) {
            BluetoothVoiceBridge.sendAudioEnd(commit = commit, sessionId = sid)
        }
        return durationSec
    }

    private fun computeDurationSeconds(): Long {
        val start = startElapsedMs
        if (start <= 0L) return 0L
        return ((SystemMonotonicClock.elapsedRealtimeMs() - start) / 1000L).coerceAtLeast(0L)
    }

    @SuppressLint("MissingPermission")
    private fun createRecorder(bufferBytes: Int): AudioRecord? {
        val sources = intArrayOf(
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            MediaRecorder.AudioSource.MIC
        )
        for (source in sources) {
            val candidate = runCatching {
                AudioRecord(
                    source,
                    SAMPLE_RATE_HZ,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufferBytes
                )
            }.getOrNull()
            if (candidate != null && candidate.state == AudioRecord.STATE_INITIALIZED) {
                return candidate
            }
            runCatching { candidate?.release() }
        }
        return null
    }

    private fun releaseRecorder(recorder: AudioRecord) {
        runCatching {
            if (recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING) {
                recorder.stop()
            }
        }
        runCatching { recorder.release() }
        if (audioRecord === recorder) {
            audioRecord = null
        }
    }
}
