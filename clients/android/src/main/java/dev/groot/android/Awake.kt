// Android puts an app to sleep once it leaves the screen. This keeps Groot going while it
// has something to finish (a question, a sign-in, joining your devices), or for as long as
// "Stay connected" is on, and shows that it does.
package dev.groot.android

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.util.Log
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Called on the main thread only. */
object Awake {
    private lateinit var app: Context
    private var holding = 0
    internal var service: GrootService? = null

    fun prepare(context: Context) {
        app = context
    }

    val isNeeded get() = holding > 0 || Choices.staysConnected

    /** Goes on until `work` is done, whatever the user does meanwhile. */
    suspend fun <T> during(work: suspend () -> T): T {
        hold()
        try {
            return work()
        } finally {
            release()
        }
    }

    fun hold() {
        holding++
        update()
    }

    fun release() {
        holding--
        update()
    }

    fun stayConnected(on: Boolean) {
        Choices.stayConnected(on)
        update()
    }

    /** Starts or ends it, by whether it is needed. */
    fun update() {
        service?.let { return it.update() }
        if (!isNeeded) return
        try {
            ContextCompat.startForegroundService(app, Intent(app, GrootService::class.java))
        } catch (problem: IllegalStateException) {
            // The app is away already, so Android says no: it goes on for as long as it is let.
            Log.w("Groot", "can't go on in the background: ${problem.javaClass.simpleName}")
        }
    }
}

class GrootService : Service() {
    private var latestStart = 0
    private var staying: Job? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        latestStart = startId
        Awake.service = this
        // At once, so that nothing that ends meanwhile takes the service from under it.
        if (intent?.action == RING) groot.scope.launch(Dispatchers.Main.immediate) { Alarms.ring(this@GrootService) }
        update()
        return if (Choices.staysConnected) START_STICKY else START_NOT_STICKY
    }

    /** Shows what it is there for now, or ends when it isn't needed any more. */
    fun update() {
        ServiceCompat.startForeground(
            this, Notices.WORKING, Notices.working(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        if (Choices.staysConnected) stay() else staying?.cancel()
        // Not when it has just been started once more: Android would take that for a crash.
        if (Awake.isNeeded || !stopSelfResult(latestStart)) return
        Awake.service = null
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    }

    /** Groot runs and syncs by itself. What comes of it (a reminder set on another device)
     * is planned for the time after this process too. */
    private fun stay() {
        if (staying?.isActive == true) return
        staying = groot.scope.launch {
            while (true) {
                Groot.start()
                Alarms.plan(this@GrootService)
                delay(PLAN_EVERY)
            }
        }
    }

    override fun onDestroy() {
        staying?.cancel()
        if (Awake.service === this) Awake.service = null
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        const val RING = "dev.groot.android.RING"
        private const val PLAN_EVERY = 5 * 60_000L
    }
}
