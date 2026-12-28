// "Ask Groot" in the quick settings: what the hotkey is on the Mac.
package dev.groot.android

import android.app.PendingIntent
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import androidx.core.service.quicksettings.PendingIntentActivityWrapper
import androidx.core.service.quicksettings.TileServiceCompat

class GrootTile : TileService() {
    override fun onStartListening() {
        // It is a button, never on or off.
        qsTile?.apply { state = Tile.STATE_INACTIVE }?.updateTile()
    }

    override fun onClick() = TileServiceCompat.startActivityAndCollapse(
        this, PendingIntentActivityWrapper(
            this, 0, MainActivity.intent(this, MainActivity.ASK), PendingIntent.FLAG_UPDATE_CURRENT, false))
}
