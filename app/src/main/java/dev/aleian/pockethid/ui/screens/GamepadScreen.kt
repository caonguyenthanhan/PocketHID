package dev.aleian.pockethid.ui.screens

import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.QueryStats
import androidx.compose.material.icons.filled.RotateRight
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import dev.aleian.pockethid.gamepad.GamepadController
import dev.aleian.pockethid.gamepad.StickResponseCurve
import dev.aleian.pockethid.model.ConnectionState
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.transport.InputTransport
import dev.aleian.pockethid.ui.components.VirtualDpad
import dev.aleian.pockethid.ui.components.VirtualFaceButtons
import dev.aleian.pockethid.ui.components.VirtualShoulderCluster
import dev.aleian.pockethid.ui.components.VirtualSystemButtons
import dev.aleian.pockethid.ui.components.VirtualThumbstick
import dev.aleian.pockethid.ui.theme.CyanAccent
import dev.aleian.pockethid.ui.theme.DarkBg
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurfaceVariant
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.TextSecondary

/**
 * PocketHID Gamepad / Controller Screen.
 * Exposes a standard Bluetooth HID Gamepad (Report ID 4) to the host PC.
 * Optimized for low-latency, two-thumb ergonomic operation with multi-touch.
 */
@Composable
fun GamepadScreen(
    transport: InputTransport?,
    connectionState: ConnectionState = ConnectionState.Disconnected,
    onOpenDiagnostics: () -> Unit = {},
    modifier: Modifier = Modifier
) {
    val configuration = LocalConfiguration.current
    val isLandscape = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
    val settings by SettingsRepository.settings.collectAsState()
    val view = LocalView.current
    val lifecycleOwner = LocalLifecycleOwner.current

    val controller = remember(transport) { GamepadController(transport) }

    // Screen Transition Safety: Clean neutral zero report on dispose
    DisposableEffect(controller) {
        onDispose {
            controller.resetNeutral()
        }
    }

    // Lifecycle Safety: Send neutral report on pause/background/stop
    DisposableEffect(lifecycleOwner, controller) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE || event == Lifecycle.Event.ON_STOP) {
                controller.resetNeutral()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }

    val leftCurve = remember(settings.gamepadLeftCurve) {
        StickResponseCurve.fromString(settings.gamepadLeftCurve)
    }
    val rightCurve = remember(settings.gamepadRightCurve) {
        StickResponseCurve.fromString(settings.gamepadRightCurve)
    }

    if (isLandscape) {
        LandscapeGamepadLayout(
            controller = controller,
            connectionState = connectionState,
            leftDeadzone = settings.gamepadLeftDeadzone,
            leftSensitivity = settings.gamepadLeftSensitivity,
            leftCurve = leftCurve,
            rightDeadzone = settings.gamepadRightDeadzone,
            rightSensitivity = settings.gamepadRightSensitivity,
            rightCurve = rightCurve,
            triggerSensitivity = settings.gamepadTriggerSensitivity,
            invertY = settings.gamepadInvertY,
            onOpenDiagnostics = onOpenDiagnostics,
            modifier = modifier
        )
    } else {
        PortraitGamepadLayout(
            controller = controller,
            settings = settings,
            connectionState = connectionState,
            leftDeadzone = settings.gamepadLeftDeadzone,
            leftSensitivity = settings.gamepadLeftSensitivity,
            leftCurve = leftCurve,
            rightDeadzone = settings.gamepadRightDeadzone,
            rightSensitivity = settings.gamepadRightSensitivity,
            rightCurve = rightCurve,
            triggerSensitivity = settings.gamepadTriggerSensitivity,
            invertY = settings.gamepadInvertY,
            onOpenDiagnostics = onOpenDiagnostics,
            modifier = modifier
        )
    }
}

/**
 * Landscape-first, two-thumb ergonomic Gamepad controller layout.
 */
@Composable
private fun LandscapeGamepadLayout(
    controller: GamepadController,
    connectionState: ConnectionState,
    leftDeadzone: Float,
    leftSensitivity: Float,
    leftCurve: StickResponseCurve,
    rightDeadzone: Float,
    rightSensitivity: Float,
    rightCurve: StickResponseCurve,
    triggerSensitivity: Float,
    invertY: Boolean,
    onOpenDiagnostics: () -> Unit,
    modifier: Modifier = Modifier
) {
    val view = LocalView.current

    BoxWithConstraints(
        modifier = modifier
            .fillMaxSize()
            .background(DarkBg)
    ) {
        val outerHPad = if (maxWidth < 700.dp) 8.dp else 12.dp
        val outerVPad = if (maxHeight < 280.dp) 4.dp else 6.dp
        val innerW = (maxWidth - outerHPad * 2).coerceAtLeast(320.dp)
        val innerH = (maxHeight - outerVPad * 2).coerceAtLeast(140.dp)

        val clusterGap = if (maxWidth < 700.dp) 8.dp else 12.dp
        val centerWidth = if (maxWidth < 700.dp) 96.dp else 116.dp
        val shoulderHeight = if (maxHeight < 280.dp) 30.dp else 34.dp
        val diagBtnSize = shoulderHeight

        val shoulderAvailW = (innerW - diagBtnSize - 8.dp).coerceAtLeast(240.dp)
        val bumperW = ((shoulderAvailW - 40.dp) * 0.16f).coerceIn(52.dp, 76.dp)
        val triggerW = ((shoulderAvailW - 40.dp) * 0.21f).coerceIn(66.dp, 96.dp)

        val wingWidth = ((innerW - centerWidth - clusterGap * 2) / 2f).coerceAtLeast(112.dp)
        val maxControlByWidth = ((wingWidth - clusterGap) / 2f).coerceAtLeast(52.dp)
        val controlsAvailH = (innerH - shoulderHeight - 12.dp).coerceAtLeast(64.dp)
        val controlSize = minOf(maxControlByWidth, controlsAvailH, 148.dp)
        val faceButtonSize = (controlSize * 0.31f).coerceIn(32.dp, 46.dp)

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = outerHPad, vertical = outerVPad),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            // Single compact top control row: Shoulders (LB/LT ... RT/RB) + Diagnostics
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                VirtualShoulderCluster(
                    triggerSensitivity = triggerSensitivity,
                    bumperWidth = bumperW,
                    triggerWidth = triggerW,
                    buttonHeight = shoulderHeight,
                    horizontalPadding = 0.dp,
                    onPressButton = { mask -> controller.pressButton(mask, view) },
                    onReleaseButton = { mask -> controller.releaseButton(mask) },
                    onLeftTriggerChange = { valByte -> controller.updateLeftTrigger(valByte) },
                    onRightTriggerChange = { valByte -> controller.updateRightTrigger(valByte) },
                    modifier = Modifier.weight(1f)
                )

                Spacer(modifier = Modifier.width(8.dp))

                IconButton(
                    onClick = onOpenDiagnostics,
                    modifier = Modifier
                        .size(diagBtnSize)
                        .clip(RoundedCornerShape(6.dp))
                        .background(DarkSurfaceVariant)
                        .border(1.dp, DarkBorder, RoundedCornerShape(6.dp))
                ) {
                    Icon(
                        imageVector = Icons.Default.QueryStats,
                        contentDescription = "Diagnostics",
                        tint = PrimaryBlue,
                        modifier = Modifier.size(16.dp)
                    )
                }
            }

            // MAIN DUAL-THUMB WINGS (strictly sized inside innerW & controlsAvailH with >= 8.dp gaps)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f),
                horizontalArrangement = Arrangement.spacedBy(clusterGap, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically
            ) {
                // LEFT THUMB CLUSTER (Left Analog Stick + D-Pad)
                Row(
                    modifier = Modifier.width(wingWidth),
                    horizontalArrangement = Arrangement.spacedBy(clusterGap, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    VirtualThumbstick(
                        label = "LS",
                        deadzone = leftDeadzone,
                        sensitivity = leftSensitivity,
                        curve = leftCurve,
                        invertY = invertY,
                        size = controlSize,
                        onStickMove = { x, y -> controller.updateLeftStick(x, y) }
                    )

                    VirtualDpad(
                        size = controlSize,
                        onDirectionChange = { u, d, l, r ->
                            controller.setDpadDirection(u, d, l, r, view)
                        }
                    )
                }

                // CENTER COLUMN: Compact stacked system controls (no redundant status/title labels)
                Box(
                    modifier = Modifier
                        .width(centerWidth)
                        .fillMaxHeight(),
                    contentAlignment = Alignment.Center
                ) {
                    VirtualSystemButtons(
                        compactStacked = true,
                        clusterWidth = centerWidth,
                        onPress = { mask -> controller.pressButton(mask, view) },
                        onRelease = { mask -> controller.releaseButton(mask) }
                    )
                }

                // RIGHT THUMB CLUSTER (Right Analog Stick + ABXY Face Buttons)
                Row(
                    modifier = Modifier.width(wingWidth),
                    horizontalArrangement = Arrangement.spacedBy(clusterGap, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    VirtualThumbstick(
                        label = "RS",
                        deadzone = rightDeadzone,
                        sensitivity = rightSensitivity,
                        curve = rightCurve,
                        invertY = invertY,
                        size = controlSize,
                        onStickMove = { x, y -> controller.updateRightStick(x, y) }
                    )

                    VirtualFaceButtons(
                        size = controlSize,
                        buttonSize = faceButtonSize,
                        onPress = { mask -> controller.pressButton(mask, view) },
                        onRelease = { mask -> controller.releaseButton(mask) }
                    )
                }
            }
        }
    }
}

/**
 * Portrait fallback layout for Gamepad controller.
 */
@Composable
private fun PortraitGamepadLayout(
    controller: GamepadController,
    settings: dev.aleian.pockethid.model.AppSettings,
    connectionState: ConnectionState,
    leftDeadzone: Float,
    leftSensitivity: Float,
    leftCurve: StickResponseCurve,
    rightDeadzone: Float,
    rightSensitivity: Float,
    rightCurve: StickResponseCurve,
    triggerSensitivity: Float,
    invertY: Boolean,
    onOpenDiagnostics: () -> Unit,
    modifier: Modifier = Modifier
) {
    val view = LocalView.current

    BoxWithConstraints(
        modifier = modifier
            .fillMaxSize()
            .background(DarkBg)
    ) {
        val innerW = (maxWidth - 24.dp).coerceAtLeast(280.dp)
        val innerH = (maxHeight - 16.dp).coerceAtLeast(360.dp)
        val rowGap = 8.dp
        val maxByW = ((innerW - 16.dp) / 2f).coerceAtLeast(96.dp)
        val maxByH = ((innerH - 130.dp) / 2f).coerceAtLeast(96.dp)
        val controlSize = minOf(maxByW, maxByH, 136.dp)
        val faceButtonSize = (controlSize * 0.31f).coerceIn(32.dp, 42.dp)
        val bumperW = ((innerW - 40.dp) * 0.19f).coerceIn(54.dp, 72.dp)
        val triggerW = ((innerW - 40.dp) * 0.24f).coerceIn(66.dp, 88.dp)

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.SpaceBetween,
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            // Landscape recommendation banner
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(DarkSurfaceVariant)
                    .border(1.dp, DarkBorder, RoundedCornerShape(8.dp))
                    .padding(horizontal = 10.dp, vertical = 5.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.RotateRight,
                            contentDescription = null,
                            tint = CyanAccent,
                            modifier = Modifier.size(15.dp)
                        )
                        Text(
                            text = PocketStrings.gamepadLandscapeHint(settings.language),
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    IconButton(onClick = onOpenDiagnostics, modifier = Modifier.size(28.dp)) {
                        Icon(
                            imageVector = Icons.Default.QueryStats,
                            contentDescription = "Diagnostics",
                            tint = CyanAccent,
                            modifier = Modifier.size(15.dp)
                        )
                    }
                }
            }

            VirtualShoulderCluster(
                triggerSensitivity = triggerSensitivity,
                bumperWidth = bumperW,
                triggerWidth = triggerW,
                buttonHeight = 34.dp,
                horizontalPadding = 0.dp,
                onPressButton = { mask -> controller.pressButton(mask, view) },
                onReleaseButton = { mask -> controller.releaseButton(mask) },
                onLeftTriggerChange = { valByte -> controller.updateLeftTrigger(valByte) },
                onRightTriggerChange = { valByte -> controller.updateRightTrigger(valByte) }
            )

            // MIDDLE: D-PAD (Left) & ABXY (Right)
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(rowGap * 2, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically
            ) {
                VirtualDpad(
                    size = controlSize,
                    onDirectionChange = { u, d, l, r ->
                        controller.setDpadDirection(u, d, l, r, view)
                    }
                )

                VirtualFaceButtons(
                    size = controlSize,
                    buttonSize = faceButtonSize,
                    onPress = { mask -> controller.pressButton(mask, view) },
                    onRelease = { mask -> controller.releaseButton(mask) }
                )
            }

            // LOWER: DUAL ANALOG STICKS
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(rowGap * 2, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically
            ) {
                VirtualThumbstick(
                    label = "LS",
                    deadzone = leftDeadzone,
                    sensitivity = leftSensitivity,
                    curve = leftCurve,
                    invertY = invertY,
                    size = controlSize,
                    onStickMove = { x, y -> controller.updateLeftStick(x, y) }
                )

                VirtualThumbstick(
                    label = "RS",
                    deadzone = rightDeadzone,
                    sensitivity = rightSensitivity,
                    curve = rightCurve,
                    invertY = invertY,
                    size = controlSize,
                    onStickMove = { x, y -> controller.updateRightStick(x, y) }
                )
            }

            // BOTTOM: SYSTEM BUTTONS
            VirtualSystemButtons(
                onPress = { mask -> controller.pressButton(mask, view) },
                onRelease = { mask -> controller.releaseButton(mask) }
            )
        }
    }
}
