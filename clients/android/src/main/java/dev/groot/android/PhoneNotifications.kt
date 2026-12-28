package dev.groot.android

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import androidx.core.app.NotificationCompat

object PhoneNotifications {
    @Volatile private var context: Context? = null
    @JvmStatic fun install(app: Context) { context = app.applicationContext }
    @JvmStatic fun show(title: String, body: String) {
        val app = context ?: return
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("groot_updates", "Groot updates", NotificationManager.IMPORTANCE_DEFAULT))
        val id = (title + body).hashCode()
        manager.notify(id, NotificationCompat.Builder(app, "groot_updates").setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(title).setContentText(body).setStyle(NotificationCompat.BigTextStyle().bigText(body)).setContentIntent(android.app.PendingIntent.getActivity(app, id, android.content.Intent(app, MainActivity::class.java), android.app.PendingIntent.FLAG_UPDATE_CURRENT or android.app.PendingIntent.FLAG_IMMUTABLE)).setAutoCancel(true).build())
    }
}
