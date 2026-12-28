// Flows and sketches, after the Mac's FlowBlockView and SketchBlockView: the same boxes in
// the same places, and the same way round for an arrow that doesn't lead straight down.
package dev.groot.android

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.layout.layout
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/** How an arrow goes that doesn't lead straight down to the next layer: back up, or past a
 * layer between. It goes round the side its boxes are on, in a lane of its own, counted from
 * the boxes out. */
data class FlowDetour(val isRight: Boolean, val lane: Int) {
    companion object {
        /** One for each arrow of a flow; null: straight down. */
        fun all(flow: Block.Flow): List<FlowDetour?> {
            val counts = flow.nodes.groupingBy { it.layer }.eachCount()
            fun lean(node: Block.Node) = node.slot - (counts.getValue(node.layer) - 1) / 2.0
            val spans = flow.edges.map { edge ->
                val (start, end) = flow.nodes[edge.start].layer to flow.nodes[edge.end].layer
                min(start, end)..max(start, end)
            }
            val taken = mapOf(true to mutableListOf<MutableList<IntRange>>(), false to mutableListOf())
            val found = arrayOfNulls<FlowDetour>(flow.edges.size)
            // The shortest closest to the boxes, so that they cross the least.
            for (index in flow.edges.indices.sortedBy { spans[it].last - spans[it].first }) {
                val (start, end) = flow.nodes[flow.edges[index].start] to flow.nodes[flow.edges[index].end]
                if (end.layer == start.layer + 1) continue
                val side = lean(start) + lean(end)
                val isRight = if (side == 0.0) end.layer <= start.layer else side > 0
                val span = spans[index]
                val lanes = taken.getValue(isRight)
                var lane = lanes.indexOfFirst { others -> others.none { it.first <= span.last && span.first <= it.last } }
                if (lane < 0) {
                    lane = lanes.size
                    lanes += mutableListOf<IntRange>()
                }
                lanes[lane] += span
                found[index] = FlowDetour(isRight, lane)
            }
            return found.toList()
        }
    }
}

/** Where everything in a flow is, in points, at a text size of `scale`. */
class FlowPlan(private val flow: Block.Flow, private val scale: Float) {
    class Line(val curve: Path, val tip: Offset, val middle: Offset, val angle: Double)

    private val detours = FlowDetour.all(flow)
    private val counts = flow.nodes.groupingBy { it.layer }.eachCount()
    private val busiest = counts.values.maxOrNull() ?: 1
    private val nodeHeight = NODE_HEIGHT * scale

    /** Half of the longest words on an arrow that goes round. */
    private val words: Float = run {
        val longest = flow.edges.zip(detours).filter { it.second != null }.maxOfOrNull { it.first.text.length } ?: 0
        if (longest == 0) 0f else min(WIDEST_WORDS, longest * 6 * scale + 8) / 2
    }

    /** From one such arrow to the next, so that neither runs through the other's words. */
    private val lane = max(12f, words + 6)

    val height: Float = run {
        val layers = (flow.nodes.maxOfOrNull { it.layer } ?: 0) + 1
        layers * nodeHeight + (layers - 1) * LAYER_GAP
    }

    /** The least it can be read in. */
    val least = busiest * (SLIMMEST_NODE * scale + SLOT_GAP) - SLOT_GAP + aside(false) + aside(true)

    /** The room they need at one side. */
    private fun aside(isRight: Boolean): Float {
        val last = detours.filterNotNull().filter { it.isRight == isRight }.maxOfOrNull { it.lane } ?: return 0f
        return CLEARANCE + last * lane + max(6f, words)
    }

    /** Each layer a row, its boxes side by side in the middle. */
    fun boxes(width: Float): List<Rect> {
        val inner = width - aside(false) - aside(true)
        val side = min(WIDEST_NODE, (inner - SLOT_GAP * (busiest - 1)) / busiest)
        val step = side + SLOT_GAP
        return flow.nodes.map { node ->
            val row = counts.getValue(node.layer) * step - SLOT_GAP
            Rect(
                Offset(aside(false) + (inner - row) / 2 + node.slot * step, node.layer * (nodeHeight + LAYER_GAP)),
                Size(side, nodeHeight))
        }
    }

    fun lines(boxes: List<Rect>): List<Line> = flow.edges.mapIndexed { index, edge ->
        val detour = detours[index]
        if (detour == null) straight(boxes[edge.start], boxes[edge.end]) else round(boxes[edge.start], boxes[edge.end], detour, boxes)
    }

    private fun straight(start: Rect, end: Rect): Line {
        val (a, b) = Offset(start.center.x, start.bottom) to Offset(end.center.x, end.top - 2)
        val bend = (b.y - a.y) / 2
        val curve = Path().apply {
            moveTo(a.x, a.y)
            cubicTo(a.x, a.y + bend, b.x, b.y - bend, b.x, b.y)
        }
        return Line(curve, b, (a + b) / 2f, PI / 2)
    }

    private fun round(start: Rect, end: Rect, detour: FlowDetour, boxes: List<Rect>): Line {
        val out = CLEARANCE + detour.lane * lane
        val reach = if (detour.isRight) boxes.maxOf { it.right } + out else boxes.minOf { it.left } - out
        val apart = if (start == end) 9f else 0f
        val a = Offset(if (detour.isRight) start.right else start.left, start.center.y - apart)
        val b = Offset(if (detour.isRight) end.right + 2 else end.left - 2, end.center.y + apart)
        val corner = min(10f, abs(b.y - a.y) / 2)
        val inward = if (detour.isRight) -corner else corner
        val down = if (b.y > a.y) corner else -corner
        val curve = Path().apply {
            moveTo(a.x, a.y)
            lineTo(reach + inward, a.y)
            quadraticTo(reach, a.y, reach, a.y + down)
            lineTo(reach, b.y - down)
            quadraticTo(reach, b.y, reach + inward, b.y)
            lineTo(b.x, b.y)
        }
        return Line(curve, b, Offset(reach, (a.y + b.y) / 2), if (detour.isRight) PI else 0.0)
    }

    companion object {
        const val NODE_HEIGHT = 40f
        const val LAYER_GAP = 40f
        const val SLOT_GAP = 12f
        const val WIDEST_NODE = 168f
        const val SLIMMEST_NODE = 92f
        /** How far from the boxes the first arrow keeps that goes round them. */
        const val CLEARANCE = 16f
        const val WIDEST_WORDS = 110f
    }
}

private fun head(at: Offset, pointing: Double, size: Float = 7f) = Path().apply {
    moveTo(at.x, at.y)
    for (side in listOf(-0.5, 0.5)) {
        lineTo(at.x - size * cos(pointing + side).toFloat(), at.y - size * sin(pointing + side).toFloat())
    }
    close()
}

@Composable
fun FlowView(flow: Block.Flow) {
    val scale = Choices.textSize.scale * 1.1f
    val plan = remember(flow, scale) { FlowPlan(flow, scale) }
    BoxWithConstraints(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}) {
        if (maxWidth.value >= plan.least) FlowDrawing(flow, plan, maxWidth.value)
        else Box(Modifier.horizontalScroll(rememberScrollState()).padding(bottom = 8.dp)) { FlowDrawing(flow, plan, plan.least) }
    }
}

@Composable
private fun FlowDrawing(flow: Block.Flow, plan: FlowPlan, width: Float) = Box(Modifier.size(width.dp, plan.height.dp)) {
    val palette = Palette.current
    val boxes = remember(plan, width) { plan.boxes(width) }
    val lines = remember(plan, width) { plan.lines(boxes) }
    Canvas(Modifier.matchParentSize()) {
        scale(density, pivot = Offset.Zero) {
            for (line in lines) {
                drawPath(line.curve, palette.secondary, 0.7f, Stroke(1.5f, cap = StrokeCap.Round))
                drawPath(head(line.tip, line.angle), palette.secondary)
            }
        }
    }
    val shape = RoundedCornerShape(10.dp)
    flow.nodes.forEachIndexed { index, node ->
        val box = boxes[index]
        Box(
            Modifier.offset(box.left.dp, box.top.dp).size(box.width.dp, box.height.dp).background(palette.sheet, shape)
                .background(palette.accent.copy(alpha = 0.12f), shape).border(1.dp, palette.accent.copy(alpha = 0.55f), shape)
                .padding(horizontal = 6.dp),
            Alignment.Center,
        ) { Text(node.text, style = Typeface.key, textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis) }
    }
    flow.edges.forEachIndexed { index, edge ->
        if (edge.text.isNotEmpty()) Text(
            edge.text, Modifier.centredAt(lines[index].middle).background(palette.sheet).padding(horizontal = 4.dp)
                .widthIn(max = FlowPlan.WIDEST_WORDS.dp),
            palette.secondary, style = Typeface.key, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** With its middle at `point`, in points. */
private fun Modifier.centredAt(point: Offset) = layout { measurable, constraints ->
    val placed = measurable.measure(constraints.copy(minWidth = 0, minHeight = 0))
    layout(placed.width, placed.height) {
        placed.place((point.x * density - placed.width / 2).roundToInt(), (point.y * density - placed.height / 2).roundToInt())
    }
}

/** The tallest a sketch gets, however wide the screen is. */
private const val TALLEST = 460f

@Composable
fun SketchView(sketch: Block.Sketch) = BoxWithConstraints(
    Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}, Alignment.Center,
) {
    val palette = Palette.current
    val scale = min(maxWidth.value / sketch.width, TALLEST / sketch.height)
    Box(Modifier.size((sketch.width * scale).dp, (sketch.height * scale).dp)) {
        Canvas(Modifier.matchParentSize()) {
            scale(density, pivot = Offset.Zero) { for (shape in sketch.shapes) drawShape(shape, scale, ink(shape.ink, palette)) }
        }
        for (shape in sketch.shapes) if (shape.text.isNotEmpty()) SketchWords(shape, scale)
    }
}

private fun DrawScope.drawShape(shape: Block.Shape, scale: Float, ink: Color) {
    val at = shape.at.map { it * scale }
    val stroke = Stroke(2f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    when {
        shape.form == "box" && at.size == 4 -> {
            val (corner, size) = Offset(at[0], at[1]) to Size(at[2], at[3])
            drawRoundRect(ink, corner, size, CornerRadius(6f), alpha = 0.1f)
            drawRoundRect(ink, corner, size, CornerRadius(6f), stroke)
        }
        shape.form == "circle" && at.size == 3 -> {
            drawCircle(ink, at[2], Offset(at[0], at[1]), 0.1f)
            drawCircle(ink, at[2], Offset(at[0], at[1]), style = stroke)
        }
        shape.form in setOf("line", "arrow") && at.size >= 4 -> {
            val points = at.chunked(2).filter { it.size == 2 }.map { (x, y) -> Offset(x, y) }
            drawPath(
                Path().apply {
                    moveTo(points[0].x, points[0].y)
                    for (point in points.drop(1)) lineTo(point.x, point.y)
                }, ink, style = stroke)
            if (shape.form == "arrow") {
                val (before, tip) = points.takeLast(2)
                drawPath(head(tip, atan2(tip.y - before.y, tip.x - before.x).toDouble(), 11f), ink)
            }
        }
    }
}

@Composable
private fun SketchWords(shape: Block.Shape, scale: Float) {
    val palette = Palette.current
    val at = shape.at.map { it * scale }
    @Composable
    fun inside(middle: Offset, width: Float, height: Float) = Box(
        Modifier.centredAt(middle).size(max(0f, width).dp, max(0f, height).dp), Alignment.Center,
    ) { Text(shape.text, style = Typeface.key, textAlign = TextAlign.Center, overflow = TextOverflow.Ellipsis) }
    when {
        shape.form == "box" && at.size == 4 -> inside(Offset(at[0] + at[2] / 2, at[1] + at[3] / 2), at[2] - 8, at[3] - 4)
        shape.form == "circle" && at.size == 3 -> inside(Offset(at[0], at[1]), at[2] * 1.6f, at[2] * 1.6f)
        shape.form == "text" && at.size == 2 -> Text(
            shape.text,
            Modifier.layout { measurable, constraints ->
                val placed = measurable.measure(constraints.copy(minWidth = 0, minHeight = 0))
                layout(placed.width, placed.height) {
                    placed.place((at[0] * density).roundToInt(), (at[1] * density - placed.height / 2).roundToInt())
                }
            },
            ink(shape.ink, palette), style = Typeface.key)
        at.size >= 4 -> Text(
            shape.text,
            Modifier.centredAt(Offset((at[0] + at[at.size - 2]) / 2, (at[1] + at[at.size - 1]) / 2 - 10))
                .background(palette.sheet).padding(horizontal = 3.dp),
            palette.secondary, style = Typeface.key, maxLines = 1)
    }
}

private fun ink(name: String, palette: Palette): Color = when (name) {
    "green" -> palette.accent
    "yellow" -> palette.waiting
    "red" -> palette.problem
    "blue" -> ChartInk.series(palette, 1)
    "gray" -> palette.secondary
    else -> palette.text
}
