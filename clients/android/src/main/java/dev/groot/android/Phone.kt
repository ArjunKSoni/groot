// What Groot asks of the phone it runs on: src/groot/integrations/android.py calls these by
// name, and nothing else does.
package dev.groot.android

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import computer.iroh.IrohAndroid

object Phone {
    private lateinit var app: Context
    private var hasLentNetwork = false

    fun prepare(context: Context) {
        app = context
        Notices.prepare(context)
    }

    /** What the user calls it. */
    @JvmStatic
    fun name(): String =
        Settings.Global.getString(app.contentResolver, Settings.Global.DEVICE_NAME)?.ifBlank { null } ?: Build.MODEL

    @JvmStatic
    fun system(): String = "Android ${Build.VERSION.RELEASE}"

    @JvmStatic
    fun notify(title: String, body: String) = Notices.tell(title, body)

    /** Opens a sign-in in the user's own browser. */
    @JvmStatic
    fun browse(url: String): Boolean = try {
        app.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true
    } catch (_: ActivityNotFoundException) {
        false
    }

    /** Lets iroh, the connection between the user's devices, ask Android which network and
     * name servers there are. `library` is the copy Groot's Python has loaded. */
    @JvmStatic
    @Synchronized
    @SuppressLint("UnsafeDynamicallyLoadedCode")
    fun lendNetwork(library: String) {
        if (hasLentNetwork) return
        System.load(library)
        IrohAndroid.installAndroidContext(app)
        hasLentNetwork = true
    }
}
