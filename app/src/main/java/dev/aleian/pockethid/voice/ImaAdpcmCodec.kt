package dev.aleian.pockethid.voice

/**
 * Pure JVM Intel/DVI IMA-ADPCM 4-bit audio codec (4:1 compression vs 16-bit PCM).
 *
 * Block wire format (matches PocketHID Desktop Companion 100%):
 * - First PCM16 sample is emitted verbatim as [EncodedBlock.predictor] with [EncodedBlock.stepIndex] (`0..88`).
 * - Remaining `samples - 1` 4-bit nibbles are packed 2 per byte, LOW nibble first, HIGH nibble second:
 *   `byte = (n0 and 0x0F) or ((n1 and 0x0F) shl 4)`.
 */
object ImaAdpcmCodec {

    val INDEX_TABLE: IntArray = intArrayOf(
        -1, -1, -1, -1, 2, 4, 6, 8,
        -1, -1, -1, -1, 2, 4, 6, 8
    )

    val STEP_TABLE: IntArray = intArrayOf(
        7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
        19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
        50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
        130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
        337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
        876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
        2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
        15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
    )

    data class EncodedBlock(
        val data: ByteArray,
        val predictor: Int,
        val stepIndex: Int,
        val samples: Int,
        val nextStepIndex: Int
    ) {
        override fun equals(other: Any?): Boolean {
            if (this === other) return true
            if (other !is EncodedBlock) return false
            return data.contentEquals(other.data) &&
                predictor == other.predictor &&
                stepIndex == other.stepIndex &&
                samples == other.samples &&
                nextStepIndex == other.nextStepIndex
        }

        override fun hashCode(): Int {
            var result = data.contentHashCode()
            result = 31 * result + predictor
            result = 31 * result + stepIndex
            result = 31 * result + samples
            result = 31 * result + nextStepIndex
            return result
        }
    }

    /**
     * Encodes a block of signed 16-bit PCM mono samples into IMA-ADPCM 4-bit nibbles.
     */
    fun encodeBlock(samples: ShortArray, initialStepIndex: Int = 0): EncodedBlock {
        val startStepIndex = initialStepIndex.coerceIn(0, STEP_TABLE.lastIndex)
        if (samples.isEmpty()) {
            return EncodedBlock(
                data = ByteArray(0),
                predictor = 0,
                stepIndex = startStepIndex,
                samples = 0,
                nextStepIndex = startStepIndex
            )
        }

        val startPredictor = samples[0].toInt()
        var predictor = startPredictor
        var stepIndex = startStepIndex

        val nibbleCount = samples.size - 1
        val out = ByteArray((nibbleCount + 1) / 2)

        for (i in 1 until samples.size) {
            val sample = samples[i].toInt()
            val step = STEP_TABLE[stepIndex]
            var diff = sample - predictor
            var nibble = 0
            if (diff < 0) {
                nibble = 8
                diff = -diff
            }

            var vpdiff = step shr 3
            if (diff >= step) {
                nibble = nibble or 4
                diff -= step
                vpdiff += step
            }
            val halfStep = step shr 1
            if (diff >= halfStep) {
                nibble = nibble or 2
                diff -= halfStep
                vpdiff += halfStep
            }
            val quarterStep = step shr 2
            if (diff >= quarterStep) {
                nibble = nibble or 1
                vpdiff += quarterStep
            }

            predictor = if ((nibble and 8) != 0) {
                predictor - vpdiff
            } else {
                predictor + vpdiff
            }.coerceIn(-32768, 32767)

            stepIndex = (stepIndex + INDEX_TABLE[nibble]).coerceIn(0, STEP_TABLE.lastIndex)

            val nibbleIdx = i - 1
            val byteIdx = nibbleIdx ushr 1
            if ((nibbleIdx and 1) == 0) {
                out[byteIdx] = (nibble and 0x0F).toByte()
            } else {
                out[byteIdx] = ((out[byteIdx].toInt() and 0x0F) or ((nibble and 0x0F) shl 4)).toByte()
            }
        }

        return EncodedBlock(
            data = out,
            predictor = startPredictor,
            stepIndex = startStepIndex,
            samples = samples.size,
            nextStepIndex = stepIndex
        )
    }

    /**
     * Decodes a packed IMA-ADPCM 4-bit block back into signed 16-bit PCM mono samples.
     */
    fun decodeBlock(
        data: ByteArray,
        predictor: Int,
        stepIndex: Int,
        sampleCount: Int
    ): ShortArray {
        if (sampleCount <= 0) return ShortArray(0)

        val out = ShortArray(sampleCount)
        var pred = predictor.coerceIn(-32768, 32767)
        var sIdx = stepIndex.coerceIn(0, STEP_TABLE.lastIndex)
        out[0] = pred.toShort()

        val maxNibbles = minOf(sampleCount - 1, data.size * 2)
        for (nibbleIdx in 0 until maxNibbles) {
            val packedByte = data[nibbleIdx ushr 1].toInt() and 0xFF
            val nibble = if ((nibbleIdx and 1) == 0) {
                packedByte and 0x0F
            } else {
                (packedByte ushr 4) and 0x0F
            }

            val step = STEP_TABLE[sIdx]
            var vpdiff = step shr 3
            if ((nibble and 4) != 0) vpdiff += step
            if ((nibble and 2) != 0) vpdiff += step shr 1
            if ((nibble and 1) != 0) vpdiff += step shr 2

            pred = if ((nibble and 8) != 0) {
                pred - vpdiff
            } else {
                pred + vpdiff
            }.coerceIn(-32768, 32767)

            sIdx = (sIdx + INDEX_TABLE[nibble]).coerceIn(0, STEP_TABLE.lastIndex)
            out[nibbleIdx + 1] = pred.toShort()
        }

        return out
    }
}
