package dev.groot.android

import android.service.voice.VoiceInteractionSession
import android.service.voice.VoiceInteractionSessionService

class GrootVoiceSessionService : VoiceInteractionSessionService() {
    override fun onNewSession(args: android.os.Bundle?): VoiceInteractionSession = GrootVoiceSession(this)
}

class GrootVoiceSession(context: android.content.Context) : VoiceInteractionSession(context) {
    override fun onShow(args: android.os.Bundle?, flags: Int) {
        super.onShow(args, flags)
        startAssistantActivity(android.content.Intent(context, MainActivity::class.java).setAction(android.content.Intent.ACTION_ASSIST).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_ACTIVITY_SINGLE_TOP))
        finish()
    }
}
