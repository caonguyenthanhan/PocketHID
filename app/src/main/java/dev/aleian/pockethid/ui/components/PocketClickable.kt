package dev.aleian.pockethid.ui.components

import androidx.compose.foundation.Indication
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp

/**
 * Reusable accessible clickable modifier for PocketHID.
 * Guarantees explicit [onClickLabel] and [Role] semantics and defaults to enforcing
 * the 48dp minimum touch target size. Dense keybed/matrix controls may opt out via
 * [enforceMinTouchTarget] = false while retaining accessibility semantics.
 */
@Composable
fun Modifier.pocketClickable(
    onClickLabel: String,
    enabled: Boolean = true,
    role: Role = Role.Button,
    enforceMinTouchTarget: Boolean = true,
    interactionSource: MutableInteractionSource? = null,
    indication: Indication? = LocalIndication.current,
    onClick: () -> Unit
): Modifier {
    val resolvedInteractionSource = interactionSource ?: remember { MutableInteractionSource() }
    val sizedModifier = if (enforceMinTouchTarget) {
        this.defaultMinSize(minWidth = 48.dp, minHeight = 48.dp)
    } else {
        this
    }
    return sizedModifier.clickable(
        interactionSource = resolvedInteractionSource,
        indication = indication,
        enabled = enabled,
        onClickLabel = onClickLabel,
        role = role,
        onClick = onClick
    )
}
