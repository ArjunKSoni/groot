package dev.groot.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ScanTest {
    /** The picture of a text as a camera has it: a few points for each dot, on something grey,
     * and rows that are longer than what they show. */
    private fun seen(text: String): String? {
        val dots = Codes.picture(text)
        val (scale, around, spare) = Triple(4, 40, 16)
        val side = dots.width * scale + 2 * around
        val light = ByteArray((side + spare) * side) { 200.toByte() }
        for (x in 0 until dots.width * scale) for (y in 0 until dots.height * scale) {
            if (dots[x / scale, y / scale]) light[(y + around) * (side + spare) + x + around] = 30
        }
        return Codes.read(light, side + spare, side, side)
    }

    @Test
    fun `the longest code is read from its picture`() {
        // Arrange
        val code = Codes.PREFIX + "eyJkZXZpY2UiOiIyMjJj".repeat(30)

        // Act
        val read = seen(code)

        // Assert
        assertEquals(code, read)
    }

    @Test
    fun `a picture that is no code of Groot's is passed over`() {
        // Act
        val read = seen("https://example.com")

        // Assert
        assertNull(read)
    }

    @Test
    fun `a camera that sees no code reads nothing`() {
        // Act
        val read = Codes.read(ByteArray(640 * 480), 640, 640, 480)

        // Assert
        assertNull(read)
    }
}
