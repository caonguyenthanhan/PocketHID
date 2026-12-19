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

    @Test
    fun `multi-block continuous nextStepIndex preserves smooth boundary SNR across 100ms chunks`() {
        val blockSamples = 1600 // 100 ms at 16 kHz
        val blockCount = 5
        val totalSamples = blockSamples * blockCount
        val pcm = ShortArray(totalSamples) { i ->
            (18000.0 * sin(2.0 * PI * 520.0 * i / 16000.0)).roundToInt().toShort()
        }

        // Encode continuously by carrying nextStepIndex across block boundaries
        val continuousDecoded = ShortArray(totalSamples)
        var stepIdx = 0
        val carriedStepIndices = mutableListOf<Int>()
        for (b in 0 until blockCount) {
            val offset = b * blockSamples
            val slice = pcm.copyOfRange(offset, offset + blockSamples)
            val encoded = ImaAdpcmCodec.encodeBlock(slice, initialStepIndex = stepIdx)
            assertEquals(stepIdx, encoded.stepIndex)
            stepIdx = encoded.nextStepIndex
            carriedStepIndices.add(stepIdx)
            val dec = ImaAdpcmCodec.decodeBlock(
                data = encoded.data,
                predictor = encoded.predictor,
                stepIndex = encoded.stepIndex,
                sampleCount = encoded.samples
            )
            dec.copyInto(continuousDecoded, destinationOffset = offset)
        }
        assertTrue(
            "Expected active speech/sine signal to adapt stepIndex > 0 across blocks, got $carriedStepIndices",
            carriedStepIndices.all { it > 0 }
        )

        // Compare boundary window SNR (first 24 samples after each 100 ms boundary) against resetting stepIndex = 0
        val resetDecoded = ShortArray(totalSamples)
        for (b in 0 until blockCount) {
            val offset = b * blockSamples
            val slice = pcm.copyOfRange(offset, offset + blockSamples)
            val encoded = ImaAdpcmCodec.encodeBlock(slice, initialStepIndex = 0)
            val dec = ImaAdpcmCodec.decodeBlock(
                data = encoded.data,
                predictor = encoded.predictor,
                stepIndex = encoded.stepIndex,
                sampleCount = encoded.samples
            )
            dec.copyInto(resetDecoded, destinationOffset = offset)
        }

        var boundarySigPow = 0.0
        var continuousBoundaryErrPow = 0.0
        var resetBoundaryErrPow = 0.0
        for (b in 1 until blockCount) {
            val boundary = b * blockSamples
            for (k in 0 until 24) {
                val idx = boundary + k
                val s = pcm[idx].toDouble() / 32768.0
                val dc = continuousDecoded[idx].toDouble() / 32768.0
                val dr = resetDecoded[idx].toDouble() / 32768.0
                boundarySigPow += s * s
                continuousBoundaryErrPow += (s - dc) * (s - dc)
                resetBoundaryErrPow += (s - dr) * (s - dr)
            }
        }

        val continuousBoundarySnrDb = 10.0 * log10(boundarySigPow / maxOf(continuousBoundaryErrPow, 1e-12))
        val resetBoundarySnrDb = 10.0 * log10(boundarySigPow / maxOf(resetBoundaryErrPow, 1e-12))
        assertTrue(
            "Expected continuous boundary SNR > 25 dB, got $continuousBoundarySnrDb dB",
            continuousBoundarySnrDb > 25.0
        )
        assertTrue(
            "Expected continuous boundary SNR ($continuousBoundarySnrDb dB) to outperform stepIndex=0 reset ($resetBoundarySnrDb dB) by > 10 dB",
            continuousBoundarySnrDb > resetBoundarySnrDb + 10.0
        )
    }
}
