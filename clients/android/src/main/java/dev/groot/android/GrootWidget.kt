// Groot's field on the home screen: a tap on it to type, a tap on the microphone to speak.
package dev.groot.android

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.widget.RemoteViews

class GrootWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val views = RemoteViews(context.packageName, R.layout.groot_widget)
        views.setOnClickPendingIntent(R.id.groot_widget_ask, open(context, MainActivity.ASK))
        views.setOnClickPendingIntent(R.id.groot_widget_listen, open(context, MainActivity.LISTEN))
        manager.updateAppWidget(ids, views)
    }

    private fun open(context: Context, action: String) = PendingIntent.getActivity(
        context, 0, MainActivity.intent(context, action), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
}
