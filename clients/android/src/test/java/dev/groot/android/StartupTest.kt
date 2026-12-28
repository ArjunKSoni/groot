package dev.groot.android

import java.io.File
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class StartupTest {
    @get:Rule val folder = TemporaryFolder()

    @Test
    fun `configuration is reused until the app changes`() {
        // Arrange
        val config = folder.newFolder()
        var copies = 0
        val copy = {
            copies++
            File(config, "servers.toml").writeText("registry")
        }
        installConfig(config, "first", copy)

        // Act
        installConfig(config, "first", copy)
        val same = copies
        installConfig(config, "second", copy)

        // Assert
        assertEquals(1, same)
        assertEquals(2, copies)
    }

    @Test
    fun `a missing registry is restored even on the same build`() {
        // Arrange
        val config = folder.newFolder()
        val registry = File(config, "servers.toml")
        installConfig(config, "same") { registry.writeText("registry") }
        Files.delete(registry.toPath())

        // Act
        installConfig(config, "same") { registry.writeText("restored") }

        // Assert
        assertEquals("restored", registry.readText())
    }
}
