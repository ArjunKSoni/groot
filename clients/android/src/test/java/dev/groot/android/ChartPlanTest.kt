package dev.groot.android

import dev.groot.android.ChartPlan.Form
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ChartPlanTest {
    private fun chart(style: String, labels: List<String>, vararg series: List<Double?>, before: String = "", after: String = "") =
        ChartPlan(Block.Chart(style, labels, series.mapIndexed { at, values -> Block.Series("s$at", values) }, before, after))

    private fun ofSize(count: Int, style: String = "bar", label: String = "Mon") =
        chart(style, List(count) { label }, List(count) { it.toDouble() })

    @Test
    fun `long names are read in rows and short ones under columns`() {
        // Act & Assert
        assertEquals(Form.COLUMNS, ofSize(5).form)
        assertEquals(Form.ROWS, ofSize(5, label = "A rather long name").form)
    }

    @Test
    fun `more slices than there are colours are rows`() {
        // Act & Assert
        assertEquals(Form.RING, ofSize(6, "pie").form)
        assertEquals(Form.ROWS, ofSize(7, "pie").form)
    }

    @Test
    fun `columns stand on zero and a line starts near its lowest point`() {
        // Arrange
        val prices = listOf<Double?>(100.0, 101.0, null, 102.0)
        val labels = listOf("a", "b", "c", "d")

        // Act
        val (columns, line) = chart("bar", labels, prices).domain to chart("line", labels, prices).domain

        // Assert
        assertEquals(0.0, columns.start, 0.0)
        assertTrue(line.start in 99.0..100.0)
    }

    @Test
    fun `the lines across are round numbers`() {
        // Act
        val levels = chart("bar", listOf("a", "b"), listOf(12.0, 87.0)).levels

        // Assert
        assertEquals(listOf(0.0, 50.0), levels)
    }

    @Test
    fun `a chart of nothing but zeros can still be drawn`() {
        // Act
        val levels = chart("bar", listOf("a", "b"), listOf(0.0, 0.0)).levels

        // Assert
        assertTrue(levels.isNotEmpty() && levels.size < 10)
    }

    @Test
    fun `numbers carry their unit, and an axis shortens the big ones`() {
        // Arrange
        val plan = chart("bar", listOf("a"), listOf(20000.0), before = "$")

        // Act & Assert
        assertEquals("$20,000", plan.written(20000.0))
        assertEquals("$20K", plan.short(20000.0))
        assertEquals("−$1.5M", plan.short(-1_500_000.0))
    }

    @Test
    fun `the numbers of a chart are a table with a gap where one is missing`() {
        // Act
        val table = chart("line", listOf("a", "b"), listOf(1.0, null), listOf(3.0, 4.0)).numbers

        // Assert
        assertEquals(listOf("", "s0", "s1"), table.columns)
        assertEquals(listOf(listOf("a", "1", "3"), listOf("b", "", "4")), table.rows)
    }

    @Test
    fun `only as many labels are written as there is room for`() {
        // Act
        val ticks = ofSize(10).ticks(4)

        // Assert
        assertEquals(listOf(0, 3, 6, 9), ticks)
    }
}
