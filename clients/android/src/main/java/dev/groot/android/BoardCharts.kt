// Charts, after the Mac's ChartBlockView: the same form for the same numbers, the same
// colours in the same order, and every number one tap away.
package dev.groot.android

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.layout
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import java.text.NumberFormat
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt

/** The colours of a chart's series, always in this order, for light and for dark. */
object ChartInk {
    private val LIGHT = listOf(0x2F7A3D, 0x257DE0, 0xF47230, 0x6A4CE2, 0xF2A600, 0xEE7FAC)
    private val DARK = listOf(0x4FA83F, 0x338CED, 0xE76624, 0x9887EF, 0xD28E05, 0xE24D8B)

    fun series(palette: Palette, index: Int): Color =
        Color(0xFF000000 or (if (palette.isDark) DARK else LIGHT).let { it[index % it.size] }.toLong())
}

/** What a chart comes to, apart from how it is drawn. */
class ChartPlan(val chart: Block.Chart) {
    enum class Form { COLUMNS, ROWS, LINES, RING }

    /** Long names are read in rows, and more slices than there are colours too. */
    val form: Form = run {
        val longest = chart.labels.maxOfOrNull { it.length } ?: 0
        when (chart.style) {
            "line", "area" -> Form.LINES
            "pie" -> if (chart.labels.size <= 6) Form.RING else Form.ROWS
            else -> {
                val readsBetter = chart.labels.size * longest > 48 && chart.labels.size <= 20
                if (chart.series.size == 1 && readsBetter) Form.ROWS else Form.COLUMNS
            }
        }
    }

    /** Every number is written beside its mark, so no axis is needed. */
    val isLabelled = form == Form.ROWS || (form == Form.COLUMNS && chart.series.size == 1 && chart.labels.size <= 8)

    private val values = chart.series.flatMap { it.values }.filterNotNull()

    /** From where to where the chart reaches. Columns and an area stand on zero; a line starts
     * just below its lowest point, so a price that hardly moves still shows its shape. */
    val domain: ClosedFloatingPointRange<Double> = run {
        val low = values.minOrNull() ?: 0.0
        val high = values.maxOrNull() ?: 1.0
        val room = if (high > low) (high - low) * 0.12 else max(abs(high) * 0.1, 1.0)
        when {
            form != Form.LINES -> min(0.0, low)..max(if (low < 0) 0.0 else 1e-9, high)
            chart.style == "area" || (low >= 0 && low < high - low) -> min(0.0, low)..(high + room)
            else -> (low - room)..(high + room)
        }
    }

    /** The lines across: round numbers, about four of them. */
    val levels: List<Double> = run {
        val step = roundStep((domain.endInclusive - domain.start) / 4)
        val first = ceil(domain.start / step - 1e-9).toLong()
        generateSequence(first) { it + 1 }.map { it * step }.takeWhile { it <= domain.endInclusive + step * 1e-9 }.toList()
    }

    /** The labels there is room for: the first, and then every so many. */
    fun ticks(fit: Int): List<Int> = chart.labels.indices.step(max(1, ceil(chart.labels.size / max(1.0, fit.toDouble())).toInt())).toList()

    fun written(value: Double): String = unit(value, NUMBER.format(abs(value)))

    /** For an axis: 20K, not 20,000. */
    fun short(value: Double): String {
        val size = SIZES.firstOrNull { abs(value) >= it.first && abs(value) >= 10_000 } ?: return written(value)
        return unit(value, NUMBER.format(abs(value) / size.first) + size.second)
    }

    /** The same numbers as a table. */
    val numbers: Block.Table
        get() {
            val names = chart.series.map { it.name }
            val isNamed = names.size > 1 || names.firstOrNull().orEmpty().isNotEmpty()
            return Block.Table(
                listOf("") + if (isNamed) names else listOf("Value"),
                chart.labels.mapIndexed { place, label -> listOf(label) + chart.series.map { it.at(place)?.let(::written).orEmpty() } },
                listOf(false) + chart.series.map { true }, 0)
        }

    private fun unit(value: Double, number: String) = (if (value < 0) "−" else "") + chart.before + number + chart.after

    private companion object {
        val NUMBER: NumberFormat = NumberFormat.getInstance().apply { maximumFractionDigits = 2 }
        val SIZES = listOf(1e12 to "T", 1e9 to "B", 1e6 to "M", 1e3 to "K")

        fun roundStep(rough: Double): Double {
            val size = 10.0.pow(floor(log10(max(rough, 1e-9))))
            return size * listOf(1.0, 2.0, 5.0, 10.0).first { it * size >= rough * 0.999 }
        }
    }
}

private fun Block.Series.at(place: Int): Double? = values.getOrNull(place)

@Composable
fun ChartView(chart: Block.Chart) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    val plan = remember(chart) { ChartPlan(chart) }
    var isNumbers by remember(chart) { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) { if (chart.series.size > 1 && plan.form != ChartPlan.Form.RING) Legend(chart) }
        // Its touch reaches over the edges of a line that is only as tall as it looks.
        Box(Modifier.height(Metrics.iconButton).wrapContentSize(unbounded = true)) {
            if (isNumbers) IconButton(Icons.chart, "Show the chart") { isNumbers = false }
            else IconButton(Icons.table, "Show the numbers") { isNumbers = true }
        }
    }
    if (isNumbers) TableView(plan.numbers)
    else when (plan.form) {
        ChartPlan.Form.COLUMNS, ChartPlan.Form.LINES -> Plot(plan)
        ChartPlan.Form.ROWS -> RowsChart(plan)
        ChartPlan.Form.RING -> RingChart(plan)
    }
}

@Composable
private fun InkDot(index: Int) = Box(Modifier.size(8.dp).clip(CircleShape).background(ChartInk.series(Palette.current, index)))

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Legend(chart: Block.Chart) = FlowRow(
    horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp),
) {
    chart.series.forEachIndexed { index, series ->
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            InkDot(index)
            Detail(series.name)
        }
    }
}

/** Where a plot's parts are, in pixels. */
private class Frame(val area: Rect, private val plan: ChartPlan) {
    private val count = max(1, plan.chart.labels.size)
    val slot = area.width / count
    fun x(place: Int) = area.left + slot * (place + 0.5f)
    fun y(value: Double): Float {
        val share = (value - plan.domain.start) / (plan.domain.endInclusive - plan.domain.start)
        return (area.bottom - area.height * share).toFloat()
    }

    fun place(x: Float) = ((x - area.left) / slot).toInt().coerceIn(0, count - 1)
}

/** Columns or lines, with a finger's place told above it. */
@Composable
private fun Plot(plan: ChartPlan) {
    val palette = Palette.current
    val measurer = rememberTextMeasurer()
    val style = Typeface.key.copy(color = palette.secondary)
    var picked by remember(plan) { mutableStateOf<Int?>(null) }
    var frame by remember(plan) { mutableStateOf<Frame?>(null) }
    val spoken = plan.numbers.rows.joinToString(". ") { it.filter(String::isNotEmpty).joinToString(" ") }
    Box(Modifier.fillMaxWidth()) {
        Canvas(
            Modifier.fillMaxWidth().height(190.dp * Choices.textSize.scale).semantics { contentDescription = "Chart. $spoken" }
                .pointerInput(plan) { detectTapGestures { at -> picked = frame?.place(at.x).takeIf { it != picked } } }
                .pointerInput(plan) { detectHorizontalDragGestures { change, _ -> picked = frame?.place(change.position.x) } },
        ) {
            val placed = framed(plan, measurer, style)
            frame = placed
            drawAxes(plan, placed, measurer, style, palette)
            if (plan.form == ChartPlan.Form.LINES) drawLines(plan, placed, picked, palette)
            else drawColumns(plan, placed, picked, palette, measurer, style)
        }
        val place = picked
        val at = frame
        if (place != null && at != null) Callout(plan, place, Modifier.layout { measurable, constraints ->
            val card = measurable.measure(constraints.copy(minWidth = 0))
            val x = (at.x(place) - card.width / 2f).roundToInt().coerceIn(0, max(0, constraints.maxWidth - card.width))
            layout(card.width, card.height) { card.place(x, 0) }
        })
    }
}

@Composable
private fun Callout(plan: ChartPlan, place: Int, modifier: Modifier) = Column(
    modifier.shadow(6.dp, RoundedCornerShape(8.dp)).background(Palette.current.sheet).padding(horizontal = 9.dp, vertical = 6.dp),
    Arrangement.spacedBy(2.dp),
) {
    Text(plan.chart.labels[place], color = Palette.current.secondary, style = Typeface.key)
    plan.chart.series.forEachIndexed { index, series ->
        val value = series.at(place)
        if (value != null) Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            if (plan.chart.series.size > 1) InkDot(index)
            Text(plan.written(value), style = Typeface.button)
        }
    }
}

private fun DrawScope.framed(plan: ChartPlan, measurer: TextMeasurer, style: TextStyle): Frame {
    val line = measurer.measure("0", style).size.height.toFloat()
    val left = if (plan.isLabelled) 0f else plan.levels.maxOf { measurer.measure(plan.short(it), style).size.width } + 8.dp.toPx()
    return Frame(Rect(left, line + 4.dp.toPx(), size.width, size.height - line - 6.dp.toPx()), plan)
}

private fun DrawScope.drawAxes(plan: ChartPlan, frame: Frame, measurer: TextMeasurer, style: TextStyle, palette: Palette) {
    val area = frame.area
    if (plan.isLabelled) drawLine(palette.edge, Offset(area.left, frame.y(0.0)), Offset(area.right, frame.y(0.0)), 1.dp.toPx())
    else for (level in plan.levels) {
        val y = frame.y(level)
        drawLine(palette.edge, Offset(area.left, y), Offset(area.right, y), 1.dp.toPx())
        val words = measurer.measure(plan.short(level), style)
        drawText(words, topLeft = Offset(area.left - 8.dp.toPx() - words.size.width, y - words.size.height / 2))
    }
    val labels = plan.chart.labels
    val widest = labels.maxOfOrNull { measurer.measure(it, style, maxLines = 1).size.width } ?: 0
    val room = min(widest + 8.dp.toPx(), area.width / 2)
    val shown = plan.ticks((area.width / max(room, 1f)).toInt())
    // As much as lies between one shown label and the next.
    val widestShown = (frame.slot * shown.getOrElse(1) { labels.size } - 4.dp.toPx()).toInt().coerceAtLeast(1)
    for (place in shown) {
        val words = measurer.measure(
            labels[place], style, TextOverflow.Ellipsis, maxLines = 1,
            constraints = Constraints(maxWidth = widestShown))
        val x = (frame.x(place) - words.size.width / 2f).coerceIn(0f, max(0f, size.width - words.size.width))
        drawText(words, topLeft = Offset(x, size.height - words.size.height))
    }
}

private fun DrawScope.drawColumns(
    plan: ChartPlan, frame: Frame, picked: Int?, palette: Palette, measurer: TextMeasurer, style: TextStyle,
) {
    val series = plan.chart.series
    val group = frame.slot * 0.72f
    // Never wider than reads as a bar.
    val width = min(group / series.size, (if (series.size == 1) 30 else 26).dp.toPx())
    val round = CornerRadius(min(4.dp.toPx(), width / 2))
    val zero = frame.y(0.0)
    for (place in plan.chart.labels.indices) series.forEachIndexed { index, one ->
        val value = one.at(place) ?: return@forEachIndexed
        val x = frame.x(place) + (index - series.size / 2f) * width
        val y = frame.y(value)
        val gap = if (series.size == 1) 0f else 1.dp.toPx() / 2
        val bar = Rect(x + gap, min(y, zero), x + width - gap, max(y, zero))
        val top = if (value < 0) CornerRadius.Zero else round
        val foot = if (value < 0) round else CornerRadius.Zero
        drawPath(
            Path().apply { addRoundRect(RoundRect(bar, top, top, foot, foot)) }, ChartInk.series(palette, index),
            alpha = if (picked == null || picked == place) 1f else 0.45f)
        if (plan.isLabelled) {
            val words = measurer.measure(plan.written(value), style)
            val above = if (value < 0) bar.bottom + 2.dp.toPx() else bar.top - words.size.height - 2.dp.toPx()
            drawText(words, topLeft = Offset(frame.x(place) - words.size.width / 2f, above))
        }
    }
}

private fun DrawScope.drawLines(plan: ChartPlan, frame: Frame, picked: Int?, palette: Palette) {
    val chart = plan.chart
    if (picked != null) drawLine(
        palette.edge, Offset(frame.x(picked), frame.area.top), Offset(frame.x(picked), frame.area.bottom), 1.dp.toPx())
    chart.series.forEachIndexed { index, series ->
        val ink = ChartInk.series(palette, index)
        val points = chart.labels.indices.mapNotNull { place -> series.at(place)?.let { Offset(frame.x(place), frame.y(it)) } }
        if (points.isEmpty()) return@forEachIndexed
        val line = Path().apply {
            moveTo(points[0].x, points[0].y)
            for (point in points.drop(1)) lineTo(point.x, point.y)
        }
        if (chart.style == "area" || chart.series.size == 1) {
            val area = Path().apply {
                addPath(line)
                lineTo(points.last().x, frame.area.bottom)
                lineTo(points.first().x, frame.area.bottom)
                close()
            }
            drawPath(area, ink, alpha = 0.12f)
        }
        drawPath(line, ink, style = Stroke(2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        val place = picked ?: chart.labels.lastIndex
        series.at(place)?.let { drawCircle(ink, 4.dp.toPx(), Offset(frame.x(place), frame.y(it))) }
    }
}

/** One bar a row, its name before it and its number after it. */
@Composable
private fun RowsChart(plan: ChartPlan) = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
    val series = plan.chart.series.firstOrNull() ?: return@Column
    val most = series.values.filterNotNull().maxOfOrNull { abs(it) } ?: 0.0
    val ink = ChartInk.series(Palette.current, 0)
    plan.chart.labels.forEachIndexed { place, label ->
        val value = series.at(place)
        // On a phone the name goes over its bar: beside it, neither would have room.
        Column(Modifier.semantics(mergeDescendants = true) {}, Arrangement.spacedBy(2.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Detail(label, Modifier.weight(1f), Palette.current.text, maxLines = 2)
                Detail(value?.let(plan::written) ?: "–")
            }
            val share = if (value == null || most == 0.0) 0f else (abs(value) / most).toFloat()
            Box(
                Modifier.fillMaxWidth(max(share, if (value == null) 0f else 0.01f)).height(12.dp)
                    .clip(RoundedCornerShape(topEnd = 4.dp, bottomEnd = 4.dp)).background(ink))
        }
    }
}

@Composable
private fun RingChart(plan: ChartPlan) = Row(
    horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically,
) {
    val palette = Palette.current
    val values = plan.chart.labels.indices.map { plan.chart.series.firstOrNull()?.at(it) ?: 0.0 }
    val total = values.sum()
    Canvas(Modifier.size(130.dp * Choices.textSize.scale)) {
        if (total <= 0) return@Canvas
        val thick = size.width * 0.19f
        val between = if (values.count { it > 0 } > 1) 2.4f else 0f
        var from = -90f
        values.forEachIndexed { index, value ->
            val sweep = (360 * value / total).toFloat()
            if (value > 0) drawArc(
                ChartInk.series(palette, index), from + between / 2, max(0.5f, sweep - between), false,
                Offset(thick / 2, thick / 2), Size(size.width - thick, size.height - thick), style = Stroke(thick))
            from += sweep
        }
    }
    Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp)) {
        values.forEachIndexed { index, value ->
            Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(6.dp), Alignment.CenterVertically) {
                InkDot(index)
                Detail(plan.chart.labels[index], Modifier.weight(1f), palette.text, maxLines = 2)
                Detail(plan.written(value), maxLines = 1)
                Detail(
                    "${if (total > 0) (100 * value / total).roundToInt() else 0}%", Modifier.widthIn(min = 34.dp),
                    align = TextAlign.End, maxLines = 1)
            }
        }
    }
}
