// The code for a new device as a picture, and the camera that reads one, after the Mac's
// Scan.swift. The camera is on only while its sheet is open. What it sees is looked at here,
// and never kept or sent.
package dev.groot.android

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.util.Size as Pixels
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.view.CameraController
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.EncodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.BitMatrix
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import com.google.zxing.qrcode.QRCodeWriter
import java.util.concurrent.Executors

object Codes {
    /** What every code begins with: any other picture held to the camera is passed over. */
    const val PREFIX = "groot-"

    /** One bit for each dot. */
    fun picture(code: String): BitMatrix =
        QRCodeWriter().encode(code, BarcodeFormat.QR_CODE, 0, 0, mapOf(EncodeHintType.MARGIN to 0))

    /** The code in a picture, given how light each point of it is, row by row. */
    fun read(light: ByteArray, rowLength: Int, width: Int, height: Int): String? {
        val source = PlanarYUVLuminanceSource(light, rowLength, height, 0, 0, width, height, false)
        return try {
            QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source)), mapOf(DecodeHintType.TRY_HARDER to true)).text
                .takeIf { it.startsWith(PREFIX) }
        } catch (_: ReaderException) {
            null
        }
    }
}

/** The code as another device's camera reads it: black on white, in the dark too. As large as
 * there is room for: a computer's camera sees less than a phone's. */
@Composable
fun CodePicture(code: String) {
    val dots = remember(code) { Codes.picture(code) }
    Canvas(
        Modifier.widthIn(max = 360.dp).fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(Metrics.fieldRadius))
            .background(Color.White).padding(14.dp).semantics { contentDescription = "The code, for a camera" },
    ) {
        val side = size.width / dots.width
        for (x in 0 until dots.width) for (y in 0 until dots.height) {
            // A little larger, so that no light shows between two of them.
            if (dots[x, y]) drawRect(Color.Black, Offset(x * side, y * side), Size(side + 0.5f, side + 0.5f))
        }
    }
}

fun hasCamera(context: Context) = context.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)

/** The sheet with the camera. `found` gets the first code of Groot's that is held to it. */
@Composable
fun CodeScanner(found: (String) -> Unit, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val isGranted = { ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED }
    var isAllowed by remember { mutableStateOf(isGranted()) }
    var isRefused by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(RequestPermission()) { allowed ->
        isAllowed = allowed
        isRefused = !allowed
    }
    LaunchedEffect(Unit) { if (!isAllowed) ask.launch(Manifest.permission.CAMERA) }
    // It may have been allowed in Android's settings meanwhile.
    LifecycleResumeEffect(Unit) {
        isAllowed = isGranted()
        onPauseOrDispose {}
    }
    GrootForm(
        "Scan the code", "Choose Add a Device on the other device. Hold its code to the camera, close enough to fill the picture.",
        onDismiss,
        foot = {
            Buttons {
                if (isRefused && !isAllowed) GrootButton("Open Settings") {
                    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
                }
                GrootButton("Cancel", onClick = onDismiss)
            }
        },
    ) {
        if (isAllowed) CameraPicture(found)
        else if (isRefused) Detail("Groot may not use the camera.", color = Palette.current.problem)
    }
}

@Composable
private fun CameraPicture(found: (String) -> Unit) {
    val (context, owner) = LocalContext.current to LocalLifecycleOwner.current
    val take by rememberUpdatedState(found)
    val looking = remember { Executors.newSingleThreadExecutor() }
    val camera = remember {
        LifecycleCameraController(context).apply {
            val hasBack = context.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA)
            cameraSelector = if (hasBack) CameraSelector.DEFAULT_BACK_CAMERA else CameraSelector.DEFAULT_FRONT_CAMERA
            setEnabledUseCases(CameraController.IMAGE_ANALYSIS)
            // The code is made of many small dots.
            imageAnalysisResolutionSelector = ResolutionSelector.Builder().setResolutionStrategy(
                ResolutionStrategy(Pixels(1280, 720), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)).build()
        }
    }
    DisposableEffect(owner) {
        var isFound = false
        camera.setImageAnalysisAnalyzer(looking) { picture ->
            val code = picture.use(::codeIn) ?: return@setImageAnalysisAnalyzer
            ContextCompat.getMainExecutor(context).execute {
                if (!isFound) take(code)
                isFound = true
            }
        }
        camera.bindToLifecycle(owner)
        onDispose {
            isFound = true
            camera.unbind()
            looking.shutdown()
        }
    }
    AndroidView(
        { PreviewView(it).apply {
            // The other way of showing it has no round corners.
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            keepScreenOn = true
            controller = camera
        } },
        Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(Metrics.fieldRadius)).background(Palette.current.wash)
            .semantics { contentDescription = "What the camera sees" },
    )
}

private fun codeIn(picture: ImageProxy): String? {
    // The first plane is how light it is. Its last row may end where the picture does.
    val plane = picture.planes[0]
    val light = ByteArray(plane.rowStride * picture.height)
    plane.buffer.get(light, 0, minOf(light.size, plane.buffer.remaining()))
    return Codes.read(light, plane.rowStride, picture.width, picture.height)
}
