// What is chosen for this phone alone and applies at once, as the Mac keeps its own
// (appearance, text size, speech). Everything else is a setting of the service.
package dev.groot.android

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit

object Choices {
    private lateinit var kept: SharedPreferences

    fun load(context: Context) {
        kept = context.getSharedPreferences("choices", Context.MODE_PRIVATE)
        appearance = read("appearance", Appearance.SYSTEM)
        textSize = read("textSize", TextSize.STANDARD)
        spokenResponses = kept.getBoolean("spokenResponses", true)
        boardOpensItself = kept.getBoolean("boardOpensItself", true)
        staysConnected = kept.getBoolean("staysConnected", false)
    }

    var appearance by mutableStateOf(Appearance.SYSTEM)
        private set
    var textSize by mutableStateOf(TextSize.STANDARD)
        private set
    /** Whether an answer to a spoken question is said aloud too. */
    var spokenResponses by mutableStateOf(true)
        private set
    /** Whether the board turns to what Groot has just drawn. */
    var boardOpensItself by mutableStateOf(true)
        private set
    /** Whether Groot goes on running, and syncing, while the app is away. */
    var staysConnected by mutableStateOf(false)
        private set

    fun choose(value: Appearance) {
        appearance = value
        kept.edit { putString("appearance", value.name) }
    }

    fun choose(value: TextSize) {
        textSize = value
        kept.edit { putString("textSize", value.name) }
    }

    fun speakResponses(on: Boolean) {
        spokenResponses = on
        kept.edit { putBoolean("spokenResponses", on) }
    }

    fun openBoardItself(on: Boolean) {
        boardOpensItself = on
        kept.edit { putBoolean("boardOpensItself", on) }
    }

    fun stayConnected(on: Boolean) {
        staysConnected = on
        kept.edit { putBoolean("staysConnected", on) }
    }

    private inline fun <reified T : Enum<T>> read(key: String, usual: T): T =
        enumValues<T>().firstOrNull { it.name == kept.getString(key, null) } ?: usual
}
