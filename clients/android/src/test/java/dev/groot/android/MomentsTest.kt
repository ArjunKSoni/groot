package dev.groot.android

import java.time.LocalDate
import java.time.LocalDateTime
import java.util.TimeZone
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

class MomentsTest {
    private val zone = TimeZone.getDefault()
    private val now = LocalDateTime.of(2026, 12, 28, 9, 0)

    @Before
    fun inIndia() = TimeZone.setDefault(TimeZone.getTimeZone("Asia/Kolkata"))

    @After
    fun back() = TimeZone.setDefault(zone)

    @Test
    fun `a time the service sends is said where the user is`() {
        // Act
        val words = Moments.words("2026-12-22T08:30:00Z")

        // Assert
        assertEquals("Tue 22 Dec 2026, 14:00", words)
    }

    @Test
    fun `days near today are named, and others have the year only when it is another`() {
        // Act
        val listed = listOf("Mon 28 Dec 2026 18:00", "Tue 29 Dec 2026 18:00", "Fri 18 Dec 2026 18:00", "Sun 17 Jan 2027 09:00")
            .map { Moments.listed(it, now) }

        // Assert
        assertEquals(listOf("Today, 18:00", "Tomorrow, 18:00", "Fri 18 Dec, 18:00", "Sun 17 Jan 2027, 09:00"), listed)
    }

    @Test
    fun `text that is no time stays as it is`() {
        // Act & Assert
        assertEquals("someday", Moments.listed("someday", now))
        assertNull(Moments.words("Dentist"))
        assertNull(Moments.words(null))
    }

    @Test
    fun `a day is a heading in words`() {
        // Act
        val days = listOf(28, 27, 18).map { Moments.day(LocalDate.of(2026, 12, it), now.toLocalDate()) }

        // Assert
        assertEquals(listOf("Today", "Yesterday", "Friday 18 Dec"), days)
    }
}
