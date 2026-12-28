// Groot's seedling, drawn as on the Mac (clients/macos/Sources/Seedling.swift): the same
// parts at the same places on a 48-point square, and the same movements. Its leaves say
// what Groot is doing.
package dev.groot.android

import android.provider.Settings
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin

enum class SeedlingState { IDLE, LISTENING, THINKING, SPEAKING, ERROR, STOPPED }

/** What every seedling on screen shows. */
class SeedlingModel {
    var state by mutableStateOf(SeedlingState.IDLE)
    /** Microphone loudness while listening, 0 to 1. */
    var level by mutableFloatStateOf(0f)
}

/** The seedling. Idle it holds still, as on the Mac's board: a screen can be open all day.
 * So does it when the phone's animations are off. */
@Composable
fun SeedlingView(model: SeedlingModel, size: Dp, modifier: Modifier = Modifier) {
    val moves = model.state != SeedlingState.IDLE && !hasReducedMotion()
    var t by remember { mutableDoubleStateOf(0.0) }
    LaunchedEffect(moves) {
        if (!moves) t = STILL
        else {
            val start = withFrameNanos { it }
            while (true) withFrameNanos { t = STILL + (it - start) / 1e9 }
        }
    }
    Canvas(modifier.size(size)) { drawSeedling(model.state, model.level, t) }
}

/** Whether the user turned the phone's animations off. */
@Composable
fun hasReducedMotion(): Boolean {
    val resolver = LocalContext.current.contentResolver
    return remember { Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

/** Eyes open, leaves at rest. */
private const val STILL = 1.0
private const val SIDE = 48f

private fun spread(state: SeedlingState, t: Double): Double = when (state) {
    SeedlingState.IDLE -> 32.0
    SeedlingState.LISTENING -> 52.0
    SeedlingState.THINKING -> 30.0
    SeedlingState.SPEAKING -> 42 + 6 * sin(t * 6)
    SeedlingState.ERROR -> -28.0
    SeedlingState.STOPPED -> 18 + 25 * abs(sin(t * 8))
}

private fun DrawScope.drawSeedling(state: SeedlingState, level: Float, t: Double) {
    val isWilted = state == SeedlingState.ERROR
    val breathing = if (state == SeedlingState.LISTENING) 1 + level * 0.15 else 1 + 0.03 * sin(2 * PI * t / 3)
    scale(size.width / SIDE, pivot = Offset.Zero) {
        scale(breathing.toFloat(), pivot = Offset(SIDE / 2, SIDE / 2)) {
            // Turning about the stem, as the Mac's does in 3D, seen from the front.
            val turn = if (state == SeedlingState.THINKING) cos(t * PI).toFloat() else 1f
            scale(turn, 1f, pivot = Offset(CENTER, LEAVES)) { drawLeaves(isWilted, spread(state, t).toFloat()) }
            drawBody(state, isWilted, t)
        }
    }
}

private const val CENTER = SIDE / 2
private const val LEAVES = CENTER - 13
private const val BODY = CENTER + 7

private fun DrawScope.drawLeaves(isWilted: Boolean, spread: Float) {
    fun fill(top: Float, bottom: Float) =
        if (isWilted) SolidColor(Palette.Seedling.wiltedLeaf)
        else Brush.verticalGradient(listOf(Palette.Seedling.leafLight, Palette.Seedling.leaf), top, bottom)
    drawRoundRect(
        fill(LEAVES - 1, LEAVES + 11), Offset(CENTER - 1.5f, LEAVES - 1), Size(3f, 12f), CornerRadius(1.5f))
    // A positive spread lifts each leaf's outer tip; a negative one droops it.
    rotate(spread, Offset(CENTER, LEAVES)) {
        drawOval(fill(LEAVES - 4, LEAVES + 4), Offset(CENTER - 13, LEAVES - 4), Size(13f, 8f))
    }
    rotate(-spread, Offset(CENTER, LEAVES)) {
        drawOval(fill(LEAVES - 4, LEAVES + 4), Offset(CENTER, LEAVES - 4), Size(13f, 8f))
    }
}

private fun DrawScope.drawBody(state: SeedlingState, isWilted: Boolean, t: Double) {
    val colors =
        if (isWilted) listOf(Palette.Seedling.wiltedBodyLight, Palette.Seedling.wiltedBody)
        else listOf(Palette.Seedling.bodyLight, Palette.Seedling.body)
    drawCircle(Brush.verticalGradient(colors, BODY - 15, BODY + 15), 15f, Offset(CENTER, BODY))
    // A blink every four seconds.
    val open = if (t % 4 < 0.12) 0.15f else 1f
    for (x in listOf(CENTER - 6.5f, CENTER + 6.5f)) {
        drawOval(Palette.Seedling.ink, Offset(x - 2.5f, BODY - 2 - 2.5f * open), Size(5f, 5f * open))
    }
    val mouth = BODY + 7
    if (state == SeedlingState.SPEAKING) {
        val height = (2 + 3 * abs(sin(t * 11))).toFloat()
        drawRoundRect(
            Palette.Seedling.ink, Offset(CENTER - 3, mouth - height / 2), Size(6f, height), CornerRadius(height / 2))
        return
    }
    val (high, low) = if (isWilted) mouth + 1.5f to mouth - 1.5f else mouth - 1.5f to mouth + 1.5f
    val smile = Path().apply {
        moveTo(CENTER - 3.5f, high)
        quadraticTo(CENTER, low + (low - high), CENTER + 3.5f, high)
    }
    drawPath(smile, Palette.Seedling.ink, style = Stroke(1.4f, cap = StrokeCap.Round))
}
