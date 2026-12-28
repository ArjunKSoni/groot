// The notifications: what Groot tells you, an answer that came while the app was away, and
// the quiet one Android asks for while Groot works in the background.
package dev.groot.android

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import java.util.concurrent.atomic.AtomicInteger

object Notices {
    const val WORKING = 1
    private const val REMINDER_DUE = 2
    private const val FIRST = 100
    private const val TOLD = "told"
    private const val ANSWERS = "answers"
    private const val AT_WORK = "at_work"

    private lateinit var app: Context
    private val next = AtomicInteger(FIRST)

    fun prepare(context: Context) {
        app = context
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannels(
            listOf(
                NotificationChannel(TOLD, "Reminders, briefings and alerts", NotificationManager.IMPORTANCE_HIGH),
                NotificationChannel(ANSWERS, "Answers", NotificationManager.IMPORTANCE_DEFAULT),
                NotificationChannel(AT_WORK, "While Groot works", NotificationManager.IMPORTANCE_LOW),
            )
        )
        // Those of versions before.
        for (old in listOf("groot_updates", "groot_reminders", "groot_connected")) manager.deleteNotificationChannel(old)
    }

    val areAllowed: Boolean
        get() = ContextCompat.checkSelfPermission(app, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED

    /** A reminder, a briefing or an alert, as every other device of the user's shows it. */
    fun tell(title: String, body: String) = show(next.getAndIncrement(), long(TOLD, title, body))

    fun answer(question: String, text: String) = show(next.getAndIncrement(), long(ANSWERS, question, text))

    /** Said when a reminder is due and Groot didn't get to it: which one, it can't tell. */
    fun reminderDue() = show(REMINDER_DUE, long(TOLD, "Groot", "A reminder is due. Open Groot to see it."))

    fun working(): Notification = notice(AT_WORK)
        .setContentTitle(if (Choices.staysConnected) "Groot stays connected" else "Groot is working")
        .setOngoing(true).setSilent(true).setShowWhen(false).build()

    fun clearAnswers() {
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.activeNotifications.filter { it.notification.channelId == ANSWERS }.forEach { manager.cancel(it.id) }
    }

    private fun long(channel: String, title: String, body: String): Notification =
        notice(channel).setContentTitle(title).setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body)).setAutoCancel(true).build()

    private fun notice(channel: String) = NotificationCompat.Builder(app, channel)
        .setSmallIcon(R.drawable.seedling).setColor(app.getColor(R.color.accent)).setContentIntent(open())

    private fun open(): PendingIntent = PendingIntent.getActivity(
        app, 0, Intent(app, MainActivity::class.java).setAction(Intent.ACTION_MAIN), PendingIntent.FLAG_IMMUTABLE)

    private fun show(id: Int, notice: Notification) {
        if (areAllowed) NotificationManagerCompat.from(app).notify(id, notice)
    }
}
