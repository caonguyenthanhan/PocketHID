package dev.aleian.pockethid.mapping

import dev.aleian.pockethid.action.ActionDispatcher
import dev.aleian.pockethid.action.ActionExecutionPlan
import dev.aleian.pockethid.transport.InputTransport
import kotlinx.coroutines.delay

object TextInjector {
    /**
     * Normalizes a voice dictation transcript, optionally converts inline spoken Vietnamese
     * punctuation/newline commands, and appends a trailing space so consecutive dictated
     * phrases never stick together when injected via HID.
     */
    fun formatDictationText(
        rawText: String,
        appendTrailingSpace: Boolean = true,
        applyInlinePunctuation: Boolean = true
    ): String {
        if (rawText.isBlank()) return ""
        val processed = if (applyInlinePunctuation) {
            VoicePunctuationFormatter.format(rawText)
        } else {
            rawText.trim()
        }
        if (processed.isEmpty()) return ""
        if (!appendTrailingSpace) return processed
        return if (processed.last().isWhitespace()) processed else "$processed "
    }

    /**
     * Injects a sequence of characters into the transport using the standard mapping.
     */
    suspend fun injectText(
        text: String,
        transport: InputTransport?,
        pasteDelayMs: Long
    ) {
        if (transport == null) return
        val strokes = TextInputResolver.resolveText(text)
        for (stroke in strokes) {
            ActionDispatcher.execute(
                ActionExecutionPlan.KeyStroke(stroke.keyCode, stroke.modifiers),
                transport
            )
            if (pasteDelayMs > 0) {
                delay(pasteDelayMs)
            }
        }
    }
}
