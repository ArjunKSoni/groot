// Groot's design language on the phone: the same colours, type and shapes as the Mac's
// (clients/macos/Sources/Theme.swift), under the same names. docs/design.md says what is
// the same everywhere and what a phone may do its own way; tests/test_design.py checks it.
package dev.groot.android

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.text.selection.LocalTextSelectionColors
import androidx.compose.foundation.text.selection.TextSelectionColors
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The colours, light or dark. The seedling's own and the icon's are the same in both. */
class Palette(val isDark: Boolean) {
    /** The accent: buttons, focus, the ticked state. Deep moss on light, sprout on dark. */
    val accent = adaptive(light = 0x2F7A3D, dark = 0x7CCB69)
    /** Text and symbols on the accent. */
    val onAccent = adaptive(light = 0xFFFFFF, dark = 0x13210F)
    /** Something is waiting for the user: a write to review. */
    val waiting = adaptive(light = 0xB7800F, dark = 0xF0BC45)
    /** Something went wrong. */
    val problem = adaptive(light = 0xB3261E, dark = 0xFF8A7A)
    /** Hairlines, and the dots of the board. */
    val edge = adaptive(light = 0x000000, dark = 0xFFFFFF, alpha = 0.12f)
    /** Quiet fills: secondary buttons, tags, the shown tab. */
    val wash = adaptive(light = 0x1B2A1E, dark = 0xEEF5E6, alpha = 0.07f)
    /** What a card and the panel are drawn on. */
    val sheet = adaptive(light = 0xFFFFFF, dark = 0x232824)

    // The Mac's windows are glass over whatever is behind them. A phone's screen has nothing
    // behind it, so it has a ground, and the system's label colours are spelled out.
    val ground = adaptive(light = 0xF1F5EC, dark = 0x161A16)
    val text = adaptive(light = 0x1A1F1B, dark = 0xEDF2EA)
    val secondary = adaptive(light = 0x5A645C, dark = 0xA3ADA4)

    private fun adaptive(light: Int, dark: Int, alpha: Float = 1f): Color =
        Color(0xFF000000 or (if (isDark) dark else light).toLong()).copy(alpha = alpha)

    companion object {
        /** The one in use here. */
        val current: Palette
            @Composable @ReadOnlyComposable get() = LocalPalette.current
    }

    object Seedling {
        val body = Color(0xFFA3D785)
        val bodyLight = Color(0xFFC4E8A9)
        val leaf = Color(0xFF5DB24F)
        val leafLight = Color(0xFF86CF6E)
        val ink = Color(0xFF1B2A1E)
        /** Wilted: an error. */
        val wiltedBody = Color(0xFFE2B08A)
        val wiltedBodyLight = Color(0xFFF0CDAE)
        val wiltedLeaf = Color(0xFFB7814B)
    }
}

private val LocalPalette = compositionLocalOf { Palette(isDark = false) }

/** Light, dark, or as the phone is. Kept on this phone. */
enum class Appearance(val title: String) {
    SYSTEM("Match System"), LIGHT("Light"), DARK("Dark");

    val isDark: Boolean
        @Composable @ReadOnlyComposable get() = when (this) {
            SYSTEM -> isSystemInDarkTheme()
            LIGHT -> false
            DARK -> true
        }
}

/** How large Groot's text is, on top of the phone's own font size. Kept on this phone. */
enum class TextSize(val title: String, val scale: Float) {
    STANDARD("Standard", 1f), LARGE("Large", 1.15f), LARGER("Larger", 1.3f)
}

/** Rounded for Groot's own voice (the field, titles, buttons); the plain system face for
 * what is read at length (answers, arguments). */
object Typeface {
    val field: TextStyle @Composable get() = sized(20, rounded = true)
    val title: TextStyle @Composable get() = sized(15, FontWeight.SemiBold, rounded = true)
    val lead: TextStyle @Composable get() = sized(17, FontWeight.Medium, rounded = true)
    val body: TextStyle @Composable get() = sized(14)
    /** What Groot answers: larger while it isn't said aloud too. */
    val response: TextStyle @Composable get() = sized(14, scale = if (Choices.spokenResponses) 1f else 1.3f)
    val detail: TextStyle @Composable get() = sized(12)
    val button: TextStyle @Composable get() = sized(13, FontWeight.SemiBold, rounded = true)
    val key: TextStyle @Composable get() = sized(11, FontWeight.Medium, rounded = true)
    /** Times, addresses and scripts. */
    val code: TextStyle @Composable get() = sized(11).copy(fontFamily = FontFamily.Monospace)

    /** The Mac's sizes are for a screen at arm's length: one step larger in the hand. */
    private const val IN_HAND = 1.12f

    @Composable
    private fun sized(
        size: Int, weight: FontWeight = FontWeight.Normal, rounded: Boolean = false, scale: Float = 1f,
    ): TextStyle {
        val points = size * IN_HAND * Choices.textSize.scale * scale
        return TextStyle(
            fontSize = points.sp, lineHeight = (points * 1.35f).sp, fontWeight = weight,
            fontFamily = if (rounded) Rounded else FontFamily.Default,
        )
    }

    /** Nunito, the closest free face to the Mac's rounded one (SF Pro Rounded). */
    @OptIn(ExperimentalTextApi::class)
    private val Rounded = FontFamily(
        listOf(FontWeight.Normal, FontWeight.Medium, FontWeight.SemiBold, FontWeight.Bold).map { weight ->
            // Nunito draws lighter than the Mac's face at the same weight.
            Font(
                R.font.nunito, weight,
                variationSettings = FontVariation.Settings(FontVariation.weight(weight.weight + 60)),
            )
        }
    )
}

object Metrics {
    val panelWidth = 600.dp
    val panelRadius = 24.dp
    val gutter = 18.dp
    val headerHeight = 60.dp
    /** The tallest a scrolling body (an answer, the arguments) grows before it scrolls. */
    val bodyMaxHeight = 380.dp
    val seedlingInHeader = 36.dp
    /** Grouped content: the arguments to review, a card of settings. */
    val cardRadius = 12.dp
    val fieldRadius = 8.dp
    /** The sheets on the board. */
    val sheetRadius = 16.dp

    // A finger is wider than a pointer: what is 22 to 30 points tall on the Mac is this here,
    // and nothing to tap is smaller than `touch`.
    val touch = 44.dp
    val button = 38.dp
    val iconButton = 30.dp
    val field = 44.dp
}

@Composable
fun GrootTheme(content: @Composable () -> Unit) {
    val isDark = Choices.appearance.isDark
    val palette = remember(isDark) { Palette(isDark) }
    val scheme = (if (isDark) darkColorScheme() else lightColorScheme()).copy(
        primary = palette.accent, onPrimary = palette.onAccent, error = palette.problem,
        background = palette.ground, onBackground = palette.text,
        surface = palette.sheet, onSurface = palette.text, onSurfaceVariant = palette.secondary,
        surfaceContainer = palette.sheet, outline = palette.edge, outlineVariant = palette.edge,
    )
    MaterialTheme(colorScheme = scheme) {
        CompositionLocalProvider(
            LocalPalette provides palette,
            LocalContentColor provides palette.text,
            LocalTextStyle provides Typeface.body,
            LocalTextSelectionColors provides TextSelectionColors(palette.accent, palette.accent.copy(alpha = 0.3f)),
            content = content,
        )
    }
}
