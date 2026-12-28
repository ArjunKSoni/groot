package dev.groot.android

import org.junit.Assert.assertEquals
import org.junit.Test

class GrootTest {
    @Test
    fun `what went wrong is said as a sentence`() {
        // Act
        val said = asSentence("not signed in with ChatGPT; sign in under Settings → Model")

        // Assert
        assertEquals("Not signed in with ChatGPT; sign in under Settings → Model", said)
    }

    @Test
    fun `the name of a file keeps its letters`() {
        // Act
        val said = asSentence("notes.pdf: the file is too big")

        // Assert
        assertEquals("notes.pdf: the file is too big", said)
    }
}
