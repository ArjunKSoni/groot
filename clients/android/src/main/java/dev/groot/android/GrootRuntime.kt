package dev.groot.android

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

object GrootRuntime {
    @Volatile private var started = false
    @Volatile private var appContext: Context? = null

    fun prepare(context: Context) {
        appContext = context.applicationContext
        PhoneNotifications.install(context)
    }

    fun ensure() { start(appContext ?: error("Groot has not been initialized")) }

    @Synchronized fun start(context: Context) {
        if (started) return
        appContext = context.applicationContext
        PhoneNotifications.install(context)
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        Python.getInstance().getModule("groot_android").callAttr("start", context.filesDir.absolutePath, context.assets)
        started = true
    }
}
