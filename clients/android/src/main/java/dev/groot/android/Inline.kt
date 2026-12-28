// Bold, italics, code and links within a line, as the Mac reads them from Markdown. Only an
// https link stays one, and it is shown before it is opened: the words may be anybody's.
package dev.groot.android

import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle

/** What a tap on a link does. */
val LocalOpenLink = compositionLocalOf<(String) -> Unit> { {} }

object Inline {
    enum class Style { BOLD, ITALIC, CODE, STRUCK }

    /** A stretch of text, how it looks, and where it leads. */
    data class Run(val text: String, val styles: Set<Style> = emptySet(), val link: String? = null)

    private val MARKS = listOf(
        "**" to Style.BOLD, "__" to Style.BOLD, "~~" to Style.STRUCK, "*" to Style.ITALIC, "_" to Style.ITALIC)
    private val LINK = Regex("""\[([^\[\]]*)]\(\s*<?([^\s()<>]*(?:\([^\s()]*\)[^\s()<>]*)*)>?(?:\s+"[^"]*")?\s*\)""")
    private val ADDRESS = Regex("""<(https?://[^\s<>]+)>""")

    fun read(text: String): List<Run> = joined(runs(text, emptySet(), null))

    private fun runs(text: String, styles: Set<Style>, link: String?): List<Run> {
        val found = mutableListOf<Run>()
        val plain = StringBuilder()
        fun end() {
            if (plain.isNotEmpty()) found += Run(plain.toString(), styles, link)
            plain.clear()
        }
        var at = 0
        while (at < text.length) {
            val char = text[at]
            if (char == '\\' && at + 1 < text.length && !text[at + 1].isLetterOrDigit() && !text[at + 1].isWhitespace()) {
                plain.append(text[at + 1])
                at += 2
                continue
            }
            if (char == '`') {
                val fence = text.substring(at).takeWhile { it == '`' }
                val close = text.indexOf(fence, at + fence.length)
                if (close > 0) {
                    end()
                    found += Run(text.substring(at + fence.length, close), styles + Style.CODE, link)
                    at = close + fence.length
                    continue
                }
            }
            if (char == '[' || char == '<') {
                val match = (if (char == '[') LINK else ADDRESS).matchAt(text, at)
                if (match != null) {
                    end()
                    val address = match.groupValues.last()
                    val leads = address.takeIf { it.startsWith("https://", ignoreCase = true) }
                    found += runs(match.groupValues[1], styles, link ?: leads)
                    at = match.range.last + 1
                    continue
                }
            }
            val mark = MARKS.firstOrNull { (mark, _) -> text.startsWith(mark, at) }
            val close = mark?.let { closing(text, it.first, at) } ?: -1
            if (mark != null && close > 0) {
                end()
                found += runs(text.substring(at + mark.first.length, close), styles + mark.second, link)
                at = close + mark.first.length
                continue
            }
            // A mark that opens nothing is text, all of it: `**` isn't two of `*`.
            val length = mark?.first?.length ?: 1
            plain.append(text, at, at + length)
            at += length
        }
        end()
        return found
    }

    /** Where what `mark` opens at `at` ends; -1 when it opens nothing: `2 * 3`, `a_name`. */
    private fun closing(text: String, mark: String, at: Int): Int {
        val start = at + mark.length
        if (start >= text.length || text[start].isWhitespace()) return -1
        if (mark[0] == '_' && at > 0 && text[at - 1].isLetterOrDigit()) return -1
        var close = text.indexOf(mark, start + 1)
        while (close > 0) {
            // In `**a *b***` the first star ends what is inside.
            while (mark.length > 1 && text.getOrNull(close + mark.length) == mark[0]) close++
            val after = close + mark.length
            val isLonger = mark.length == 1 && (text.getOrNull(after) == mark[0] || text[close - 1] == mark[0])
            val isInWord = mark[0] == '_' && text.getOrNull(after)?.isLetterOrDigit() == true
            if (!text[close - 1].isWhitespace() && !isLonger && !isInWord) return close
            close = text.indexOf(mark, if (isLonger) after + 1 else after)
        }
        return -1
    }

    private fun joined(runs: List<Run>): List<Run> = runs.fold(mutableListOf()) { all, run ->
        val last = all.lastOrNull()
        if (last != null && last.styles == run.styles && last.link == run.link) all[all.lastIndex] = last.copy(text = last.text + run.text)
        else all += run
        all
    }
}

@Composable
fun inline(text: String): AnnotatedString {
    val open = LocalOpenLink.current
    val accent = Palette.current.accent
    return buildAnnotatedString {
        for (run in Inline.read(text)) {
            val style = SpanStyle(
                fontWeight = if (Inline.Style.BOLD in run.styles) FontWeight.SemiBold else null,
                fontStyle = if (Inline.Style.ITALIC in run.styles) FontStyle.Italic else null,
                fontFamily = if (Inline.Style.CODE in run.styles) FontFamily.Monospace else null,
                textDecoration = if (Inline.Style.STRUCK in run.styles) TextDecoration.LineThrough else null,
            )
            if (run.link == null) withStyle(style) { append(run.text) }
            else withLink(LinkAnnotation.Clickable(run.link, TextLinkStyles(SpanStyle(accent))) { open(run.link) }) {
                withStyle(style) { append(run.text) }
            }
        }
    }
}
