package dev.aleian.pockethid.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class SherpaOnnxVoiceEngineTest {

    @Test
    fun `resolveModelDir points inside private models directory`() {
        val base = Files.createTempDirectory("phid-sherpa-").toFile()
        try {
            val resolved = SherpaOnnxVoiceEngine.resolveModelDir(base)
            assertEquals(
                File(File(base, "models"), SherpaOnnxVoiceEngine.MODEL_DIR_NAME).absolutePath,
                resolved.absolutePath
            )
        } finally {
            base.deleteRecursively()
        }
    }

    @Test
    fun `isModelReady requires all quantized transducer files to exist and be non-empty`() {
        val dir = Files.createTempDirectory("phid-model-").toFile()
        try {
            assertFalse(SherpaOnnxVoiceEngine.isModelReady(dir))
            SherpaOnnxVoiceEngine.REQUIRED_FILES.dropLast(1).forEach { name ->
                File(dir, name).writeBytes(byteArrayOf(1, 2, 3))
            }
            assertFalse(SherpaOnnxVoiceEngine.isModelReady(dir))

            // Empty last file should still fail readiness check.
            val last = File(dir, SherpaOnnxVoiceEngine.REQUIRED_FILES.last())
            last.writeBytes(byteArrayOf())
            assertFalse(SherpaOnnxVoiceEngine.isModelReady(dir))

            last.writeBytes(byteArrayOf(42))
            assertTrue(SherpaOnnxVoiceEngine.isModelReady(dir))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun `checkAvailability distinguishes runtime missing model missing and ready`() {
        val dir = Files.createTempDirectory("phid-avail-").toFile()
        try {
            assertEquals(
                SherpaOnnxVoiceEngine.EngineAvailability.RUNTIME_MISSING,
                SherpaOnnxVoiceEngine.checkAvailability(dir, runtimePresent = false)
            )
            assertEquals(
                SherpaOnnxVoiceEngine.EngineAvailability.MODEL_MISSING,
                SherpaOnnxVoiceEngine.checkAvailability(dir, runtimePresent = true)
            )
            SherpaOnnxVoiceEngine.REQUIRED_FILES.forEach { name ->
                File(dir, name).writeBytes(byteArrayOf(7))
            }
            assertEquals(
                SherpaOnnxVoiceEngine.EngineAvailability.READY,
                SherpaOnnxVoiceEngine.checkAvailability(dir, runtimePresent = true)
            )
        } finally {
            dir.deleteRecursively()
        }
    }
}
