package dev.groot.android

import dev.groot.android.Inline.Run
import dev.groot.android.Inline.Style.BOLD
import dev.groot.android.Inline.Style.CODE
import dev.groot.android.Inline.Style.ITALIC
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class InlineTest {
    @Test
    fun `marks become a look, one inside the other`() {
        // Act
        val runs = Inline.read("Flight **TP *1234*** or `groot board`")

        // Assert
        assertEquals(
            listOf(
                Run("Flight "), Run("TP ", setOf(BOLD)), Run("1234", setOf(BOLD, ITALIC)), Run(" or "),
                Run("groot board", setOf(CODE))),
            runs)
    }

    @Test
    fun `what only looks like a mark is text`() {
        // Act & Assert
        for (text in listOf("2 * 3 * 4", "a_file_name", "5 ** 2", "**open", "`open", "[a] (b)")) {
            assertEquals(listOf(Run(text)), Inline.read(text))
        }
    }

    @Test
    fun `an https address is a link and any other is only its words`() {
        // Act
        val links = listOf("https://example.com/a_(b)", "http://example.com", "javascript:alert(1)", "file:///etc")
            .map { Inline.read("[here]($it)").single() }

        // Assert
        assertEquals(List(4) { "here" }, links.map { it.text })
        assertEquals("https://example.com/a_(b)", links.first().link)
        links.drop(1).forEach { assertNull(it.link) }
    }
}
