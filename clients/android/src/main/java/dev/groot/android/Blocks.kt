// The parts of a card, as the service has already drawn them: plain data, the same the Mac
// reads (BoardBlock in BoardModel.swift). Nothing here can run or load anything.
package dev.groot.android

import org.json.JSONArray
import org.json.JSONObject

sealed interface Block {
    data class Heading(val text: String, val level: Int) : Block
    data class Text(val text: String, val quote: Boolean) : Block
    data class Listed(val items: List<Item>) : Block
    /** `numbers`: which columns hold only numbers. `more`: rows the service left out. */
    data class Table(
        val columns: List<String>, val rows: List<List<String>>, val numbers: List<Boolean>, val more: Int) : Block
    data class Code(val text: String) : Block
    data object Rule : Block
    data class Stats(val items: List<Stat>) : Block
    data class Chart(
        val style: String, val labels: List<String>, val series: List<Series>, val before: String, val after: String,
    ) : Block
    data class Timeline(val items: List<Moment>) : Block
    data class Flow(val nodes: List<Node>, val edges: List<Edge>) : Block
    data class Sketch(val width: Float, val height: Float, val shapes: List<Shape>) : Block

    data class Item(val text: String, val depth: Int, val done: Boolean?, val number: Int?)
    data class Stat(val label: String, val value: String, val note: String)
    data class Moment(val at: String, val what: String, val note: String)
    data class Series(val name: String, val values: List<Double?>)
    data class Node(val text: String, val layer: Int, val slot: Int)
    data class Edge(val start: Int, val end: Int, val text: String)
    data class Shape(val form: String, val ink: String, val text: String, val at: List<Float>)

    companion object {
        fun all(sent: JSONArray?): List<Block> = sent?.objects().orEmpty().mapNotNull(::read)

        /** Null for a kind this app doesn't know yet: it is skipped. */
        private fun read(sent: JSONObject): Block? = when (sent.text("kind")) {
            "heading" -> Heading(sent.text("text"), sent.optInt("level", 1))
            "text" -> Text(sent.text("text"), sent.optBoolean("quote"))
            "list" -> Listed(sent.objects("items").map {
                Item(
                    it.text("text"), it.optInt("depth"), if (it.isNull("done")) null else it.optBoolean("done"),
                    if (it.isNull("number")) null else it.optInt("number"))
            })
            "table" -> Table(
                sent.texts("columns"), sent.optJSONArray("rows").each { getJSONArray(it).texts() },
                sent.optJSONArray("numbers").each { optBoolean(it) }, sent.optInt("more"))
            "code" -> Code(sent.text("text"))
            "rule" -> Rule
            "stats" -> Stats(sent.objects("items").map { Stat(it.text("label"), it.text("value"), it.text("note")) })
            "chart" -> Chart(
                sent.text("style"), sent.texts("labels"),
                sent.objects("series").map { series ->
                    Series(
                        series.text("name"),
                        series.optJSONArray("values").each { if (isNull(it)) null else optDouble(it) })
                },
                sent.text("before"), sent.text("after"))
            "timeline" -> Timeline(sent.objects("items").map { Moment(it.text("when"), it.text("what"), it.text("note")) })
            "flow" -> Flow(
                sent.objects("nodes").map { Node(it.text("text"), it.optInt("layer"), it.optInt("slot")) },
                sent.objects("edges").map { Edge(it.optInt("start"), it.optInt("end"), it.text("text")) })
            "sketch" -> Sketch(
                sent.optDouble("width", 1.0).toFloat(), sent.optDouble("height", 1.0).toFloat(),
                sent.objects("shapes").map { shape ->
                    Shape(
                        shape.text("form"), shape.text("ink"), shape.text("text"),
                        shape.optJSONArray("at").each { optDouble(it).toFloat() })
                })
            else -> null
        }

        private fun <T> JSONArray?.each(read: JSONArray.(Int) -> T): List<T> =
            if (this == null) emptyList() else (0 until length()).map { read(it) }
    }
}
