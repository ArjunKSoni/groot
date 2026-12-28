package dev.groot.android

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.time.ZoneId

object GrootRuntime {
    @Volatile private var started = false
    private var configCopied = false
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
        if (!configCopied) {
            copyConfig(context, "config", File(context.filesDir, "groot/config"))
            configCopied = true
        }
        Python.getInstance().getModule("groot_android").callAttr(
            "start", context.filesDir.absolutePath, ZoneId.systemDefault().id
        )
        started = true
    }

    private fun copyConfig(context: Context, path: String, target: File) {
        val children = context.assets.list(path).orEmpty()
        if (children.isEmpty()) {
            context.assets.open(path).use { input ->
                target.outputStream().use { output -> input.copyTo(output) }
            }
        } else {
            target.mkdirs()
            for (name in children) copyConfig(context, "$path/$name", File(target, name))
        }
    }
}
