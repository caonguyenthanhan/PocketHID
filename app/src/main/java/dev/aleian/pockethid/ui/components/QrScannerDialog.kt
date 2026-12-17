package dev.aleian.pockethid.ui.components

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.NotFoundException
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.GlobalHistogramBinarizer
import com.google.zxing.common.HybridBinarizer
import dev.aleian.pockethid.audio.AudioEvent
import dev.aleian.pockethid.audio.AudioFeedbackManager
import dev.aleian.pockethid.bridge.DesktopPairingPayload
import dev.aleian.pockethid.bridge.DesktopQrPairing
import dev.aleian.pockethid.bridge.QrPairingParseResult
import dev.aleian.pockethid.haptic.HapticEvent
import dev.aleian.pockethid.haptic.HapticFeedbackManager
import dev.aleian.pockethid.model.AppLanguage
import dev.aleian.pockethid.model.PocketStrings
import dev.aleian.pockethid.model.SettingsRepository
import dev.aleian.pockethid.ui.theme.AccentAmber
import dev.aleian.pockethid.ui.theme.CyanAccent
import dev.aleian.pockethid.ui.theme.DarkBg
import dev.aleian.pockethid.ui.theme.DarkBorder
import dev.aleian.pockethid.ui.theme.DarkSurface
import dev.aleian.pockethid.ui.theme.ErrorContainer
import dev.aleian.pockethid.ui.theme.OnPrimaryContainer
import dev.aleian.pockethid.ui.theme.PrimaryBlue
import dev.aleian.pockethid.ui.theme.PrimaryContainer
import dev.aleian.pockethid.ui.theme.SurfaceContainer
import dev.aleian.pockethid.ui.theme.SurfaceContainerLowest
import dev.aleian.pockethid.ui.theme.TextPrimary
import dev.aleian.pockethid.ui.theme.TextSecondary
import kotlinx.coroutines.delay
import java.util.EnumMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

private const val TAG = "QrScannerDialog"

/**
 * 100% offline, zero-Play-Services CameraX + ZXing Core QR Scanner modal for PocketHID PC pairing.
 * Requests [Manifest.permission.CAMERA] strictly on demand when opened and unbinds CameraX +
 * shuts down the analyzer thread cleanly on dismissal.
 */
@Composable
fun QrScannerDialog(
    language: AppLanguage,
    onDismiss: () -> Unit,
    onPaired: (DesktopPairingPayload) -> Unit
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val currentOnPaired by rememberUpdatedState(onPaired)
    val currentLanguage by rememberUpdatedState(language)

    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
        )
    }
    var hasRequestedPermission by remember { mutableStateOf(false) }

    val cameraPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        hasCameraPermission = granted
    }

    // Re-check camera permission if user returns from Android App Settings
    DisposableEffect(lifecycleOwner, context) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                hasCameraPermission = ContextCompat.checkSelfPermission(
                    context,
                    Manifest.permission.CAMERA
                ) == PackageManager.PERMISSION_GRANTED
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }

    LaunchedEffect(Unit) {
        if (!hasCameraPermission && !hasRequestedPermission) {
            hasRequestedPermission = true
            cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(
            usePlatformDefaultWidth = false,
            dismissOnBackPress = true,
            dismissOnClickOutside = false
        )
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black)
        ) {
            if (hasCameraPermission) {
                QrCameraPreviewContent(
                    language = currentLanguage,
                    onDismiss = onDismiss,
                    onPaired = { payload -> currentOnPaired(payload) }
                )
            } else {
                QrPermissionDeniedContent(
                    language = currentLanguage,
                    onRequestPermission = {
                        cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                    },
                    onOpenAppSettings = {
                        val intent = Intent(
                            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            Uri.fromParts("package", context.packageName, null)
                        )
                        runCatching { context.startActivity(intent) }
                    },
                    onDismiss = onDismiss
                )
            }
        }
    }
}

@Composable
private fun QrCameraPreviewContent(
    language: AppLanguage,
    onDismiss: () -> Unit,
    onPaired: (DesktopPairingPayload) -> Unit
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val currentOnPaired by rememberUpdatedState(onPaired)
    val currentLanguage by rememberUpdatedState(language)

    val hasDispatchedResult = remember { AtomicBoolean(false) }
    var invalidBannerText by remember { mutableStateOf<String?>(null) }
    var invalidBannerNonce by remember { mutableIntStateOf(0) }
    var cameraInitError by remember { mutableStateOf<String?>(null) }

    val previewView = remember(context) {
        PreviewView(context).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
        }
    }

    // Auto-clear invalid QR banner after 3 seconds
    LaunchedEffect(invalidBannerNonce) {
        if (invalidBannerNonce > 0 && invalidBannerText != null) {
            delay(3_000L)
            invalidBannerText = null
        }
    }

    DisposableEffect(lifecycleOwner, previewView) {
        val analysisExecutor = Executors.newSingleThreadExecutor { runnable ->
            Thread(runnable, "PocketHID-QR-Analyzer").apply { isDaemon = true }
        }
        val mainExecutor = ContextCompat.getMainExecutor(context)
        val qrReader = createQrReader()
        var boundProvider: ProcessCameraProvider? = null
        var isDisposed = false

        val providerFuture = ProcessCameraProvider.getInstance(context)
        providerFuture.addListener(
            {
                if (isDisposed) return@addListener
                try {
                    val cameraProvider = providerFuture.get()
                    if (isDisposed) {
                        cameraProvider.unbindAll()
                        return@addListener
                    }
                    boundProvider = cameraProvider

                    val previewUseCase = Preview.Builder().build().also { preview ->
                        preview.surfaceProvider = previewView.surfaceProvider
                    }

                    val analysisUseCase = ImageAnalysis.Builder()
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()

                    analysisUseCase.setAnalyzer(analysisExecutor) { imageProxy ->
                        if (hasDispatchedResult.get() || isDisposed) {
                            imageProxy.close()
                            return@setAnalyzer
                        }
                        val decodedText = decodeQrFromImageProxy(imageProxy, qrReader)
                        if (decodedText != null && !isDisposed) {
                            when (val parsed = DesktopQrPairing.parse(decodedText)) {
                                is QrPairingParseResult.Valid -> {
                                    if (hasDispatchedResult.compareAndSet(false, true)) {
                                        mainExecutor.execute {
                                            if (!isDisposed) {
                                                AudioFeedbackManager.play(AudioEvent.CONNECTED)
                                                if (SettingsRepository.settings.value.hapticsEnabled) {
                                                    HapticFeedbackManager.play(HapticEvent.CONNECTED)
                                                }
                                                currentOnPaired(parsed.payload)
                                            }
                                        }
                                    }
                                }
                                is QrPairingParseResult.Invalid -> {
                                    mainExecutor.execute {
                                        if (!isDisposed && !hasDispatchedResult.get()) {
                                            invalidBannerText = PocketStrings.qrInvalidBanner(
                                                currentLanguage,
                                                parsed.reason
                                            )
                                            invalidBannerNonce++
                                        }
                                    }
                                }
                            }
                        }
                    }

                    val selector = when {
                        cameraProvider.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA) ->
                            CameraSelector.DEFAULT_BACK_CAMERA
                        cameraProvider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA) ->
                            CameraSelector.DEFAULT_FRONT_CAMERA
                        else -> null
                    }

                    if (selector == null) {
                        cameraInitError = PocketStrings.qrCameraInitError(
                            currentLanguage,
                            "No camera sensor detected"
                        )
                    } else {
                        cameraProvider.unbindAll()
                        cameraProvider.bindToLifecycle(
                            lifecycleOwner,
                            selector,
                            previewUseCase,
                            analysisUseCase
                        )
                    }
                } catch (e: Exception) {
                    Log.e(TAG, "Failed to bind CameraX QR scanner", e)
                    if (!isDisposed) {
                        cameraInitError = PocketStrings.qrCameraInitError(
                            currentLanguage,
                            e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName
                        )
                    }
                }
            },
            mainExecutor
        )

        onDispose {
            isDisposed = true
            runCatching { boundProvider?.unbindAll() }
            runCatching { analysisExecutor.shutdown() }
        }
    }

    Box(modifier = Modifier.fillMaxSize()) {
        // Live CameraX Preview
        AndroidView(
            factory = { previewView },
            modifier = Modifier.fillMaxSize()
        )

        // Centered glowing Cyan QR reticle + translucent scrim
        QrScanFrameOverlay(modifier = Modifier.fillMaxSize())

        // Top Bar: Title + Close button
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.TopCenter)
                .background(
                    Brush.verticalGradient(
                        colors = listOf(
                            Color.Black.copy(alpha = 0.78f),
                            Color.Transparent
                        )
                    )
                )
                .statusBarsPadding()
                .padding(horizontal = 16.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.weight(1f)
            ) {
                Box(
                    modifier = Modifier
                        .size(36.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(CyanAccent.copy(alpha = 0.16f))
                        .border(1.dp, CyanAccent.copy(alpha = 0.6f), RoundedCornerShape(10.dp)),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        imageVector = Icons.Default.QrCodeScanner,
                        contentDescription = null,
                        tint = CyanAccent,
                        modifier = Modifier.size(20.dp)
                    )
                }
                Column {
                    Text(
                        text = PocketStrings.qrScannerTitle(language),
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Bold,
                        color = TextPrimary
                    )
                    Text(
                        text = "100% OFFLINE • ZERO CLOUD",
                        fontSize = 10.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.SemiBold,
                        color = CyanAccent
                    )
                }
            }

            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(DarkSurface.copy(alpha = 0.85f))
                    .border(1.dp, DarkBorder, CircleShape)
                    .pocketClickable(
                        onClickLabel = PocketStrings.qrClose(language),
                        enforceMinTouchTarget = true,
                        onClick = onDismiss
                    ),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = Icons.Default.Close,
                    contentDescription = PocketStrings.qrClose(language),
                    tint = TextPrimary,
                    modifier = Modifier.size(22.dp)
                )
            }
        }

        // Bottom Panel: Invalid-QR / Error banner + Instructions
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.BottomCenter)
                .background(
                    Brush.verticalGradient(
                        colors = listOf(
                            Color.Transparent,
                            Color.Black.copy(alpha = 0.86f)
                        )
                    )
                )
                .navigationBarsPadding()
                .padding(horizontal = 20.dp, vertical = 20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            AnimatedVisibility(
                visible = cameraInitError != null,
                enter = fadeIn(),
                exit = fadeOut()
            ) {
                cameraInitError?.let { errText ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(ErrorContainer.copy(alpha = 0.85f))
                            .border(1.dp, Color(0xFFEF4444), RoundedCornerShape(10.dp))
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.WarningAmber,
                            contentDescription = null,
                            tint = TextPrimary,
                            modifier = Modifier.size(18.dp)
                        )
                        Text(
                            text = errText,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            color = TextPrimary
                        )
                    }
                }
            }

            AnimatedVisibility(
                visible = invalidBannerText != null,
                enter = fadeIn(),
                exit = fadeOut()
            ) {
                invalidBannerText?.let { bannerMsg ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(DarkSurface.copy(alpha = 0.92f))
                            .border(1.dp, AccentAmber, RoundedCornerShape(10.dp))
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.WarningAmber,
                            contentDescription = null,
                            tint = AccentAmber,
                            modifier = Modifier.size(18.dp)
                        )
                        Text(
                            text = bannerMsg,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = AccentAmber
                        )
                    }
                }
            }

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(SurfaceContainerLowest.copy(alpha = 0.88f))
                    .border(1.dp, DarkBorder, RoundedCornerShape(12.dp))
                    .padding(horizontal = 16.dp, vertical = 12.dp)
            ) {
                Text(
                    text = PocketStrings.qrScannerInstruction(language),
                    fontSize = 13.sp,
                    color = TextPrimary,
                    textAlign = TextAlign.Center,
                    lineHeight = 18.sp,
                    modifier = Modifier.fillMaxWidth()
                )
            }
        }
    }
}

@Composable
private fun QrScanFrameOverlay(modifier: Modifier = Modifier) {
    val infiniteTransition = rememberInfiniteTransition(label = "qr_scan_line")
    val scanLineFraction by infiniteTransition.animateFloat(
        initialValue = 0.06f,
        targetValue = 0.94f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 2_200, easing = LinearEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "qr_scan_line_y"
    )

    Canvas(modifier = modifier) {
        val frameSize = minOf(size.width, size.height) * 0.68f
        val clampedSize = frameSize.coerceIn(220.dp.toPx(), 300.dp.toPx())
        val left = (size.width - clampedSize) / 2f
        val top = (size.height - clampedSize) / 2f
        val right = left + clampedSize
        val bottom = top + clampedSize

        val scrimColor = Color.Black.copy(alpha = 0.56f)
        // Top, bottom, left, right translucent scrim panels around clear scan window
        drawRect(scrimColor, topLeft = Offset.Zero, size = Size(size.width, top))
        drawRect(scrimColor, topLeft = Offset(0f, bottom), size = Size(size.width, size.height - bottom))
        drawRect(scrimColor, topLeft = Offset(0f, top), size = Size(left, clampedSize))
        drawRect(scrimColor, topLeft = Offset(right, top), size = Size(size.width - right, clampedSize))

        // Subtle inner border
        drawRect(
            color = CyanAccent.copy(alpha = 0.28f),
            topLeft = Offset(left, top),
            size = Size(clampedSize, clampedSize),
            style = androidx.compose.ui.graphics.drawscope.Stroke(width = 1.dp.toPx())
        )

        // Glowing Cyan corner brackets
        val cornerLen = 30.dp.toPx()
        val glowStroke = 6.dp.toPx()
        val coreStroke = 3.dp.toPx()

        fun drawCorners(color: Color, strokeWidth: Float) {
            // Top-left
            drawLine(color, Offset(left, top), Offset(left + cornerLen, top), strokeWidth, StrokeCap.Round)
            drawLine(color, Offset(left, top), Offset(left, top + cornerLen), strokeWidth, StrokeCap.Round)
            // Top-right
            drawLine(color, Offset(right - cornerLen, top), Offset(right, top), strokeWidth, StrokeCap.Round)
            drawLine(color, Offset(right, top), Offset(right, top + cornerLen), strokeWidth, StrokeCap.Round)
            // Bottom-left
            drawLine(color, Offset(left, bottom - cornerLen), Offset(left, bottom), strokeWidth, StrokeCap.Round)
            drawLine(color, Offset(left, bottom), Offset(left + cornerLen, bottom), strokeWidth, StrokeCap.Round)
            // Bottom-right
            drawLine(color, Offset(right - cornerLen, bottom), Offset(right, bottom), strokeWidth, StrokeCap.Round)
            drawLine(color, Offset(right, bottom - cornerLen), Offset(right, bottom), strokeWidth, StrokeCap.Round)
        }

        drawCorners(CyanAccent.copy(alpha = 0.30f), glowStroke)
        drawCorners(CyanAccent, coreStroke)

        // Animated horizontal laser sweep line inside scan window
        val lineY = top + clampedSize * scanLineFraction
        val padX = 12.dp.toPx()
        drawLine(
            brush = Brush.horizontalGradient(
                colors = listOf(
                    Color.Transparent,
                    CyanAccent.copy(alpha = 0.85f),
                    Color.Transparent
                ),
                startX = left + padX,
                endX = right - padX
            ),
            start = Offset(left + padX, lineY),
            end = Offset(right - padX, lineY),
            strokeWidth = 2.5.dp.toPx(),
            cap = StrokeCap.Round
        )
    }
}

@Composable
private fun QrPermissionDeniedContent(
    language: AppLanguage,
    onRequestPermission: () -> Unit,
    onOpenAppSettings: () -> Unit,
    onDismiss: () -> Unit
) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(DarkBg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(20.dp)
    ) {
        // Top-right Close Button
        Box(
            modifier = Modifier
                .align(Alignment.TopEnd)
                .clip(CircleShape)
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, CircleShape)
                .pocketClickable(
                    onClickLabel = PocketStrings.qrClose(language),
                    enforceMinTouchTarget = true,
                    onClick = onDismiss
                ),
            contentAlignment = Alignment.Center
        ) {
            Icon(
                imageVector = Icons.Default.Close,
                contentDescription = PocketStrings.qrClose(language),
                tint = TextPrimary,
                modifier = Modifier.size(22.dp)
            )
        }

        Column(
            modifier = Modifier
                .align(Alignment.Center)
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(SurfaceContainer)
                .border(1.dp, DarkBorder, RoundedCornerShape(16.dp))
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Box(
                modifier = Modifier
                    .size(56.dp)
                    .clip(CircleShape)
                    .background(CyanAccent.copy(alpha = 0.16f))
                    .border(1.dp, CyanAccent.copy(alpha = 0.5f), CircleShape),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = Icons.Default.CameraAlt,
                    contentDescription = null,
                    tint = CyanAccent,
                    modifier = Modifier.size(28.dp)
                )
            }

            Text(
                text = PocketStrings.qrCameraPermissionTitle(language),
                fontSize = 17.sp,
                fontWeight = FontWeight.Bold,
                color = TextPrimary,
                textAlign = TextAlign.Center
            )

            Text(
                text = PocketStrings.qrCameraPermissionDesc(language),
                fontSize = 13.sp,
                color = TextSecondary,
                textAlign = TextAlign.Center,
                lineHeight = 19.sp
            )

            Spacer(modifier = Modifier.height(4.dp))

            Button(
                onClick = onRequestPermission,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                shape = RoundedCornerShape(10.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = PrimaryContainer,
                    contentColor = OnPrimaryContainer
                )
            ) {
                Icon(
                    imageVector = Icons.Default.CameraAlt,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp)
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = PocketStrings.qrCameraPermissionRetry(language),
                    fontWeight = FontWeight.Bold
                )
            }

            OutlinedButton(
                onClick = onOpenAppSettings,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                shape = RoundedCornerShape(10.dp)
            ) {
                Text(
                    text = PocketStrings.qrCameraOpenSettings(language),
                    fontWeight = FontWeight.SemiBold,
                    color = PrimaryBlue
                )
            }

            OutlinedButton(
                onClick = onDismiss,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                shape = RoundedCornerShape(10.dp)
            ) {
                Text(
                    text = PocketStrings.qrClose(language),
                    fontWeight = FontWeight.Medium,
                    color = TextSecondary
                )
            }
        }
    }
}

private fun createQrReader(): MultiFormatReader {
    val hints = EnumMap<DecodeHintType, Any>(DecodeHintType::class.java).apply {
        put(DecodeHintType.POSSIBLE_FORMATS, listOf(BarcodeFormat.QR_CODE))
        put(DecodeHintType.CHARACTER_SET, "UTF-8")
        put(DecodeHintType.TRY_HARDER, true)
    }
    return MultiFormatReader().apply {
        setHints(hints)
    }
}

private fun decodeQrFromImageProxy(
    imageProxy: ImageProxy,
    reader: MultiFormatReader
): String? {
    return try {
        val width = imageProxy.width
        val height = imageProxy.height
        if (width <= 0 || height <= 0 || imageProxy.planes.isEmpty()) {
            return null
        }

        val yPlane = imageProxy.planes[0]
        val yBytes = extractContiguousLumaPlane(
            plane = yPlane,
            width = width,
            height = height
        ) ?: return null

        val source = PlanarYUVLuminanceSource(
            yBytes,
            width,
            height,
            0,
            0,
            width,
            height,
            false
        )

        tryDecodeLuminance(source, reader)
            ?: run {
                // Fallback for sensor orientations rotated 90/270 degrees
                val rotation = imageProxy.imageInfo.rotationDegrees
                if (rotation == 90 || rotation == 270) {
                    val rotatedBytes = rotateLuma90Clockwise(yBytes, width, height)
                    val rotatedSource = PlanarYUVLuminanceSource(
                        rotatedBytes,
                        height,
                        width,
                        0,
                        0,
                        height,
                        width,
                        false
                    )
                    tryDecodeLuminance(rotatedSource, reader)
                } else {
                    null
                }
            }
    } catch (e: Exception) {
        Log.d(TAG, "Frame QR decode skipped: ${e.javaClass.simpleName}")
        null
    } finally {
        reader.reset()
        imageProxy.close()
    }
}

private fun tryDecodeLuminance(
    source: PlanarYUVLuminanceSource,
    reader: MultiFormatReader
): String? {
    val attempts = listOf(
        BinaryBitmap(HybridBinarizer(source)),
        BinaryBitmap(GlobalHistogramBinarizer(source)),
        BinaryBitmap(HybridBinarizer(source.invert()))
    )
    for (bitmap in attempts) {
        try {
            val result = reader.decodeWithState(bitmap)
            if (result != null && result.text.isNotBlank()) {
                return result.text
            }
        } catch (_: NotFoundException) {
            // Try next binarizer / orientation
        } finally {
            reader.reset()
        }
    }
    return null
}

private fun extractContiguousLumaPlane(
    plane: ImageProxy.PlaneProxy,
    width: Int,
    height: Int
): ByteArray? {
    val buffer = plane.buffer
    val rowStride = plane.rowStride
    val pixelStride = plane.pixelStride
    if (width <= 0 || height <= 0 || rowStride < width) return null

    val out = ByteArray(width * height)
    val dup = buffer.duplicate()
    dup.rewind()

    if (pixelStride == 1 && rowStride == width) {
        if (dup.remaining() < out.size) return null
        dup.get(out, 0, out.size)
        return out
    }

    val rowBuffer = ByteArray(rowStride)
    for (row in 0 until height) {
        val rowStart = row * rowStride
        if (rowStart >= dup.limit()) return null
        dup.position(rowStart)
        val readable = minOf(rowStride, dup.remaining())
        if (readable < (width - 1) * pixelStride + 1) return null
        dup.get(rowBuffer, 0, readable)
        val outOffset = row * width
        if (pixelStride == 1) {
            System.arraycopy(rowBuffer, 0, out, outOffset, width)
        } else {
            for (col in 0 until width) {
                out[outOffset + col] = rowBuffer[col * pixelStride]
            }
        }
    }
    return out
}

private fun rotateLuma90Clockwise(
    src: ByteArray,
    width: Int,
    height: Int
): ByteArray {
    val dst = ByteArray(width * height)
    for (y in 0 until height) {
        val rowOffset = y * width
        val dstCol = height - 1 - y
        for (x in 0 until width) {
            dst[x * height + dstCol] = src[rowOffset + x]
        }
    }
    return dst
}
