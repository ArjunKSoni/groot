// iroh's own way in for an Android app. Its library looks for exactly this name; the rest of
// its Kotlin side isn't needed, since Groot uses iroh from Python.
package computer.iroh

import android.content.Context

internal object IrohAndroid {
    @JvmStatic
    external fun installAndroidContext(context: Context)
}
