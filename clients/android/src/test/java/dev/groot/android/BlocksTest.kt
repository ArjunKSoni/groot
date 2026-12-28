package dev.groot.android

import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BlocksTest {
    @Test
    fun `a kind this app doesn't know is skipped and the rest is drawn`() {
        // Arrange
        val sent = JSONArray("""[{"kind": "hologram"}, {"kind": "text", "text": "Hello", "quote": false}, {"kind": "rule"}]""")

        // Act
        val blocks = Block.all(sent)

        // Assert
        assertEquals(listOf(Block.Text("Hello", false), Block.Rule), blocks)
    }

    @Test
    fun `a gap in a chart stays a gap`() {
        // Arrange
        val sent = JSONArray(
            """[{"kind": "chart", "style": "line", "labels": ["a", "b"], "before": "", "after": "%",
                 "series": [{"name": "", "values": [1.5, null]}]}]""")

        // Act
        val chart = Block.all(sent).single() as Block.Chart

        // Assert
        assertEquals(listOf(1.5, null), chart.series.single().values)
    }

    private fun card(id: String, changed: String) =
        BoardCard(id, id, changed, kept = false, wide = false, blocks = emptyList(), source = "", readAt = null, problem = "")

    @Test
    fun `only cards that changed are news, the last one first`() {
        // Arrange
        val cards = listOf(card("same", "1"), card("changed", "2"), card("new", "3"))

        // Act
        val news = BoardModel.news(cards, mapOf("same" to "1", "changed" to "1"))

        // Assert
        assertEquals(listOf("new", "changed"), news)
    }

    @Test
    fun `nothing is news when the board is first opened`() {
        // Act
        val news = BoardModel.news(listOf(card("a", "1")), null)

        // Assert
        assertTrue(news.isEmpty())
    }

    @Test
    fun `a table with room to spare gives it to its first words`() {
        // Act
        val widths = TableWidths.fit(listOf(50f, 100f), listOf(true, false), space = 200f, slimmest = 60f)

        // Assert
        assertEquals(listOf(50f, 150f), widths)
    }

    @Test
    fun `a table that is too wide shortens its long columns only`() {
        // Act
        val widths = TableWidths.fit(listOf(40f, 80f, 500f), listOf(true, false, false), space = 300f, slimmest = 60f)

        // Assert
        assertEquals(listOf(40f, 80f, 180f), widths)
    }

    @Test
    fun `a table with no room for its words scrolls`() {
        // Act
        val widths = TableWidths.fit(listOf(200f, 300f), listOf(true, false), space = 240f, slimmest = 60f)

        // Assert
        assertNull(widths)
    }

    private fun flow(vararg edges: Pair<Int, Int>) = Block.Flow(
        listOf(Block.Node("Ask", 0, 0), Block.Node("Think", 1, 0), Block.Node("Answer", 2, 0)),
        edges.map { Block.Edge(it.first, it.second, "") })

    @Test
    fun `an arrow to the next layer goes straight down and one back up goes round`() {
        // Act
        val detours = FlowDetour.all(flow(0 to 1, 1 to 2, 2 to 0))

        // Assert
        assertEquals(listOf(null, null), detours.take(2))
        assertNotNull(detours[2])
    }

    @Test
    fun `two arrows that go round the same side have a lane each`() {
        // Act
        val detours = FlowDetour.all(flow(2 to 0, 2 to 1)).filterNotNull()

        // Assert
        assertEquals(1, detours.map { it.isRight }.toSet().size)
        assertEquals(setOf(0, 1), detours.map { it.lane }.toSet())
    }
}
