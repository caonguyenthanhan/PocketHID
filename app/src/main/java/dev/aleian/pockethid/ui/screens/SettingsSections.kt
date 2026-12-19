package dev.aleian.pockethid.ui.screens

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Assessment
import androidx.compose.material.icons.filled.BatteryChargingFull
import androidx.compose.material.icons.filled.BluetoothConnected
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Keyboard
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.LockOpen
import androidx.compose.material.icons.filled.MenuBook
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Mouse
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Security
import androidx.compose.material.icons.filled.SportsEsports
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.filled.Wifi
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import dev.aleian.pockethid.bridge.BluetoothVoiceBridge
import dev.aleian.pockethid.bridge.BridgeResult
import dev.aleian.pockethid.bridge.DesktopLanBridgeClient
import dev.aleian.pockethid.bridge.DiscoveredDesktop
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.GlossarySyncHelper
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.service.HidDeviceService
import dev.aleian.pockethid.stats.DeviceTelemetryTracker
import dev.aleian.pockethid.stats.UsageStatsStore
import dev.aleian.pockethid.ui.components.pocketClickable
import dev.aleian.pockethid.update.GitHubAppUpdater
import dev.aleian.pockethid.update.UpdateUiState
import dev.aleian.pockethid.ui.theme.AccentAmber
import dev.aleian.pockethid.ui.theme.CyanAccent
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurface
import dev.aleian.pockethid.ui.theme.DarkSurfaceVariant
import dev.aleian.pockethid.ui.theme.ErrorContainer
import dev.aleian.pockethid.ui.theme.OnPrimaryContainer
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.PrimaryContainer
import dev.aleian.pockethid.ui.theme.StatusConnected
import dev.aleian.pockethid.ui.theme.SurfaceCard
import dev.aleian.pockethid.ui.theme.SurfaceContainer
import dev.aleian.pockethid.ui.theme.SurfaceContainerHigh
import dev.aleian.pockethid.ui.theme.SurfaceContainerLow
import dev.aleian.pockethid.ui.theme.SurfaceContainerLowest
import dev.aleian.pockethid.ui.theme.SurfaceRaised
import dev.aleian.pockethid.ui.theme.TextMuted
import dev.aleian.pockethid.ui.theme.TextPrimary
import dev.aleian.pockethid.ui.theme.TextSecondary
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable
fun SectionHeader(
    icon: ImageVector,
    title: String,
    subtitle: String
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = PrimaryBlue,
                modifier = Modifier.size(18.dp)
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text(
                text = title.uppercase(),
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                color = TextPrimary
            )
        }
        Text(
            text = subtitle,
            fontSize = 10.sp,
            fontFamily = FontFamily.Monospace,
            color = TextMuted
        )
    }
}

@Composable
fun SegmentButton(
    label: String,
    subLabel: String,
    isSelected: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(if (isSelected) PrimaryContainer else SurfaceContainerLowest)
            .pocketClickable(
                onClickLabel = "$label $subLabel",
                enforceMinTouchTarget = true,
                onClick = onClick
            )
            .padding(vertical = 6.dp),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = label,
                fontSize = 11.sp,
                fontWeight = if (isSelected) FontWeight.Bold else FontWeight.SemiBold,
                color = if (isSelected) OnPrimaryContainer else TextSecondary,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Ellipsis
            )
            Text(
                text = subLabel,
                fontSize = 8.sp,
                color = if (isSelected) OnPrimaryContainer.copy(alpha = 0.8f) else TextMuted,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

@Composable
fun CollapsibleSettingsCard(
    title: String,
    subtitle: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    language: AppLanguage = AppLanguage.ENGLISH,
    content: @Composable ColumnScope.() -> Unit
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(SurfaceContainer)
            .border(
                width = 1.dp,
                color = if (expanded) PrimaryBlue.copy(alpha = 0.5f) else DarkBorder,
                shape = RoundedCornerShape(12.dp)
            )
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .pocketClickable(
                    onClickLabel = PocketStrings.a11yToggleSection(language, title, expanded),
                    enforceMinTouchTarget = true,
                    onClick = onToggle
                )
                .padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            if (icon != null) {
                Box(
                    modifier = Modifier
                        .size(34.dp)
                        .clip(RoundedCornerShape(9.dp))
                        .background(
                            if (expanded) PrimaryContainer.copy(alpha = 0.18f)
                            else SurfaceContainerLowest
                        ),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        imageVector = icon,
                        contentDescription = null,
                        tint = if (expanded) PrimaryBlue else TextSecondary,
                        modifier = Modifier.size(18.dp)
                    )
                }
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    fontSize = 13.5.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextPrimary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    text = subtitle,
                    fontSize = 11.sp,
                    color = TextSecondary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            Icon(
                imageVector = if (expanded) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                contentDescription = null,
                tint = if (expanded) PrimaryBlue else TextMuted,
                modifier = Modifier.size(20.dp)
            )
        }

        AnimatedVisibility(
            visible = expanded,
            enter = expandVertically() + fadeIn(),
            exit = shrinkVertically() + fadeOut()
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(1.dp)
                        .background(DarkBorder)
                )
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    content = content
                )
            }
        }
    }
}

@Composable
private fun SectionSurfaceContainer(
    embedded: Boolean,
    icon: ImageVector,
    title: String,
    subtitle: String,
    content: @Composable ColumnScope.() -> Unit
) {
    if (embedded) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            content = content
        )
    } else {
        SectionHeader(icon = icon, title = title, subtitle = subtitle)
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp)
        ) {
            Column(
                verticalArrangement = Arrangement.spacedBy(14.dp),
                content = content
            )
        }
    }
}

@Composable
fun LanguageAndVoiceSettingsCard(
    appLanguage: AppLanguage,
    onAppLanguageChange: (AppLanguage) -> Unit,
    voiceLanguage: AppLanguage,
    onVoiceLanguageChange: (AppLanguage) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeader(
            icon = Icons.Default.Language,
            title = PocketStrings.settingsLanguageCardTitle(appLanguage),
            subtitle = "EN / VI"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            CompactLanguageToggleRow(
                label = PocketStrings.settingsAppLanguageLabel(appLanguage),
                activeLabel = if (appLanguage == AppLanguage.ENGLISH) "English" else "Tiếng Việt",
                selected = appLanguage,
                uiLanguage = appLanguage,
                onSelect = onAppLanguageChange
            )

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            CompactLanguageToggleRow(
                label = PocketStrings.settingsVoiceLanguageLabel(appLanguage),
                activeLabel = if (voiceLanguage == AppLanguage.ENGLISH) "English" else "Tiếng Việt",
                selected = voiceLanguage,
                uiLanguage = appLanguage,
                onSelect = onVoiceLanguageChange
            )
        }
    }
}

@Composable
private fun CompactLanguageToggleRow(
    label: String,
    activeLabel: String,
    selected: AppLanguage,
    uiLanguage: AppLanguage,
    onSelect: (AppLanguage) -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = label,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                color = TextPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Text(
                text = activeLabel,
                fontSize = 11.sp,
                color = TextSecondary
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            LanguageChoiceChip(
                code = "EN",
                isSelected = selected == AppLanguage.ENGLISH,
                clickLabel = PocketStrings.a11ySelectLanguage(uiLanguage, "English"),
                onClick = { onSelect(AppLanguage.ENGLISH) }
            )
            LanguageChoiceChip(
                code = "VI",
                isSelected = selected == AppLanguage.VIETNAMESE,
                clickLabel = PocketStrings.a11ySelectLanguage(uiLanguage, "Tiếng Việt"),
                onClick = { onSelect(AppLanguage.VIETNAMESE) }
            )
        }
    }
}

@Composable
private fun LanguageChoiceChip(
    code: String,
    isSelected: Boolean,
    clickLabel: String,
    onClick: () -> Unit
) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(8.dp))
            .background(if (isSelected) CyanAccent.copy(alpha = 0.2f) else SurfaceContainerLowest)
            .border(
                width = 1.dp,
                color = if (isSelected) CyanAccent else DarkBorder,
                shape = RoundedCornerShape(8.dp)
            )
            .pocketClickable(
                onClickLabel = clickLabel,
                enforceMinTouchTarget = true,
                onClick = onClick
            )
            .padding(horizontal = 12.dp, vertical = 6.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = code,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
            color = if (isSelected) CyanAccent else TextMuted
        )
    }
}

@Composable
fun VoiceDictationSettingsCard(
    voiceSilenceTimeoutMs: Int,
    onVoiceSilenceTimeoutMsChange: (Int) -> Unit,
    voiceContinuousDictation: Boolean,
    onVoiceContinuousDictationChange: (Boolean) -> Unit,
    voiceInlinePunctuation: Boolean,
    onVoiceInlinePunctuationChange: (Boolean) -> Unit,
    voiceAppendTrailingSpace: Boolean,
    onVoiceAppendTrailingSpaceChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeader(
            icon = Icons.Default.Mic,
            title = PocketStrings.settingsVoiceDictationTitle(language),
            subtitle = "STT • AUTO-COMMIT"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            VoiceSilenceTimeoutSettingRow(
                voiceSilenceTimeoutMs = voiceSilenceTimeoutMs,
                onVoiceSilenceTimeoutMsChange = onVoiceSilenceTimeoutMsChange,
                language = language
            )

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            VoiceContinuousDictationSettingRow(
                voiceContinuousDictation = voiceContinuousDictation,
                onVoiceContinuousDictationChange = onVoiceContinuousDictationChange,
                language = language
            )

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            VoiceInlinePunctuationSettingRow(
                voiceInlinePunctuation = voiceInlinePunctuation,
                onVoiceInlinePunctuationChange = onVoiceInlinePunctuationChange,
                language = language
            )

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            VoiceTrailingSpaceSettingRow(
                voiceAppendTrailingSpace = voiceAppendTrailingSpace,
                onVoiceAppendTrailingSpaceChange = onVoiceAppendTrailingSpaceChange,
                language = language
            )
        }
    }
}

@Composable
fun SettingsTelemetryBanner(
    hostName: String,
    pollingRate: Float,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val context = LocalContext.current
    val phoneTelemetry by DeviceTelemetryTracker.snapshot.collectAsState()
    LaunchedEffect(Unit) {
        DeviceTelemetryTracker.sample(context)
    }

    val liveRamLabel = phoneTelemetry?.let {
        String.format(Locale.US, "%.0f MB", it.appRamMb)
    } ?: "-- MB"
    val liveBatteryLabel = phoneTelemetry?.let { snap ->
        when {
            snap.charging -> "${snap.batteryPct}% (${if (language == AppLanguage.VIETNAMESE) "Sạc" else "AC"})"
            snap.batteryDrainPerHr != null -> String.format(Locale.US, "%d%% (%.1f%%/h)", snap.batteryPct, snap.batteryDrainPerHr)
            else -> "${snap.batteryPct}% (${if (language == AppLanguage.VIETNAMESE) "đang đo" else "meas."})"
        }
    } ?: "--%"

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(SurfaceContainerLow)
            .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
            .padding(12.dp)
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(StatusConnected)
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Column {
                        Text(
                            text = "HOST: $hostName".uppercase(),
                            fontFamily = FontFamily.Monospace,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            color = PrimaryBlue
                        )
                        Text(
                            text = "BT HID Profile v1.1 • Classic ACL",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceContainerLowest.copy(alpha = 0.5f))
                    .padding(8.dp),
                horizontalArrangement = Arrangement.SpaceAround
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("APP RAM", fontSize = 9.sp, fontFamily = FontFamily.Monospace, color = TextMuted)
                    Text(liveRamLabel, fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = TextPrimary)
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("TICK RATE", fontSize = 9.sp, fontFamily = FontFamily.Monospace, color = TextMuted)
                    Text("${pollingRate.toInt()} Hz", fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("BATTERY", fontSize = 9.sp, fontFamily = FontFamily.Monospace, color = TextMuted)
                    Text(liveBatteryLabel, fontSize = 11.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = StatusConnected)
                }
            }
        }
    }
}

@Composable
fun MouseTrackpadSettingsSection(
    pollingRate: Float,
    onPollingRateChange: (Float) -> Unit,
    deadZone: Int,
    onDeadZoneChange: (Int) -> Unit,
    accelFactor: Float,
    onAccelFactorChange: (Float) -> Unit,
    hapticTrackpad: Boolean,
    onHapticTrackpadChange: (Boolean) -> Unit,
    hapticIntensity: String,
    onHapticIntensityChange: (String) -> Unit,
    naturalScroll: Boolean,
    onNaturalScrollChange: (Boolean) -> Unit,
    dragLock: Boolean,
    onDragLockChange: (Boolean) -> Unit,
    pinchZoomEnabled: Boolean,
    onPinchZoomEnabledChange: (Boolean) -> Unit,
    pinchThreshold: Float,
    onPinchThresholdChange: (Float) -> Unit,
    zoomMode: String,
    onZoomModeChange: (String) -> Unit,
    fastScrollEnabled: Boolean,
    onFastScrollEnabledChange: (Boolean) -> Unit,
    fastScrollMultiplier: Float,
    onFastScrollMultiplierChange: (Float) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH,
    embedded: Boolean = false
) {
    SectionSurfaceContainer(
        embedded = embedded,
        icon = Icons.Default.Mouse,
        title = if (language == AppLanguage.VIETNAMESE) "Cấu hình Chuột & Bàn rê" else "Mouse & Trackpad Engine",
        subtitle = "Subsystem 0x01"
    ) {
            // Polling Rate
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Tần số lấy mẫu (Polling Rate)" else "Polling Rate",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text("${pollingRate.toInt()} Hz", fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(SurfaceContainerLowest)
                        .padding(3.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    SegmentButton(
                        label = "62.5 Hz",
                        subLabel = "16ms Low-Pwr",
                        isSelected = pollingRate == 62.5f,
                        modifier = Modifier.weight(1f)
                    ) { onPollingRateChange(62.5f) }

                    SegmentButton(
                        label = "125 Hz",
                        subLabel = "8ms PRD Std",
                        isSelected = pollingRate == 125f,
                        modifier = Modifier.weight(1f)
                    ) { onPollingRateChange(125f) }

                    SegmentButton(
                        label = "250 Hz",
                        subLabel = "4ms Turbo",
                        isSelected = pollingRate == 250f,
                        modifier = Modifier.weight(1f)
                    ) { onPollingRateChange(250f) }
                }
            }

            // Deadzone
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Dead Zone chống trôi Tap-Click" else "Tap-Click Anti-Drift Deadzone",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Chặn rung vi mô trong 30ms đầu sau touch-down" else "Suppresses micro-jitter in first 30ms after touchdown",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Text("$deadZone px", fontSize = 13.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Slider(
                    value = deadZone.toFloat(),
                    onValueChange = { onDeadZoneChange(it.toInt()) },
                    valueRange = 0f..5f,
                    steps = 4,
                    colors = SliderDefaults.colors(
                        thumbColor = PrimaryBlue,
                        activeTrackColor = PrimaryBlue,
                        inactiveTrackColor = SurfaceRaised
                    )
                )
            }

            // Acceleration Factor
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Gia tốc phi tuyến (Acceleration Curve)" else "Non-linear Acceleration Curve",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = "k = ${String.format(Locale.US, "%.1f", accelFactor)}×",
                        fontSize = 13.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold,
                        color = PrimaryBlue
                    )
                }
                Slider(
                    value = accelFactor,
                    onValueChange = { onAccelFactorChange(Math.round(it * 10f) / 10f) },
                    valueRange = 0.5f..3.0f,
                    steps = 24,
                    colors = SliderDefaults.colors(
                        thumbColor = PrimaryBlue,
                        activeTrackColor = PrimaryBlue,
                        inactiveTrackColor = SurfaceRaised
                    )
                )
            }

            // Haptics & Intensity
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Phản hồi xúc giác Trackpad" else "Trackpad Haptic Feedback",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Rung ERM/LRA khi click & drag-lock" else "ERM/LRA haptics on click & drag-lock",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Switch(
                        checked = hapticTrackpad,
                        onCheckedChange = onHapticTrackpadChange,
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = TextPrimary,
                            checkedTrackColor = PrimaryContainer
                        )
                    )
                }
            }

            // Natural Scroll & Drag Lock Switches
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Cuộn tự nhiên (Natural Scroll)" else "Natural Scrolling",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Đảo chiều cuộn 2 ngón giống macOS Trackpad" else "Invert 2-finger scroll direction (macOS style)",
                        fontSize = 11.sp,
                        color = TextSecondary
                    )
                }
                Switch(
                    checked = naturalScroll,
                    onCheckedChange = onNaturalScrollChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            // Pinch Zoom Settings
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Cử chỉ thu phóng (Pinch Zoom)" else "Pinch to Zoom Gesture",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Chụm/mở 2 ngón để phóng to/thu nhỏ trên PC" else "Pinch in/out to zoom in or out on PC",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Switch(
                        checked = pinchZoomEnabled,
                        onCheckedChange = onPinchZoomEnabledChange,
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = TextPrimary,
                            checkedTrackColor = PrimaryContainer
                        )
                    )
                }
            }

            // Right Edge Fast Scroll Settings
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Cuộn nhanh mép phải (Fast Scroll)" else "Edge Fast Scroll",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Vuốt mép phải bàn rê để cuộn trang tốc độ cao" else "Drag the right edge of the trackpad to scroll rapidly.",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Switch(
                        checked = fastScrollEnabled,
                        onCheckedChange = onFastScrollEnabledChange,
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = TextPrimary,
                            checkedTrackColor = PrimaryContainer
                        )
                    )
                }

                if (fastScrollEnabled) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Hệ số tốc độ cuộn nhanh" else "Fast scroll multiplier",
                            fontSize = 12.sp,
                            color = TextSecondary
                        )
                        Text(
                            text = "${String.format(Locale.US, "%.1f", fastScrollMultiplier)}×",
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.Bold,
                            color = PrimaryBlue
                        )
                    }
                    Slider(
                        value = fastScrollMultiplier,
                        onValueChange = { onFastScrollMultiplierChange(Math.round(it * 10f) / 10f) },
                        valueRange = 1.5f..5.0f,
                        steps = 34,
                        colors = SliderDefaults.colors(
                            thumbColor = PrimaryBlue,
                            activeTrackColor = PrimaryBlue,
                            inactiveTrackColor = SurfaceRaised
                        )
                    )
                }
            }
    }
}

@Composable
fun KeyboardSettingsSection(
    pasteDelay: Long,
    onPasteDelayChange: (Long) -> Unit,
    keyboardHaptics: Boolean,
    onKeyboardHapticsChange: (Boolean) -> Unit,
    hapticsEnabled: Boolean,
    onHapticsEnabledChange: (Boolean) -> Unit,
    soundEffectsEnabled: Boolean,
    onSoundEffectsEnabledChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH,
    embedded: Boolean = false
) {
    SectionSurfaceContainer(
        embedded = embedded,
        icon = Icons.Default.Keyboard,
        title = if (language == AppLanguage.VIETNAMESE) "Cấu hình Bàn phím & Scancode" else "Keyboard & Scancode Engine",
        subtitle = "Subsystem 0x02"
    ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Độ trễ dán chuỗi (Paste Throttle)" else "Paste Keystroke Throttle",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Chống nghẽn buffer HID ring & nuốt ký tự host" else "Prevents overflow of the HID ring buffer and dropped characters.",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Text("$pasteDelay ms", fontSize = 13.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Slider(
                    value = pasteDelay.toFloat(),
                    onValueChange = { onPasteDelayChange(it.toLong()) },
                    valueRange = 10f..50f,
                    steps = 7,
                    colors = SliderDefaults.colors(
                        thumbColor = PrimaryBlue,
                        activeTrackColor = PrimaryBlue,
                        inactiveTrackColor = SurfaceRaised
                    )
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Rung phản hồi phím (Key Vibration)" else "Keyboard Haptic Feedback",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Cảm giác tactile nảy micro-switch khi gõ" else "Tactile micro-switch click sensation on keypress",
                        fontSize = 11.sp,
                        color = TextSecondary
                    )
                }
                Switch(
                    checked = keyboardHaptics,
                    onCheckedChange = onKeyboardHapticsChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Phản hồi Haptic (Haptic Feedback)" else "Haptic Feedback",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Rung nhẹ khi thực hiện hành động (không áp dụng di chuột, cuộn)" else "Light haptic vibration on action (excluding mouse movement or scroll)",
                        fontSize = 11.sp,
                        color = TextSecondary
                    )
                }
                Switch(
                    checked = hapticsEnabled,
                    onCheckedChange = onHapticsEnabledChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Âm thanh hệ thống (Sound Effects)" else "UI Sound Effects",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Phát âm thanh nhỏ khi nhấn phím hoặc chuyển đổi trạng thái" else "Play subtle audio feedback on actions and state changes",
                        fontSize = 11.sp,
                        color = TextSecondary
                    )
                }
                Switch(
                    checked = soundEffectsEnabled,
                    onCheckedChange = onSoundEffectsEnabledChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }
    }
}

@Composable
fun GamepadSettingsSection(
    gpLeftDeadzone: Float,
    onGpLeftDeadzoneChange: (Float) -> Unit,
    gpLeftSens: Float,
    onGpLeftSensChange: (Float) -> Unit,
    gpLeftCurve: String,
    onGpLeftCurveChange: (String) -> Unit,
    gpRightDeadzone: Float,
    onGpRightDeadzoneChange: (Float) -> Unit,
    gpRightSens: Float,
    onGpRightSensChange: (Float) -> Unit,
    gpRightCurve: String,
    onGpRightCurveChange: (String) -> Unit,
    gpTriggerSens: Float,
    onGpTriggerSensChange: (Float) -> Unit,
    gpInvertY: Boolean,
    onGpInvertYChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH,
    embedded: Boolean = false
) {
    SectionSurfaceContainer(
        embedded = embedded,
        icon = Icons.Default.SportsEsports,
        title = if (language == AppLanguage.VIETNAMESE) "Hiệu chỉnh Tay cầm Gamepad" else "Gamepad & Controller Calibration",
        subtitle = "Report ID 4 • Direct HID Joystick"
    ) {
            Text(
                text = if (language == AppLanguage.VIETNAMESE) "CẦN TRÁI (LEFT ANALOG STICK)" else "LEFT ANALOG STICK",
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                color = PrimaryBlue
            )

            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(if (language == AppLanguage.VIETNAMESE) "Deadzone (Vùng chết)" else "Deadzone", fontSize = 13.sp, color = TextPrimary)
                    Text("${(gpLeftDeadzone * 100).toInt()}%", fontSize = 13.sp, fontFamily = FontFamily.Monospace, color = PrimaryBlue, fontWeight = FontWeight.Bold)
                }
                Slider(
                    value = gpLeftDeadzone,
                    onValueChange = onGpLeftDeadzoneChange,
                    valueRange = 0.0f..0.30f,
                    colors = SliderDefaults.colors(thumbColor = PrimaryBlue, activeTrackColor = PrimaryBlue, inactiveTrackColor = SurfaceRaised)
                )
            }

            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(if (language == AppLanguage.VIETNAMESE) "Sensitivity (Độ nhạy)" else "Sensitivity", fontSize = 13.sp, color = TextPrimary)
                    Text(String.format(Locale.US, "%.1fx", gpLeftSens), fontSize = 13.sp, fontFamily = FontFamily.Monospace, color = PrimaryBlue, fontWeight = FontWeight.Bold)
                }
                Slider(
                    value = gpLeftSens,
                    onValueChange = onGpLeftSensChange,
                    valueRange = 0.5f..2.0f,
                    colors = SliderDefaults.colors(thumbColor = PrimaryBlue, activeTrackColor = PrimaryBlue, inactiveTrackColor = SurfaceRaised)
                )
            }

            Text(
                text = if (language == AppLanguage.VIETNAMESE) "CẦN PHẢI (RIGHT ANALOG STICK)" else "RIGHT ANALOG STICK",
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                color = PrimaryBlue
            )

            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(if (language == AppLanguage.VIETNAMESE) "Deadzone (Vùng chết)" else "Deadzone", fontSize = 13.sp, color = TextPrimary)
                    Text("${(gpRightDeadzone * 100).toInt()}%", fontSize = 13.sp, fontFamily = FontFamily.Monospace, color = PrimaryBlue, fontWeight = FontWeight.Bold)
                }
                Slider(
                    value = gpRightDeadzone,
                    onValueChange = onGpRightDeadzoneChange,
                    valueRange = 0.0f..0.30f,
                    colors = SliderDefaults.colors(thumbColor = PrimaryBlue, activeTrackColor = PrimaryBlue, inactiveTrackColor = SurfaceRaised)
                )
            }

            // Invert Y
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Đảo trục Y (Invert Y Axis)" else "Invert Y Axis",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Phù hợp game mô phỏng bay (Flight Sim)" else "Optimal for flight simulators",
                        fontSize = 11.sp,
                        color = TextSecondary
                    )
                }
                Switch(
                    checked = gpInvertY,
                    onCheckedChange = onGpInvertYChange,
                    colors = SwitchDefaults.colors(checkedThumbColor = TextPrimary, checkedTrackColor = PrimaryContainer)
                )
            }
    }
}

@Composable
fun OneHandSettingsSection(
    oneHandHandedness: String,
    onOneHandHandednessChange: (String) -> Unit,
    oneHandSeekStep: Int,
    onOneHandSeekStepChange: (Int) -> Unit,
    oneHandScrollSens: Float,
    onOneHandScrollSensChange: (Float) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH,
    embedded: Boolean = false
) {
    SectionSurfaceContainer(
        embedded = embedded,
        icon = Icons.Default.PanTool,
        title = if (language == AppLanguage.VIETNAMESE) "Điều khiển 1-Tay & Công thái học" else "One-Hand Remote Control",
        subtitle = "Thumb Ergonomics"
    ) {
            // Handedness Selector
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Tay thuận (Handedness)" else "Handedness",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (oneHandHandedness == "Right") {
                            if (language == AppLanguage.VIETNAMESE) "Tay Phải" else "Right Hand"
                        } else {
                            if (language == AppLanguage.VIETNAMESE) "Tay Trái" else "Left Hand"
                        },
                        fontSize = 12.sp,
                        fontFamily = FontFamily.Default,
                        fontWeight = FontWeight.Bold,
                        color = PrimaryBlue
                    )
                }
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(SurfaceContainerLowest)
                        .padding(3.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    SegmentButton(
                        label = if (language == AppLanguage.VIETNAMESE) "Tay Phải (Right)" else "Right Hand",
                        subLabel = if (language == AppLanguage.VIETNAMESE) "Vùng ngón cái lệch phải" else "Thumb reach bias to right",
                        isSelected = oneHandHandedness == "Right",
                        modifier = Modifier.weight(1f),
                        onClick = { onOneHandHandednessChange("Right") }
                    )
                    SegmentButton(
                        label = if (language == AppLanguage.VIETNAMESE) "Tay Trái (Left)" else "Left Hand",
                        subLabel = if (language == AppLanguage.VIETNAMESE) "Vùng ngón cái lệch trái" else "Thumb reach bias to left",
                        isSelected = oneHandHandedness == "Left",
                        modifier = Modifier.weight(1f),
                        onClick = { onOneHandHandednessChange("Left") }
                    )
                }
            }

            // Seek Step Selector
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Bước tua Video (Seek Step)" else "Video Seek Step",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text("${oneHandSeekStep}s", fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(SurfaceContainerLowest)
                        .padding(3.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    listOf(5 to "5s", 10 to "10s", 30 to "30s").forEach { (step, label) ->
                        SegmentButton(
                            label = if (language == AppLanguage.VIETNAMESE) "$step Giây" else label,
                            subLabel = if (step == 10) (if (language == AppLanguage.VIETNAMESE) "YouTube Chuẩn" else "Standard") else (if (language == AppLanguage.VIETNAMESE) "Tùy chỉnh" else "Custom"),
                            isSelected = oneHandSeekStep == step,
                            modifier = Modifier.weight(1f),
                            onClick = { onOneHandSeekStepChange(step) }
                        )
                    }
                }
            }

            // Web Scroll Sensitivity Slider
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Độ nhạy cuộn trang Web" else "Web Scroll Sensitivity",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(String.format(Locale.US, "%.1fx", oneHandScrollSens), fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = PrimaryBlue)
                }
                Slider(
                    value = oneHandScrollSens,
                    onValueChange = onOneHandScrollSensChange,
                    valueRange = 0.5f..2.0f,
                    steps = 5,
                    colors = SliderDefaults.colors(
                        thumbColor = PrimaryBlue,
                        activeTrackColor = PrimaryBlue,
                        inactiveTrackColor = SurfaceRaised
                    )
                )
            }
    }
}

@Composable
fun ScreenBehaviorSettingsSection(
    keepScreenAwake: Boolean,
    onKeepScreenAwakeChange: (Boolean) -> Unit,
    screenSleepTimeoutMinutes: Int,
    onScreenSleepTimeoutMinutesChange: (Int) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    SectionHeader(
        icon = Icons.Default.BatteryChargingFull,
        title = if (language == AppLanguage.VIETNAMESE) "Hành vi Màn hình & Nguồn" else "Screen Behavior & Power",
        subtitle = "Inactivity & Display Sleep"
    )

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(SurfaceContainer)
            .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
            .padding(14.dp)
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            // Service Status Pill Card
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceContainerLowest)
                    .padding(10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(32.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .background(SurfaceCard),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = Icons.Default.Security,
                            contentDescription = null,
                            tint = StatusConnected,
                            modifier = Modifier.size(18.dp)
                        )
                    }
                    Spacer(modifier = Modifier.width(10.dp))
                    Column {
                        Text("FOREGROUND_SERVICE", fontSize = 12.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = TextPrimary)
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Loại: CONNECTED_DEVICE (Duy trì nền)" else "Type: CONNECTED_DEVICE (Active in background)",
                            fontSize = 10.sp,
                            color = TextSecondary
                        )
                    }
                }
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(12.dp))
                        .background(StatusConnected.copy(alpha = 0.2f))
                        .padding(horizontal = 8.dp, vertical = 2.dp)
                ) {
                    Text(
                        text = "RUNNING",
                        fontSize = 10.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold,
                        color = StatusConnected
                    )
                }
            }

            // Screen Behavior Selector
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    text = if (language == AppLanguage.VIETNAMESE) "Hành vi màn hình (Screen Behavior)" else "Screen Behavior",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextPrimary
                )

                // Option 1: Allow screen to sleep (Default)
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(if (!keepScreenAwake) SurfaceContainerLowest else SurfaceContainer)
                        .pocketClickable(
                            onClickLabel = if (language == AppLanguage.VIETNAMESE) {
                                "Cho phép màn hình ngủ"
                            } else {
                                "Allow screen to sleep"
                            },
                            enforceMinTouchTarget = true
                        ) { onKeepScreenAwakeChange(false) }
                        .padding(10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    RadioButton(
                        selected = !keepScreenAwake,
                        onClick = { onKeepScreenAwakeChange(false) },
                        colors = RadioButtonDefaults.colors(selectedColor = PrimaryBlue)
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Cho phép màn hình ngủ (Allow screen to sleep)" else "Allow screen to sleep",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Màn hình tự tắt sau thời gian không thao tác. Dịch vụ Bluetooth HID vẫn duy trì kết nối nền." else "Screen turns off after inactivity. Bluetooth HID service stays connected in background.",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                }

                // Timeout options for Sleep mode
                if (!keepScreenAwake) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = 36.dp, end = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = if (language == AppLanguage.VIETNAMESE) "Thời gian chờ tắt màn hình:" else "Screen sleep timeout:",
                                fontSize = 12.sp,
                                color = TextSecondary
                            )
                            Text(
                                text = if (language == AppLanguage.VIETNAMESE) "$screenSleepTimeoutMinutes phút" else "$screenSleepTimeoutMinutes min",
                                fontSize = 12.sp,
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold,
                                color = PrimaryBlue
                            )
                        }
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(8.dp))
                                .background(SurfaceContainerLowest)
                                .padding(3.dp),
                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            listOf(5, 10, 15).forEach { timeout ->
                                val label = if (language == AppLanguage.VIETNAMESE) {
                                    if (timeout == 10) "10 Phút (Chuẩn)" else "$timeout Phút"
                                } else {
                                    if (timeout == 10) "10 min (Std)" else "$timeout min"
                                }
                                Box(
                                    modifier = Modifier
                                        .weight(1f)
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(if (screenSleepTimeoutMinutes == timeout) PrimaryContainer else SurfaceContainerLowest)
                                        .pocketClickable(
                                            onClickLabel = label,
                                            enforceMinTouchTarget = true
                                        ) { onScreenSleepTimeoutMinutesChange(timeout) }
                                        .padding(vertical = 8.dp),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(
                                        text = label,
                                        fontSize = 11.sp,
                                        fontWeight = if (screenSleepTimeoutMinutes == timeout) FontWeight.Bold else FontWeight.Normal,
                                        color = if (screenSleepTimeoutMinutes == timeout) OnPrimaryContainer else TextSecondary
                                    )
                                }
                            }
                        }
                    }
                }

                // Option 2: Keep screen awake
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(if (keepScreenAwake) SurfaceContainerLowest else SurfaceContainer)
                        .pocketClickable(
                            onClickLabel = if (language == AppLanguage.VIETNAMESE) {
                                "Luôn giữ màn hình sáng"
                            } else {
                                "Keep screen awake"
                            },
                            enforceMinTouchTarget = true
                        ) { onKeepScreenAwakeChange(true) }
                        .padding(10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    RadioButton(
                        selected = keepScreenAwake,
                        onClick = { onKeepScreenAwakeChange(true) },
                        colors = RadioButtonDefaults.colors(selectedColor = PrimaryBlue)
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Luôn giữ màn hình sáng khi mở PocketHID" else "Keep screen awake while PocketHID is active",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = if (language == AppLanguage.VIETNAMESE) "Giữ màn hình luôn bật khi PocketHID hiển thị (phù hợp khi thuyết trình liên tục)." else "Keeps screen permanently awake while PocketHID is open (recommended for presentations).",
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                }
            }

            // Security notice
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceContainerLowest)
                    .padding(10.dp)
            ) {
                Row(verticalAlignment = Alignment.Top) {
                    Icon(
                        imageVector = Icons.Default.Info,
                        contentDescription = null,
                        tint = PrimaryBlue,
                        modifier = Modifier
                            .size(16.dp)
                            .padding(top = 2.dp)
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = if (language == AppLanguage.VIETNAMESE) "Lưu ý bảo mật: PocketHID KHÔNG BAO GIỜ tự khóa máy điện thoại. Sau khi màn hình ngủ, việc có yêu cầu xác thực vân tay/mật khẩu khi bật lại hay không hoàn toàn do cài đặt bảo mật của Android." else "Security note: PocketHID never locks the device. Android system lock screen security determines biometric or PIN requirements upon wake.",
                        fontSize = 11.sp,
                        color = TextMuted,
                        lineHeight = 16.sp
                    )
                }
            }
        }
    }
}

@Composable
fun DiagnosticsSummarySection(hostName: String, language: AppLanguage = AppLanguage.ENGLISH) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(SurfaceContainerLow)
            .padding(12.dp)
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text("HARDWARE CONFIG SYNC HASH", fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = TextMuted)
                Text("CRC-32: #4A92F1", fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = PrimaryBlue, fontWeight = FontWeight.Bold)
            }
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(4.dp)
                    .clip(CircleShape)
                    .background(SurfaceRaised)
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(0.92f)
                        .height(4.dp)
                        .background(PrimaryBlue)
                )
            }
            Text(
                text = if (language == AppLanguage.VIETNAMESE) "Các thông số này được lưu riêng biệt cho Host: $hostName" else "These settings are saved specifically for Host: $hostName",
                fontSize = 10.sp,
                color = TextSecondary
            )
        }
    }
}

@Composable
fun VisibleModesSection(
    modeKeyboardVisible: Boolean,
    onModeKeyboardVisibleChange: (Boolean) -> Unit,
    modeMouseVisible: Boolean,
    onModeMouseVisibleChange: (Boolean) -> Unit,
    modeGamepadVisible: Boolean,
    onModeGamepadVisibleChange: (Boolean) -> Unit,
    modePresenterVisible: Boolean,
    onModePresenterVisibleChange: (Boolean) -> Unit,
    modeOneHandVisible: Boolean,
    onModeOneHandVisibleChange: (Boolean) -> Unit,
    modeDrawVisible: Boolean,
    onModeDrawVisibleChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    SectionHeader(
        icon = Icons.Default.Info,
        title = if (language == AppLanguage.VIETNAMESE) "Các Mode Hiển Thị" else "Visible Modes",
        subtitle = "UI Configuration"
    )

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(SurfaceContainer)
            .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
            .padding(14.dp)
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val buildToggle = @Composable { title: String, desc: String, checked: Boolean, onChange: (Boolean) -> Unit ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = title,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                        Text(
                            text = desc,
                            fontSize = 11.sp,
                            color = TextSecondary
                        )
                    }
                    Switch(
                        checked = checked,
                        onCheckedChange = onChange,
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = TextPrimary,
                            checkedTrackColor = PrimaryContainer
                        )
                    )
                }
            }

            buildToggle(if (language == AppLanguage.VIETNAMESE) "Bàn phím" else "Keyboard", "Mode 0: Keyboard", modeKeyboardVisible, onModeKeyboardVisibleChange)
            buildToggle(if (language == AppLanguage.VIETNAMESE) "Chuột" else "Mouse", "Mode 1: Mouse", modeMouseVisible, onModeMouseVisibleChange)
            buildToggle(if (language == AppLanguage.VIETNAMESE) "Gamepad" else "Gamepad", "Mode 2: Controller", modeGamepadVisible, onModeGamepadVisibleChange)
            buildToggle(if (language == AppLanguage.VIETNAMESE) "Trình chiếu" else "Presenter", "Mode 3: Presentation", modePresenterVisible, onModePresenterVisibleChange)
            buildToggle(if (language == AppLanguage.VIETNAMESE) "1-Tay" else "One-Hand", "Mode 4: Remote Control", modeOneHandVisible, onModeOneHandVisibleChange)
            buildToggle(if (language == AppLanguage.VIETNAMESE) "Bảng vẽ" else "Draw / Tablet", "Mode 5: Graphics Tablet", modeDrawVisible, onModeDrawVisibleChange)
        }
    }
}

@Composable
fun VoiceTrailingSpaceSettingRow(
    voiceAppendTrailingSpace: Boolean,
    onVoiceAppendTrailingSpaceChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = PocketStrings.settingsVoiceTrailingSpace(language),
                fontSize = 13.sp,
                fontWeight = FontWeight.Medium,
                color = TextPrimary
            )
            Text(
                text = PocketStrings.settingsVoiceTrailingSpaceDesc(language),
                fontSize = 11.sp,
                color = TextSecondary,
                lineHeight = 15.sp
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Switch(
            checked = voiceAppendTrailingSpace,
            onCheckedChange = onVoiceAppendTrailingSpaceChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = TextPrimary,
                checkedTrackColor = PrimaryContainer
            )
        )
    }
}

@Composable
fun DesktopBridgeSettingsSection(
    desktopBridgeEnabled: Boolean,
    onDesktopBridgeEnabledChange: (Boolean) -> Unit,
    desktopBridgeHost: String,
    onDesktopBridgeHostChange: (String) -> Unit,
    desktopBridgePortText: String,
    onDesktopBridgePortTextChange: (String) -> Unit,
    desktopBridgeToken: String,
    onDesktopBridgeTokenChange: (String) -> Unit,
    onScanQrClick: () -> Unit = {},
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val scope = rememberCoroutineScope()
    var isTesting by remember { mutableStateOf(false) }
    var testStatusOk by remember { mutableStateOf<Boolean?>(null) }
    var testStatusText by remember { mutableStateOf("") }
    var isDiscovering by remember { mutableStateOf(false) }
    var discoverStatusOk by remember { mutableStateOf<Boolean?>(null) }
    var discoverStatusText by remember { mutableStateOf("") }
    var discoveredDesktops by remember { mutableStateOf<List<DiscoveredDesktop>>(emptyList()) }
    var manualConfigExpanded by remember { mutableStateOf(false) }

    val textFieldColors = TextFieldDefaults.colors(
        focusedContainerColor = DarkSurface,
        unfocusedContainerColor = DarkSurface,
        focusedIndicatorColor = PrimaryBlue,
        unfocusedIndicatorColor = DarkBorder,
        focusedTextColor = TextPrimary,
        unfocusedTextColor = TextPrimary,
        focusedLabelColor = PrimaryBlue,
        unfocusedLabelColor = TextSecondary
    )

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeader(
            icon = Icons.Default.Wifi,
            title = PocketStrings.settingsDesktopBridgeTitle(language),
            subtitle = "QR • BT • LAN"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            // Prominent One-Tap Offline QR Pairing Button (Always visible even when LAN bridge is off)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(PrimaryContainer)
                    .border(1.dp, CyanAccent, RoundedCornerShape(10.dp))
                    .pocketClickable(
                        onClickLabel = PocketStrings.qrScanButton(language),
                        enforceMinTouchTarget = true,
                        onClick = onScanQrClick
                    )
                    .padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Icon(
                    imageVector = Icons.Default.QrCodeScanner,
                    contentDescription = null,
                    tint = OnPrimaryContainer,
                    modifier = Modifier.size(22.dp)
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = PocketStrings.qrScanButton(language),
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        color = OnPrimaryContainer
                    )
                    Text(
                        text = PocketStrings.qrScanButtonSubtitle(language),
                        fontSize = 11.sp,
                        color = OnPrimaryContainer.copy(alpha = 0.85f),
                        lineHeight = 14.sp
                    )
                }
            }

            // Compact Zero-Setup Bluetooth Voice Bridge Callout
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(StatusConnected.copy(alpha = 0.10f))
                    .border(1.dp, StatusConnected.copy(alpha = 0.35f), RoundedCornerShape(8.dp))
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.Top
            ) {
                Icon(
                    imageVector = Icons.Default.BluetoothConnected,
                    contentDescription = null,
                    tint = StatusConnected,
                    modifier = Modifier
                        .size(15.dp)
                        .padding(top = 2.dp)
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = PocketStrings.settingsDesktopBridgeBtHint(language),
                    fontSize = 11.sp,
                    color = TextPrimary,
                    lineHeight = 15.sp
                )
            }

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            // Master Opt-In LAN Toggle
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = PocketStrings.settingsDesktopBridgeEnable(language),
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = if (desktopBridgeEnabled) {
                            PocketStrings.settingsDesktopBridgeSubtitle(language)
                        } else {
                            PocketStrings.settingsDesktopBridgeHotkeyHint(language)
                        },
                        fontSize = 11.sp,
                        color = TextSecondary,
                        lineHeight = 15.sp
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Switch(
                    checked = desktopBridgeEnabled,
                    onCheckedChange = { enabled ->
                        onDesktopBridgeEnabledChange(enabled)
                        testStatusText = ""
                        testStatusOk = null
                        if (!enabled) {
                            discoverStatusText = ""
                            discoverStatusOk = null
                            discoveredDesktops = emptyList()
                            manualConfigExpanded = false
                        }
                    },
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            if (desktopBridgeEnabled) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(PrimaryContainer.copy(alpha = 0.16f))
                        .border(1.dp, PrimaryBlue.copy(alpha = 0.6f), RoundedCornerShape(10.dp))
                        .pocketClickable(
                            onClickLabel = PocketStrings.settingsDiscoverPc(language),
                            enabled = !isDiscovering,
                            enforceMinTouchTarget = true
                        ) {
                            isDiscovering = true
                            discoverStatusText = ""
                            discoverStatusOk = null
                            discoveredDesktops = emptyList()
                            testStatusText = ""
                            testStatusOk = null
                            scope.launch {
                                val foundList = DesktopLanBridgeClient.discoverLocalDesktops()
                                discoveredDesktops = foundList
                                val first = foundList.firstOrNull()
                                if (first != null) {
                                    onDesktopBridgeHostChange(first.host)
                                    onDesktopBridgePortTextChange(first.port.toString())
                                    discoverStatusOk = true
                                    discoverStatusText = PocketStrings.settingsDiscoverPcFound(
                                        language,
                                        first.name,
                                        first.host
                                    )
                                } else {
                                    discoverStatusOk = false
                                    discoverStatusText = PocketStrings.settingsDiscoverPcNone(language)
                                }
                                isDiscovering = false
                            }
                        }
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.Search,
                            contentDescription = null,
                            tint = PrimaryBlue,
                            modifier = Modifier.size(18.dp)
                        )
                        Text(
                            text = if (isDiscovering) {
                                PocketStrings.settingsDiscoveringPc(language)
                            } else {
                                PocketStrings.settingsDiscoverPc(language)
                            },
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = PrimaryBlue
                        )
                    }
                }

                if (discoverStatusText.isNotEmpty()) {
                    Text(
                        text = discoverStatusText,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        color = if (discoverStatusOk == true) StatusConnected else AccentAmber
                    )
                }

                if (discoveredDesktops.size > 1) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        discoveredDesktops.forEach { desktop ->
                            val isSelected = desktopBridgeHost == desktop.host &&
                                desktopBridgePortText == desktop.port.toString()
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(
                                        if (isSelected) PrimaryContainer.copy(alpha = 0.2f) else SurfaceContainerLowest
                                    )
                                    .border(
                                        1.dp,
                                        if (isSelected) PrimaryBlue else DarkBorder,
                                        RoundedCornerShape(8.dp)
                                    )
                                    .pocketClickable(
                                        onClickLabel = "${desktop.name} (${desktop.host})",
                                        enforceMinTouchTarget = true
                                    ) {
                                        onDesktopBridgeHostChange(desktop.host)
                                        onDesktopBridgePortTextChange(desktop.port.toString())
                                        discoverStatusOk = true
                                        discoverStatusText = PocketStrings.settingsDiscoverPcFound(
                                            language,
                                            desktop.name,
                                            desktop.host
                                        )
                                        testStatusText = ""
                                        testStatusOk = null
                                    }
                                    .padding(horizontal = 12.dp, vertical = 10.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = desktop.name,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = TextPrimary
                                )
                                Text(
                                    text = "${desktop.host}:${desktop.port}",
                                    fontSize = 11.sp,
                                    fontFamily = FontFamily.Monospace,
                                    color = PrimaryBlue
                                )
                            }
                        }
                    }
                }

                // Collapsible Manual Configuration (hides raw IP / Port / Token fields by default)
                val manualTitle = PocketStrings.settingsManualConfigTitle(language)
                val manualSubtitle = if (desktopBridgeHost.isNotBlank()) {
                    "${desktopBridgeHost.trim()}:${desktopBridgePortText.ifBlank { DesktopLanBridgeClient.DEFAULT_PORT.toString() }}"
                } else {
                    PocketStrings.settingsManualConfigEmpty(language)
                }

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(SurfaceContainerLowest)
                        .border(1.dp, DarkBorder, RoundedCornerShape(10.dp))
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .pocketClickable(
                                onClickLabel = PocketStrings.a11yToggleSection(
                                    language,
                                    manualTitle,
                                    manualConfigExpanded
                                ),
                                enforceMinTouchTarget = true
                            ) { manualConfigExpanded = !manualConfigExpanded }
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.Tune,
                            contentDescription = null,
                            tint = if (manualConfigExpanded) PrimaryBlue else TextSecondary,
                            modifier = Modifier.size(16.dp)
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = manualTitle,
                                fontSize = 12.5.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = TextPrimary
                            )
                            Text(
                                text = manualSubtitle,
                                fontSize = 11.sp,
                                fontFamily = if (desktopBridgeHost.isNotBlank()) FontFamily.Monospace else FontFamily.Default,
                                color = if (desktopBridgeHost.isNotBlank()) PrimaryBlue else TextMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        Icon(
                            imageVector = if (manualConfigExpanded) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                            contentDescription = null,
                            tint = if (manualConfigExpanded) PrimaryBlue else TextMuted,
                            modifier = Modifier.size(18.dp)
                        )
                    }

                    AnimatedVisibility(
                        visible = manualConfigExpanded,
                        enter = expandVertically() + fadeIn(),
                        exit = shrinkVertically() + fadeOut()
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(start = 12.dp, end = 12.dp, bottom = 12.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            OutlinedTextField(
                                value = desktopBridgeHost,
                                onValueChange = {
                                    onDesktopBridgeHostChange(it)
                                    testStatusText = ""
                                    testStatusOk = null
                                },
                                modifier = Modifier.fillMaxWidth(),
                                label = { Text(PocketStrings.settingsDesktopBridgeHost(language), fontSize = 12.sp) },
                                placeholder = { Text("192.168.1.50 / my-pc.local", fontSize = 12.sp, color = TextMuted) },
                                singleLine = true,
                                shape = RoundedCornerShape(10.dp),
                                colors = textFieldColors
                            )

                            OutlinedTextField(
                                value = desktopBridgePortText,
                                onValueChange = { raw ->
                                    onDesktopBridgePortTextChange(raw.filter { it.isDigit() }.take(5))
                                    testStatusText = ""
                                    testStatusOk = null
                                },
                                modifier = Modifier.fillMaxWidth(),
                                label = { Text(PocketStrings.settingsDesktopBridgePort(language), fontSize = 12.sp) },
                                placeholder = { Text(DesktopLanBridgeClient.DEFAULT_PORT.toString(), fontSize = 12.sp, color = TextMuted) },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                                shape = RoundedCornerShape(10.dp),
                                colors = textFieldColors
                            )

                            OutlinedTextField(
                                value = desktopBridgeToken,
                                onValueChange = {
                                    onDesktopBridgeTokenChange(it)
                                    testStatusText = ""
                                    testStatusOk = null
                                },
                                modifier = Modifier.fillMaxWidth(),
                                label = { Text(PocketStrings.settingsDesktopBridgeToken(language), fontSize = 12.sp) },
                                singleLine = true,
                                shape = RoundedCornerShape(10.dp),
                                colors = textFieldColors
                            )

                            OutlinedButton(
                                onClick = {
                                    val parsedPort = desktopBridgePortText.toIntOrNull() ?: -1
                                    val configErr = DesktopLanBridgeClient.validateConfig(
                                        desktopBridgeHost,
                                        parsedPort,
                                        desktopBridgeToken
                                    )
                                    if (configErr != null) {
                                        testStatusOk = false
                                        testStatusText = PocketStrings.settingsDesktopBridgeTestFail(language, configErr)
                                    } else {
                                        isTesting = true
                                        testStatusText = ""
                                        testStatusOk = null
                                        scope.launch {
                                            when (val res = DesktopLanBridgeClient.checkHealth(
                                                host = desktopBridgeHost,
                                                port = parsedPort,
                                                token = desktopBridgeToken
                                            )) {
                                                is BridgeResult.Success -> {
                                                    testStatusOk = true
                                                    testStatusText = PocketStrings.settingsDesktopBridgeTestOk(language)
                                                }
                                                is BridgeResult.Failure -> {
                                                    testStatusOk = false
                                                    testStatusText = PocketStrings.settingsDesktopBridgeTestFail(language, res.reason)
                                                }
                                            }
                                            isTesting = false
                                        }
                                    }
                                },
                                enabled = !isTesting,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(48.dp),
                                shape = RoundedCornerShape(10.dp)
                            ) {
                                Text(
                                    text = if (isTesting) "..." else PocketStrings.settingsDesktopBridgeTest(language),
                                    fontWeight = FontWeight.SemiBold,
                                    color = PrimaryBlue
                                )
                            }

                            if (testStatusText.isNotEmpty()) {
                                Text(
                                    text = testStatusText,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Medium,
                                    color = if (testStatusOk == true) StatusConnected else Color(0xFFEF4444)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun AppUpdateSettingsSection(
    autoCheckUpdates: Boolean,
    onAutoCheckUpdatesChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val updateState by GitHubAppUpdater.state.collectAsState()
    val (installedVersionName, _) = remember(context) {
        GitHubAppUpdater.getInstalledVersionInfo(context)
    }
    var permissionHintVisible by remember { mutableStateOf(false) }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionHeader(
            icon = Icons.Default.SystemUpdate,
            title = PocketStrings.settingsUpdateTitle(language),
            subtitle = "GITHUB • 3-LAYER VERIFIED"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainerLow)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text(
                text = PocketStrings.settingsUpdateSubtitle(language),
                fontSize = 11.sp,
                color = TextSecondary
            )

            Text(
                text = PocketStrings.settingsUpdateCurrentVersion(language, installedVersionName),
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.SemiBold,
                color = TextPrimary
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = PocketStrings.settingsUpdateAutoCheck(language),
                    fontSize = 13.sp,
                    color = TextPrimary,
                    modifier = Modifier.weight(1f)
                )
                Switch(
                    checked = autoCheckUpdates,
                    onCheckedChange = onAutoCheckUpdatesChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = PrimaryBlue,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            when (val current = updateState) {
                is UpdateUiState.Checking -> {
                    Text(
                        text = PocketStrings.settingsUpdateChecking(language),
                        fontSize = 12.sp,
                        color = PrimaryBlue
                    )
                    LinearProgressIndicator(
                        modifier = Modifier.fillMaxWidth(),
                        color = PrimaryBlue,
                        trackColor = SurfaceContainerLowest
                    )
                }

                is UpdateUiState.UpToDate -> {
                    Text(
                        text = PocketStrings.settingsUpdateUpToDate(language, current.currentVersion),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        color = StatusConnected
                    )
                }

                is UpdateUiState.Available -> {
                    Text(
                        text = PocketStrings.settingsUpdateAvailable(language, current.release.tagName),
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = PrimaryBlue
                    )
                    Button(
                        onClick = {
                            permissionHintVisible = false
                            scope.launch {
                                val result = GitHubAppUpdater.downloadAndVerifyUpdate(context, current.release)
                                if (result is UpdateUiState.ReadyToInstall) {
                                    val launched = GitHubAppUpdater.launchInstaller(context, result.apkFile)
                                    permissionHintVisible = !launched
                                }
                            }
                        },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp),
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = PrimaryContainer,
                            contentColor = OnPrimaryContainer
                        )
                    ) {
                        Text(
                            text = PocketStrings.settingsUpdateDownloadInstall(language),
                            fontWeight = FontWeight.Bold
                        )
                    }
                }

                is UpdateUiState.Downloading -> {
                    Text(
                        text = PocketStrings.settingsUpdateDownloading(language, current.progressPercent),
                        fontSize = 12.sp,
                        color = PrimaryBlue
                    )
                    LinearProgressIndicator(
                        progress = { (current.progressPercent.coerceIn(0, 100)) / 100f },
                        modifier = Modifier.fillMaxWidth(),
                        color = PrimaryBlue,
                        trackColor = SurfaceContainerLowest
                    )
                }

                is UpdateUiState.Verifying -> {
                    Text(
                        text = PocketStrings.settingsUpdateVerifying(language),
                        fontSize = 12.sp,
                        color = AccentAmber
                    )
                    LinearProgressIndicator(
                        modifier = Modifier.fillMaxWidth(),
                        color = AccentAmber,
                        trackColor = SurfaceContainerLowest
                    )
                }

                is UpdateUiState.ReadyToInstall -> {
                    Text(
                        text = PocketStrings.settingsUpdateAvailable(language, current.release.tagName),
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = StatusConnected
                    )
                    Button(
                        onClick = {
                            val launched = GitHubAppUpdater.launchInstaller(context, current.apkFile)
                            permissionHintVisible = !launched
                        },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp),
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = PrimaryContainer,
                            contentColor = OnPrimaryContainer
                        )
                    ) {
                        Text(
                            text = PocketStrings.settingsUpdateInstallNow(language),
                            fontWeight = FontWeight.Bold
                        )
                    }
                }

                is UpdateUiState.Error -> {
                    Text(
                        text = PocketStrings.settingsUpdateError(language, current.reason),
                        fontSize = 12.sp,
                        color = Color(0xFFEF4444)
                    )
                }

                is UpdateUiState.Idle -> Unit
            }

            if (permissionHintVisible) {
                Text(
                    text = PocketStrings.settingsUpdateNeedPermission(language),
                    fontSize = 11.sp,
                    color = AccentAmber
                )
            }

            val canCheck = updateState !is UpdateUiState.Checking &&
                updateState !is UpdateUiState.Downloading &&
                updateState !is UpdateUiState.Verifying

            OutlinedButton(
                onClick = {
                    permissionHintVisible = false
                    scope.launch {
                        GitHubAppUpdater.checkForUpdate(context, force = true)
                    }
                },
                enabled = canCheck,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                shape = RoundedCornerShape(10.dp)
            ) {
                Text(
                    text = PocketStrings.settingsUpdateCheckButton(language),
                    fontWeight = FontWeight.SemiBold,
                    color = PrimaryBlue
                )
            }
        }
    }
}

@Composable
fun VoiceInlinePunctuationSettingRow(
    voiceInlinePunctuation: Boolean,
    onVoiceInlinePunctuationChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = PocketStrings.settingsInlinePunctuationTitle(language),
                fontSize = 13.sp,
                fontWeight = FontWeight.Medium,
                color = TextPrimary
            )
            Text(
                text = PocketStrings.settingsInlinePunctuationDesc(language),
                fontSize = 11.sp,
                color = TextSecondary
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Switch(
            checked = voiceInlinePunctuation,
            onCheckedChange = onVoiceInlinePunctuationChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = TextPrimary,
                checkedTrackColor = PrimaryContainer
            )
        )
    }
}

@Composable
fun VoiceSilenceTimeoutSettingRow(
    voiceSilenceTimeoutMs: Int,
    onVoiceSilenceTimeoutMsChange: (Int) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val isManual = voiceSilenceTimeoutMs <= 0
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = PocketStrings.settingsVoiceSilenceTimeoutTitle(language),
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    color = TextPrimary
                )
                Text(
                    text = if (isManual) {
                        PocketStrings.settingsVoiceSilenceManualHint(language)
                    } else {
                        PocketStrings.settingsVoiceSilenceTimeoutDesc(language)
                    },
                    fontSize = 11.sp,
                    color = TextSecondary,
                    lineHeight = 15.sp
                )
            }
            Spacer(modifier = Modifier.width(8.dp))
            Text(
                text = if (isManual) {
                    PocketStrings.settingsVoiceSilenceManual(language)
                } else {
                    String.format(Locale.US, "%.1fs", voiceSilenceTimeoutMs / 1000f)
                },
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                color = if (isManual) CyanAccent else PrimaryBlue
            )
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(8.dp))
                .background(DarkSurfaceVariant)
                .padding(3.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            SegmentButton(
                label = "1.5s",
                subLabel = PocketStrings.settingsVoiceSilenceFast(language),
                isSelected = voiceSilenceTimeoutMs in 1..2250,
                modifier = Modifier.weight(1f)
            ) { onVoiceSilenceTimeoutMsChange(1500) }

            SegmentButton(
                label = "3.0s",
                subLabel = PocketStrings.settingsVoiceSilenceStandard(language),
                isSelected = voiceSilenceTimeoutMs in 2251..4000,
                modifier = Modifier.weight(1f)
            ) { onVoiceSilenceTimeoutMsChange(3000) }

            SegmentButton(
                label = "5.0s",
                subLabel = PocketStrings.settingsVoiceSilenceLong(language),
                isSelected = voiceSilenceTimeoutMs > 4000,
                modifier = Modifier.weight(1f)
            ) { onVoiceSilenceTimeoutMsChange(5000) }

            SegmentButton(
                label = PocketStrings.settingsVoiceSilenceManual(language),
                subLabel = PocketStrings.settingsVoiceSilenceManualSub(language),
                isSelected = isManual,
                modifier = Modifier.weight(1.15f)
            ) { onVoiceSilenceTimeoutMsChange(0) }
        }
    }
}

@Composable
fun GlossaryAndContextSettingsCard(
    glossaryEnabled: Boolean,
    onGlossaryEnabledChange: (Boolean) -> Unit,
    domainContextEnabled: Boolean,
    onDomainContextEnabledChange: (Boolean) -> Unit,
    glossaryKeywords: String,
    onGlossaryKeywordsChange: (String) -> Unit,
    glossaryAliases: String,
    onGlossaryAliasesChange: (String) -> Unit,
    glossaryUpdatedAtSec: Long,
    expanded: Boolean,
    onToggleExpanded: () -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val keywordCount = remember(glossaryKeywords) {
        GlossarySyncHelper.parseKeywords(glossaryKeywords).size
    }
    val aliasCount = remember(glossaryAliases) {
        GlossarySyncHelper.parseAliases(glossaryAliases).size
    }
    val lastUpdatedLabel = remember(glossaryUpdatedAtSec) {
        if (glossaryUpdatedAtSec <= 0L) {
            null
        } else {
            runCatching {
                DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm", Locale.US)
                    .withZone(ZoneId.systemDefault())
                    .format(Instant.ofEpochSecond(glossaryUpdatedAtSec))
            }.getOrNull()
        }
    }

    CollapsibleSettingsCard(
        title = PocketStrings.settingsGlossaryCardTitle(language),
        subtitle = PocketStrings.settingsGlossarySummary(language, keywordCount, aliasCount),
        expanded = expanded,
        onToggle = onToggleExpanded,
        icon = Icons.Default.MenuBook,
        language = language
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = PocketStrings.settingsGlossaryEnableTitle(language),
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    color = TextPrimary
                )
                Text(
                    text = PocketStrings.settingsGlossaryEnableDesc(language),
                    fontSize = 11.sp,
                    color = TextSecondary,
                    lineHeight = 15.sp
                )
            }
            Spacer(modifier = Modifier.width(8.dp))
            Switch(
                checked = glossaryEnabled,
                onCheckedChange = onGlossaryEnabledChange,
                colors = SwitchDefaults.colors(
                    checkedThumbColor = TextPrimary,
                    checkedTrackColor = PrimaryContainer
                )
            )
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(DarkBorder)
        )

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = PocketStrings.settingsDomainContextEnableTitle(language),
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    color = TextPrimary
                )
                Text(
                    text = PocketStrings.settingsDomainContextEnableDesc(language),
                    fontSize = 11.sp,
                    color = TextSecondary,
                    lineHeight = 15.sp
                )
            }
            Spacer(modifier = Modifier.width(8.dp))
            Switch(
                checked = domainContextEnabled,
                onCheckedChange = onDomainContextEnabledChange,
                colors = SwitchDefaults.colors(
                    checkedThumbColor = TextPrimary,
                    checkedTrackColor = PrimaryContainer
                )
            )
        }

        OutlinedTextField(
            value = glossaryKeywords,
            onValueChange = onGlossaryKeywordsChange,
            label = {
                Text(
                    text = PocketStrings.settingsGlossaryKeywordsLabel(language),
                    fontSize = 11.sp
                )
            },
            placeholder = {
                Text(
                    text = PocketStrings.settingsGlossaryKeywordsPlaceholder(language),
                    fontSize = 12.sp,
                    color = TextMuted
                )
            },
            minLines = 1,
            maxLines = 2,
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(8.dp),
            colors = TextFieldDefaults.colors(
                focusedContainerColor = SurfaceContainerLowest,
                unfocusedContainerColor = SurfaceContainerLowest,
                focusedIndicatorColor = PrimaryBlue,
                unfocusedIndicatorColor = DarkBorder,
                focusedTextColor = TextPrimary,
                unfocusedTextColor = TextPrimary,
                focusedLabelColor = PrimaryBlue,
                unfocusedLabelColor = TextSecondary
            )
        )

        OutlinedTextField(
            value = glossaryAliases,
            onValueChange = onGlossaryAliasesChange,
            label = {
                Text(
                    text = PocketStrings.settingsGlossaryAliasesLabel(language),
                    fontSize = 11.sp
                )
            },
            placeholder = {
                Text(
                    text = PocketStrings.settingsGlossaryAliasesPlaceholder(language),
                    fontSize = 12.sp,
                    color = TextMuted
                )
            },
            minLines = 3,
            maxLines = 5,
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(8.dp),
            colors = TextFieldDefaults.colors(
                focusedContainerColor = SurfaceContainerLowest,
                unfocusedContainerColor = SurfaceContainerLowest,
                focusedIndicatorColor = PrimaryBlue,
                unfocusedIndicatorColor = DarkBorder,
                focusedTextColor = TextPrimary,
                unfocusedTextColor = TextPrimary,
                focusedLabelColor = PrimaryBlue,
                unfocusedLabelColor = TextSecondary
            )
        )

        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                text = PocketStrings.settingsGlossarySyncHint(language),
                fontSize = 10.5.sp,
                color = CyanAccent
            )
            if (lastUpdatedLabel != null) {
                Text(
                    text = PocketStrings.settingsGlossaryLastUpdated(language, lastUpdatedLabel),
                    fontSize = 10.sp,
                    fontFamily = FontFamily.Monospace,
                    color = TextMuted
                )
            }
        }
    }
}

@Composable
fun VoiceContinuousDictationSettingRow(
    voiceContinuousDictation: Boolean,
    onVoiceContinuousDictationChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = PocketStrings.settingsVoiceContinuousTitle(language),
                fontSize = 13.sp,
                fontWeight = FontWeight.Medium,
                color = TextPrimary
            )
            Text(
                text = PocketStrings.settingsVoiceContinuousDesc(language),
                fontSize = 11.sp,
                color = TextSecondary,
                lineHeight = 15.sp
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Switch(
            checked = voiceContinuousDictation,
            onCheckedChange = onVoiceContinuousDictationChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = TextPrimary,
                checkedTrackColor = PrimaryContainer
            )
        )
    }
}

@SuppressLint("BatteryLife")
@Composable
fun LockScreenBackgroundSettingsSection(
    showOnLockScreen: Boolean,
    onShowOnLockScreenChange: (Boolean) -> Unit,
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val context = LocalContext.current
    var permRefreshTick by remember { mutableIntStateOf(0) }

    val micPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            HidDeviceService.refreshForegroundServiceType(context)
        }
        permRefreshTick++
    }

    val notifPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) {
        permRefreshTick++
    }

    val hasMicPerm = remember(permRefreshTick) {
        ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    val isIgnoringBatteryOpt = remember(permRefreshTick) {
        val pm = context.getSystemService(Context.POWER_SERVICE) as? PowerManager
        pm?.isIgnoringBatteryOptimizations(context.packageName) == true
    }

    val hasNotifPerm = remember(permRefreshTick) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }
    }

    val grantedCount = listOf(hasMicPerm, isIgnoringBatteryOpt, hasNotifPerm).count { it }
    val allPermissionsGranted = grantedCount == 3
    var permissionsExpanded by remember(allPermissionsGranted) {
        mutableStateOf(!allPermissionsGranted)
    }

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeader(
            icon = Icons.Default.LockOpen,
            title = PocketStrings.settingsLockScreenSectionTitle(language),
            subtitle = "FGS • 2-TIER MIC"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = PocketStrings.settingsLockScreenShowToggleTitle(language),
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = TextPrimary
                    )
                    Text(
                        text = PocketStrings.settingsLockScreenShowToggleDesc(language),
                        fontSize = 11.sp,
                        color = TextSecondary,
                        lineHeight = 15.sp
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Switch(
                    checked = showOnLockScreen,
                    onCheckedChange = onShowOnLockScreenChange,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = TextPrimary,
                        checkedTrackColor = PrimaryContainer
                    )
                )
            }

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(DarkBorder)
            )

            // Compact collapsible 3-permission checklist (auto-collapsed when 3/3 granted, toggleable on tap)
            val permTitle = PocketStrings.settingsPermSummaryTitle(language)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceContainerLowest)
                    .pocketClickable(
                        onClickLabel = PocketStrings.a11yToggleSection(
                            language,
                            permTitle,
                            permissionsExpanded
                        ),
                        enforceMinTouchTarget = true
                    ) { permissionsExpanded = !permissionsExpanded }
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Icon(
                    imageVector = if (allPermissionsGranted) Icons.Default.CheckCircle else Icons.Default.Warning,
                    contentDescription = null,
                    tint = if (allPermissionsGranted) StatusConnected else AccentAmber,
                    modifier = Modifier.size(18.dp)
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = permTitle,
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = TextPrimary
                    )
                    Text(
                        text = if (allPermissionsGranted) {
                            PocketStrings.settingsPermSummaryReady(language, grantedCount, 3)
                        } else {
                            PocketStrings.settingsPermSummaryAction(language, grantedCount, 3)
                        },
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                        color = if (allPermissionsGranted) StatusConnected else AccentAmber
                    )
                }
                Icon(
                    imageVector = if (permissionsExpanded) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                    contentDescription = null,
                    tint = if (permissionsExpanded) PrimaryBlue else TextMuted,
                    modifier = Modifier.size(18.dp)
                )
            }

            AnimatedVisibility(
                visible = permissionsExpanded,
                enter = expandVertically() + fadeIn(),
                exit = shrinkVertically() + fadeOut()
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PermissionChecklistRow(
                        label = PocketStrings.settingsPermMicLabel(language),
                        granted = hasMicPerm,
                        language = language,
                        onRequest = {
                            micPermLauncher.launch(Manifest.permission.RECORD_AUDIO)
                        }
                    )

                    PermissionChecklistRow(
                        label = PocketStrings.settingsPermBatteryLabel(language),
                        granted = isIgnoringBatteryOpt,
                        language = language,
                        onRequest = {
                            runCatching {
                                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                                    data = Uri.parse("package:${context.packageName}")
                                }
                                context.startActivity(intent)
                            }.onFailure {
                                runCatching {
                                    context.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                                }
                            }
                            permRefreshTick++
                        }
                    )

                    PermissionChecklistRow(
                        label = PocketStrings.settingsPermNotifLabel(language),
                        granted = hasNotifPerm,
                        language = language,
                        onRequest = {
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                                notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                            }
                        }
                    )

                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(SurfaceContainerLowest)
                            .border(1.dp, AccentAmber.copy(alpha = 0.4f), RoundedCornerShape(8.dp))
                            .padding(10.dp)
                    ) {
                        Text(
                            text = PocketStrings.settingsHyperOsTip(language),
                            fontSize = 11.sp,
                            color = TextSecondary,
                            lineHeight = 15.sp
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun PermissionChecklistRow(
    label: String,
    granted: Boolean,
    language: AppLanguage,
    onRequest: () -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Row(
            modifier = Modifier.weight(1f),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Icon(
                imageVector = if (granted) Icons.Default.CheckCircle else Icons.Default.Warning,
                contentDescription = null,
                tint = if (granted) StatusConnected else AccentAmber,
                modifier = Modifier.size(18.dp)
            )
            Text(
                text = label,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                color = TextPrimary
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        if (granted) {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .background(StatusConnected.copy(alpha = 0.16f))
                    .padding(horizontal = 8.dp, vertical = 4.dp)
            ) {
                Text(
                    text = PocketStrings.settingsPermReady(language),
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Bold,
                    color = StatusConnected
                )
            }
        } else {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .background(PrimaryContainer)
                    .pocketClickable(
                        onClickLabel = "${PocketStrings.settingsPermGrantBtn(language)}: $label",
                        enforceMinTouchTarget = true,
                        onClick = onRequest
                    )
                    .padding(horizontal = 10.dp, vertical = 6.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = PocketStrings.settingsPermGrantBtn(language),
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                    color = OnPrimaryContainer
                )
            }
        }
    }
}

@Composable
fun UsageStatsSettingsSection(
    language: AppLanguage = AppLanguage.ENGLISH
) {
    val context = LocalContext.current
    val stats by UsageStatsStore.stats.collectAsState()
    val phoneSnap by DeviceTelemetryTracker.snapshot.collectAsState()
    val pcSnap by BluetoothVoiceBridge.pcTelemetry.collectAsState()
    val isVi = language == AppLanguage.VIETNAMESE

    LaunchedEffect(Unit) {
        UsageStatsStore.init(context)
        while (true) {
            DeviceTelemetryTracker.sample(context)
            delay(5_000L)
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionHeader(
            icon = Icons.Default.Assessment,
            title = PocketStrings.settingsStatsSectionTitle(language),
            subtitle = "LOCAL ONLY • ROI"
        )

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // 1. Live Phone RAM & Battery Card
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(SurfaceContainerLowest)
                    .border(1.dp, DarkBorder, RoundedCornerShape(10.dp))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Text(
                    text = PocketStrings.settingsStatsPhoneLabel(language),
                    fontSize = 10.sp,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold,
                    color = CyanAccent
                )
                val p = phoneSnap
                if (p != null) {
                    val batText = buildString {
                        append("${p.batteryPct}%")
                        if (p.charging) {
                            append(if (isVi) " (Đang sạc)" else " (Charging)")
                        } else if (p.batteryDrainPerHr != null) {
                            append(String.format(Locale.US, " • %.1f%%/h", p.batteryDrainPerHr))
                        } else {
                            append(if (isVi) " • Đang đo mức hao..." else " • Measuring drain...")
                        }
                        if (p.batteryTempC > 0f) {
                            append(String.format(Locale.US, " • %.1f°C", p.batteryTempC))
                        }
                    }
                    val ramText = String.format(
                        Locale.US,
                        "App: %.1f MB  |  OS: %.1f / %.1f GB (%.0f%%)",
                        p.appRamMb,
                        p.sysRamUsedGb,
                        p.sysRamTotalGb,
                        p.sysRamUsedPct
                    )
                    Text(text = "Pin: $batText", fontSize = 12.sp, color = TextPrimary, fontFamily = FontFamily.Monospace)
                    Text(text = "RAM: $ramText", fontSize = 11.sp, color = TextSecondary, fontFamily = FontFamily.Monospace)
                } else {
                    Text(
                        text = if (isVi) "Đang đọc cảm biến pin & RAM..." else "Sampling battery & RAM...",
                        fontSize = 11.sp,
                        color = TextMuted
                    )
                }
            }

            // 2. Live Connected Laptop / PC Card
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(SurfaceContainerLowest)
                    .border(1.dp, DarkBorder, RoundedCornerShape(10.dp))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Text(
                    text = PocketStrings.settingsStatsLaptopLabel(language),
                    fontSize = 10.sp,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold,
                    color = PrimaryBlue
                )
                val pc = pcSnap
                if (pc != null) {
                    val pcBat = if (pc.batteryPct >= 0) {
                        val suffix = if (pc.charging) " (AC)" else ""
                        "${pc.batteryPct}%$suffix"
                    } else {
                        if (isVi) "Nguồn điện trực tiếp" else "AC Power"
                    }
                    Text(
                        text = String.format(
                            Locale.US,
                            "Pin: %s  |  App RAM: %.0f MB  |  OS RAM: %.0f%%",
                            pcBat,
                            pc.appRamMb,
                            pc.sysRamUsedPct
                        ),
                        fontSize = 11.sp,
                        color = TextPrimary,
                        fontFamily = FontFamily.Monospace
                    )
                    Text(
                        text = "Tiny AI: ${pc.tinyAiMode.uppercase(Locale.ROOT)}",
                        fontSize = 11.sp,
                        color = TextSecondary,
                        fontFamily = FontFamily.Monospace
                    )
                } else {
                    Text(
                        text = if (isVi) "Kết nối Bluetooth tới PocketHID Desktop để xem RAM & Pin laptop" else "Connect Bluetooth to PocketHID Desktop to view laptop RAM & battery",
                        fontSize = 11.sp,
                        color = TextMuted
                    )
                }
            }

            // 3. Usage & Productivity ROI Table (Today / 7 Days / All-Time)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(SurfaceContainerLowest)
                    .padding(10.dp),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                StatsBucketColumn(
                    title = if (isVi) "HÔM NAY" else "TODAY",
                    words = stats.today.wordsCount,
                    activeStr = UsageStatsStore.formatDuration(stats.today.activeSeconds),
                    savedMin = stats.today.estimatedMinutesSaved,
                    isVi = isVi,
                    modifier = Modifier.weight(1f)
                )
                StatsBucketColumn(
                    title = if (isVi) "7 NGÀY" else "7 DAYS",
                    words = stats.last7Days.wordsCount,
                    activeStr = UsageStatsStore.formatDuration(stats.last7Days.activeSeconds),
                    savedMin = stats.last7Days.estimatedMinutesSaved,
                    isVi = isVi,
                    modifier = Modifier.weight(1f)
                )
                StatsBucketColumn(
                    title = if (isVi) "TỔNG CỘNG" else "ALL TIME",
                    words = stats.allTime.wordsCount,
                    activeStr = UsageStatsStore.formatDuration(stats.allTime.activeSeconds),
                    savedMin = stats.allTime.estimatedMinutesSaved,
                    isVi = isVi,
                    modifier = Modifier.weight(1f)
                )
            }

            OutlinedButton(
                onClick = { UsageStatsStore.reset() },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                shape = RoundedCornerShape(10.dp)
            ) {
                Text(
                    text = PocketStrings.settingsStatsResetBtn(language),
                    fontWeight = FontWeight.SemiBold,
                    color = TextSecondary
                )
            }
        }
    }
}

@Composable
private fun StatsBucketColumn(
    title: String,
    words: Long,
    activeStr: String,
    savedMin: Float,
    isVi: Boolean,
    modifier: Modifier = Modifier
) {
    Column(
        modifier = modifier,
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(3.dp)
    ) {
        Text(
            text = title,
            fontSize = 9.sp,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
            color = TextMuted
        )
        Text(
            text = String.format(Locale.US, "+%.1fm", savedMin),
            fontSize = 14.sp,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
            color = StatusConnected
        )
        Text(
            text = if (isVi) "$words từ" else "$words words",
            fontSize = 10.sp,
            color = TextPrimary
        )
        Text(
            text = activeStr,
            fontSize = 10.sp,
            fontFamily = FontFamily.Monospace,
            color = TextSecondary
        )
    }
}
