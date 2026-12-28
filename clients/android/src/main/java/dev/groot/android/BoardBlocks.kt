// How each part of a card is drawn, after the Mac's BoardBlocks.swift: text, lists, tables,
// numbers and timelines here, charts in BoardCharts.kt, flows and sketches in
// BoardDrawings.kt. Plain data in, a picture out: nothing here loads a picture or opens a
// link by itself.
package dev.groot.android

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

@Composable
fun BlocksView(blocks: List<Block>) = Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
    for (block in blocks) when (block) {
        is Block.Heading -> Text(inline(block.text), style = if (block.level == 1) Typeface.lead else Typeface.title)
        is Block.Text -> if (block.quote) Quote(block.text) else Words(block.text)
        is Block.Listed -> ListView(block.items)
        is Block.Table -> TableView(block)
        is Block.Code -> ScriptView(block.text)
        Block.Rule -> Hairline()
        is Block.Stats -> StatsView(block.items)
        is Block.Chart -> ChartView(block)
        is Block.Timeline -> TimelineView(block.items)
        is Block.Flow -> FlowView(block)
        is Block.Sketch -> SketchView(block)
    }
}

@Composable
private fun Words(text: String, color: Color = Palette.current.text, isStruck: Boolean = false) = SelectionContainer {
    Text(
        inline(text), color = color, style = Typeface.body,
        textDecoration = if (isStruck) TextDecoration.LineThrough else null)
}

@Composable
private fun Quote(text: String) = Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(9.dp)) {
    Box(Modifier.width(3.dp).fillMaxHeight().clip(CircleShape).background(Palette.current.accent.copy(alpha = 0.5f)))
    Words(text, Palette.current.secondary)
}

@Composable
private fun ListView(items: List<Block.Item>) = Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
    val palette = Palette.current
    for (item in items) Row(Modifier.padding(start = 18.dp * item.depth), Arrangement.spacedBy(8.dp)) {
        when {
            item.done != null -> Box(Modifier.padding(top = 3.dp)) {
                Symbol(
                    if (item.done) Icons.done else Icons.circle, if (item.done) palette.accent else palette.secondary, 15.dp,
                    if (item.done) "Done" else "Not done")
            }
            item.number != null -> Text("${item.number}.", color = palette.secondary, style = Typeface.body)
            else -> Text("•", color = palette.accent, style = Typeface.body)
        }
        Words(item.text, if (item.done == true) palette.secondary else palette.text, isStruck = item.done == true)
    }
}

/** What a card shows at first of a long one. */
private const val FIRST_ROWS = 12
private val FADE = 28.dp
private val COLUMN_GAP = 16.dp

@Composable
fun TableView(table: Block.Table) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    var showsAll by remember(table) { mutableStateOf(false) }
    val isLong = table.rows.size > FIRST_ROWS
    val rows = if (showsAll) table.rows else table.rows.take(FIRST_ROWS)
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        // On one line each when they fit, wrapped when there are few columns, and scrolled
        // sideways when there are many.
        val natural = naturalWidths(table.columns, rows)
        val space = maxWidth.value - COLUMN_GAP.value * (table.columns.size - 1)
        val widths = TableWidths.fit(natural, table.numbers, space, 80 * Choices.textSize.scale)
        if (widths != null) TableGrid(table, rows, widths)
        else Box(
            // Fading out, it shows that there is more to the side.
            Modifier.graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {
                drawContent()
                val from = size.width - FADE.toPx()
                drawRect(Brush.horizontalGradient(listOf(Color.Black, Color.Transparent), from, size.width), blendMode = BlendMode.DstIn)
            },
        ) {
            Box(Modifier.horizontalScroll(rememberScrollState()).padding(end = FADE, bottom = 8.dp)) {
                TableGrid(table, rows, natural.map { minOf(it, 240f) })
            }
        }
    }
    if (isLong && !showsAll) TextButton("Show all ${table.rows.size}") { showsAll = true }
    else if (table.more > 0) Detail("and ${table.more} more")
}

/** How wide each column is with everything in it on one line. */
@Composable
private fun naturalWidths(columns: List<String>, rows: List<List<String>>): List<Float> {
    val measurer = rememberTextMeasurer(cacheSize = 0)
    val density = LocalDensity.current
    val (head, body) = Typeface.key to Typeface.detail
    return remember(columns, rows, head, body, density) {
        fun width(text: String, style: TextStyle) = with(density) {
            // Bold is wider than the plain words measured here.
            measurer.measure(Inline.read(text).joinToString("") { it.text }, style, maxLines = 1).size.width.toDp().value * 1.04f + 1
        }
        columns.indices.map { at -> maxOf(width(columns[at], head), rows.maxOfOrNull { width(it.getOrElse(at) { "" }, body) } ?: 0f) }
    }
}

object TableWidths {
    /** The width of each column in `space`, or null when the table has to scroll. Numbers
     * keep to one line, and the first words take what room is left. */
    fun fit(natural: List<Float>, isNumber: List<Boolean>, space: Float, slimmest: Float): List<Float>? {
        fun numbers(at: Int) = isNumber.getOrElse(at) { false }
        val spare = space - natural.sum()
        val words = natural.indices.filterNot(::numbers)
        if (spare >= 0) return natural.mapIndexed { at, width -> if (at == words.firstOrNull()) width + spare else width }
        val left = space - natural.indices.filter(::numbers).sumOf { natural[it].toDouble() }.toFloat()
        if (natural.size > 5 || words.isEmpty() || left < slimmest * words.size) return null
        // What a short column doesn't need goes to the long ones.
        val widths = natural.toMutableList()
        var open = words
        var room = left
        while (true) {
            val share = room / open.size
            val short = open.filter { natural[it] <= share }
            if (short.isEmpty()) {
                for (at in open) widths[at] = share
                return widths
            }
            room -= short.sumOf { natural[it].toDouble() }.toFloat()
            open = open - short.toSet()
        }
    }
}

@Composable
private fun TableGrid(table: Block.Table, rows: List<List<String>>, widths: List<Float>) = SelectionContainer {
    val whole = widths.sum().dp + COLUMN_GAP * (widths.size - 1)
    @Composable
    fun line(cells: List<String>, style: TextStyle, color: Color) = Row(horizontalArrangement = Arrangement.spacedBy(COLUMN_GAP)) {
        widths.forEachIndexed { at, width ->
            val isNumber = table.numbers.getOrElse(at) { false }
            Text(
                inline(cells.getOrElse(at) { "" }), Modifier.width(width.dp), color, style = style,
                textAlign = if (isNumber) TextAlign.End else TextAlign.Start, maxLines = if (isNumber) 1 else Int.MAX_VALUE)
        }
    }
    Column(Modifier.width(whole), Arrangement.spacedBy(7.dp)) {
        line(table.columns, Typeface.key, Palette.current.secondary)
        for (row in rows) {
            Hairline()
            line(row, Typeface.detail, Palette.current.text)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StatsView(stats: List<Block.Stat>) = FlowRow(
    Modifier.fillMaxWidth(), Arrangement.spacedBy(16.dp), Arrangement.spacedBy(14.dp), maxItemsInEachRow = 2,
) {
    for (stat in stats) Column(Modifier.weight(1f).semantics(mergeDescendants = true) {}, Arrangement.spacedBy(1.dp)) {
        if (stat.label.isNotEmpty()) Detail(stat.label, maxLines = 2)
        val style = if (stat.value.length > 10) Typeface.lead else Typeface.field.copy(fontSize = Typeface.field.fontSize * 1.3f, lineHeight = Typeface.field.lineHeight * 1.3f)
        Selectable(stat.value, style.copy(fontWeight = Typeface.title.fontWeight))
        if (stat.note.isNotEmpty()) Detail(stat.note)
    }
    if (stats.size % 2 == 1) Box(Modifier.weight(1f))
}

@Composable
private fun TimelineView(moments: List<Block.Moment>) = Column {
    val palette = Palette.current
    moments.forEachIndexed { index, moment ->
        val isLast = index == moments.lastIndex
        Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(10.dp)) {
            Detail(moment.at, Modifier.widthIn(min = 56.dp, max = 92.dp).padding(top = 1.dp), align = TextAlign.End)
            Box(Modifier.width(8.dp).fillMaxHeight()) {
                if (!isLast) Box(Modifier.offset(x = 3.25.dp).padding(top = 12.dp).width(1.5.dp).fillMaxHeight().background(palette.edge))
                Box(Modifier.padding(top = 6.dp).size(8.dp).clip(CircleShape).background(palette.accent))
            }
            Column(Modifier.weight(1f).padding(bottom = if (isLast) 0.dp else 14.dp), Arrangement.spacedBy(1.dp)) {
                Text(inline(moment.what), style = Typeface.body)
                if (moment.note.isNotEmpty()) {
                    Text(inline(moment.note), color = palette.secondary, style = Typeface.detail, overflow = TextOverflow.Clip)
                }
            }
        }
    }
}
