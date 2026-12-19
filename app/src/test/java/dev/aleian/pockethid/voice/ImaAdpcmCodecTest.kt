package dev.aleian.pockethid.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.log10
import kotlin.math.roundToInt
import kotlin.math.sin

class ImaAdpcmCodecTest {

    @Test
    fun `encode and decode 100ms 16kHz sine block preserves audio with high SNR and 4-to-1 ratio`() {
        val sampleCount = 1600
        val pcm = ShortArray(sampleCount) { i ->
            (14000.0 * sin(2.0 * PI * 440.0 * i / 16000.0)).roundToInt().toShort()
        }

        val block = ImaAdpcmCodec.encodeBlock(pcm, initialStepIndex = 0)
        assertEquals(sampleCount, block.samples)
        assertEquals(pcm[0].toInt(), block.predictor)
        assertEquals(0, block.stepIndex)
        assertEquals((sampleCount - 1 + 1) / 2, block.data.size)

        val decoded = ImaAdpcmCodec.decodeBlock(
            data = block.data,
            predictor = block.predictor,
            stepIndex = block.stepIndex,
            sampleCount = block.samples
        )
        assertEquals(sampleCount, decoded.size)
        assertEquals(pcm[0], decoded[0])

        var sigPow = 0.0
        var errPow = 0.0
        for (i in 32 until sampleCount) {
            val s = pcm[i].toDouble() / 32768.0
            val d = decoded[i].toDouble() / 32768.0
            sigPow += s * s
            errPow += (s - d) * (s - d)
        }
        val snrDb = 10.0 * log10(sigPow / maxOf(errPow, 1e-12))
        assertTrue("Expected steady-state IMA-ADPCM SNR > 28 dB, got $snrDb dB", snrDb > 28.0)
    }

    @Test
    fun `empty and single-sample blocks encode and decode safely`() {
        val empty = ImaAdpcmCodec.encodeBlock(ShortArray(0))
        assertEquals(0, empty.samples)
        assertEquals(0, empty.data.size)
        assertEquals(0, ImaAdpcmCodec.decodeBlock(empty.data, empty.predictor, empty.stepIndex, 0).size)

        val single = ImaAdpcmCodec.encodeBlock(shortArrayOf(1234))
        assertEquals(1, single.samples)
        assertEquals(1234, single.predictor)
        val decSingle = ImaAdpcmCodec.decodeBlock(single.data, single.predictor, single.stepIndex, 1)
        assertEquals(1, decSingle.size)
        assertEquals(1234.toShort(), decSingle[0])
    }
}
