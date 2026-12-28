package dev.groot.android

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.chaquo.python.Python

class AlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getStringExtra(EXTRA_ID) ?: return
        if (intent.action == ACTION_DONE) {
            try { Python.getInstance().getModule("groot_android").callAttr("mark_delivered", id) } catch (_: Exception) { }
            context.getSystemService(NotificationManager::class.java).cancel(id.hashCode())
            return
        }
        if (intent.action != ACTION_DUE) return
        val text = intent.getStringExtra(EXTRA_TEXT) ?: return
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("groot_reminders", "Groot reminders", NotificationManager.IMPORTANCE_HIGH))
        val open = PendingIntent.getActivity(context, id.hashCode(), Intent(context, MainActivity::class.java).putExtra("reminder", text), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val done = PendingIntent.getBroadcast(context, id.hashCode() xor 1, Intent(context, AlarmReceiver::class.java).setAction(ACTION_DONE).putExtra(EXTRA_ID, id), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        manager.notify(id.hashCode(), NotificationCompat.Builder(context, "groot_reminders").setSmallIcon(android.R.drawable.ic_popup_reminder).setContentTitle("Groot reminder").setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text)).setContentIntent(open).setAutoCancel(true).addAction(0, "Done", done).build())
        try { Python.getInstance().getModule("groot_android").callAttr("mark_delivered", id) } catch (_: Exception) { }
    }
    companion object {
        const val ACTION_DUE = "dev.groot.android.REMINDER_DUE"
        const val ACTION_DONE = "dev.groot.android.REMINDER_DONE"
        const val EXTRA_ID = "reminder_id"
        const val EXTRA_TEXT = "reminder_text"
        fun schedule(context: Context, id: String, at: Long, text: String) {
            val manager = context.getSystemService(AlarmManager::class.java)
            val pending = PendingIntent.getBroadcast(context, id.hashCode(), Intent(context, AlarmReceiver::class.java).setAction(ACTION_DUE).putExtra(EXTRA_ID,id).putExtra(EXTRA_TEXT,text), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            if (Build.VERSION.SDK_INT >= 31 && !manager.canScheduleExactAlarms()) manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pending)
            else manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pending)
        }
    }
}
