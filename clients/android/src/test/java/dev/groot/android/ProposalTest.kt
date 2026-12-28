package dev.groot.android

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ProposalTest {
    private fun proposal(tool: String, permission: String, arguments: String) = Proposal(
        JSONObject().put("id", "a1").put("tool", tool).put("permission", permission).put("arguments", JSONObject(arguments)))

    @Test
    fun `every argument is shown, what it is first, exactly as stored`() {
        // Arrange
        val hold = proposal(
            "rules__create_hold", "reversible_write",
            """{"zone": "x", "end": "2026-12-29T16:00:00", "start": "2026-12-29T15:00:00", "title": "Dentist"}""")

        // Act
        val rows = hold.rows

        // Assert
        assertEquals(listOf("Title", "Start", "End", "Zone"), rows.map { it.name })
        assertEquals("2026-12-29T15:00:00", rows[1].value)
        assertEquals("Tue 29 Dec 2026, 15:00", rows[1].readable)
        assertNull(rows[0].readable)
    }

    @Test
    fun `a tool is named in words, without the server it is on`() {
        // Act
        val title = proposal("rules__create_hold", "reversible_write", "{}").title

        // Assert
        assertEquals("Create hold", title)
    }

    @Test
    fun `what can't be undone says so`() {
        // Act
        val consequence = proposal("rules__send_email", "irreversible_write", "{}").consequence

        // Assert
        assertEquals("Changes something outside Groot. It can't be undone.", consequence)
    }

    @Test
    fun `a made tool shows what it may reach, also when that is nothing`() {
        // Arrange
        val tool = proposal(
            "toolbox__save_tool_with_access", "irreversible_write",
            """{"name": "exchange_rate", "purpose": "Rates", "sites": ["api.example.com"], "uses": ["rules__schedule"],
                "parameters": [{"name": "days", "type": "int", "default": 7}], "script": "return 1"}""")

        // Act
        val rows = tool.rows.associate { it.name to it.value }

        // Assert
        assertEquals("New tool: Exchange rate", tool.title)
        assertEquals("api.example.com", rows["May read websites"])
        assertEquals("none", rows["May read folders"])
        assertEquals("days (whole number, 7 if left out)", rows["Takes"])
        assertEquals("return 1", tool.script)
        assertTrue(tool.warning.orEmpty().contains("send requests to api.example.com"))
    }
}
