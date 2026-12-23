package dev.aleian.pockethid.voice

import java.io.File

/**
 * Contract & on-demand model metadata for offline Vietnamese STT via `sherpa-onnx`
 * (`sherpa-onnx-zipformer-vi-30M-int8-2026-02-09`).
 *
 * Keeping the ~30MB quantized model downloaded on demand preserves a lean APK
 * while enabling fully offline recognition once installed. When the model files
 * or native runtime are unavailable, callers fall back seamlessly to Android
 * [SpeechRecognizer] or Tier-2 lock-screen PCM streaming.
 */
object SherpaOnnxVoiceEngine {
    const val MODEL_DIR_NAME: String = "sherpa-onnx-zipformer-vi-30M-int8-2026-02-09"
    const val MODEL_ARCHIVE_URL: String =
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/" +
            "$MODEL_DIR_NAME.tar.bz2"

    val REQUIRED_FILES: List<String> = listOf(
        "encoder.int8.onnx",
        "decoder.onnx",
        "joiner.int8.onnx",
        "tokens.txt"
    )

    enum class EngineAvailability {
        READY,
        MODEL_MISSING,
        RUNTIME_MISSING
    }

    /**
     * Resolve the local model directory under the app's private files storage.
     */
    fun resolveModelDir(appFilesDir: File): File =
        File(File(appFilesDir, "models"), MODEL_DIR_NAME)

    /**
     * Returns `true` only when every required ONNX artifact is present and non-empty.
     */
    fun isModelReady(modelDir: File): Boolean {
        if (!modelDir.isDirectory) return false
        return REQUIRED_FILES.all { fileName ->
            val file = File(modelDir, fileName)
            file.isFile && file.length() > 0L
        }
    }

    /**
     * Check whether the optional `sherpa-onnx` JNI runtime class is packaged.
     */
    fun isRuntimePresent(classLoader: ClassLoader = SherpaOnnxVoiceEngine::class.java.classLoader!!): Boolean {
        return try {
            Class.forName("com.k2fsa.sherpa.onnx.OfflineRecognizer", false, classLoader)
            true
        } catch (_: Throwable) {
            false
        }
    }

    /**
     * Determine current offline engine readiness for graceful fallback routing.
     */
    fun checkAvailability(
        modelDir: File,
        runtimePresent: Boolean = isRuntimePresent()
    ): EngineAvailability {
        if (!runtimePresent) return EngineAvailability.RUNTIME_MISSING
        return if (isModelReady(modelDir)) {
            EngineAvailability.READY
        } else {
            EngineAvailability.MODEL_MISSING
        }
    }
}
