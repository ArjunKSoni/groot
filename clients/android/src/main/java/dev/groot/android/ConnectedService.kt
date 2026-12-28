package dev.groot.android

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.os.IBinder
import androidx.core.app.NotificationCompat
import com.chaquo.python.Python
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONArray
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.concurrent.atomic.AtomicBoolean

class ConnectedService : Service() {
    private val scope = CoroutineScope(Dispatchers.IO + Job())
    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("groot_connected", "Groot connection", NotificationManager.IMPORTANCE_LOW))
        startForeground(41, NotificationCompat.Builder(this, "groot_connected").setSmallIcon(android.R.drawable.ic_menu_info_details).setContentTitle("Groot is connected").setOngoing(true).build())
        scope.launch {
            while (isActive) {
                runCatching {
                    GrootRuntime.start(this@ConnectedService)
                    scheduleReminders()
                }
                delay(15_000)
            }
        }
    }
    private fun scheduleReminders() {
        val python = Python.getInstance().getModule("groot_android")
        val rows = JSONArray(python.callAttr("request", "GET", "/phone/reminders", "").toString())
        val zone = ZoneId.systemDefault()
        for (index in 0 until rows.length()) {
            val item = rows.getJSONObject(index)
            val whenDue = runCatching { LocalDateTime.parse(item.getString("due_at")).atZone(zone).toInstant().toEpochMilli() }.getOrNull() ?: continue
            if (whenDue > System.currentTimeMillis() - 60_000) AlarmReceiver.schedule(this, item.getString("id"), whenDue, item.getString("text"))
        }
    }
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int) = START_STICKY
    override fun onBind(intent: Intent?): IBinder? = null
    override fun onDestroy() { scope.cancel(); super.onDestroy() }
}
