// The phone's own ears and voice: a spoken question becomes text and travels like a typed
// one, and its answer is said aloud. Nothing is recorded or kept, and other sound is never
// turned down.
package dev.groot.android

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale
import kotlinx.coroutines.launch

class Speech(private val app: GrootApp) {
    interface Listener {
        /** Words so far; they may still change. */
        fun hears(text: String)
        fun loudness(level: Float)
        fun heard(text: String)
        fun problem(message: String)
    }

    private var recognizer: SpeechRecognizer? = null

    /** Listens until a pause. Without a microphone or recognition it says why. */
    fun listen(listener: Listener) {
        when {
            SpeechRecognizer.isOnDeviceRecognitionAvailable(app) -> listen(listener, staysHere = true)
            SpeechRecognizer.isRecognitionAvailable(app) -> listen(listener, staysHere = false)
            else -> listener.problem("This phone has no speech recognition. Type your question instead.")
        }
    }

    /** `staysHere`: recognized on the phone itself. The phone's usual service may send what it
     * hears to its maker, so it is only for a language the phone hasn't got. */
    private fun listen(listener: Listener, staysHere: Boolean) {
        stopListening()
        val ears = if (staysHere) SpeechRecognizer.createOnDeviceSpeechRecognizer(app) else SpeechRecognizer.createSpeechRecognizer(app)
        recognizer = ears.apply {
            setRecognitionListener(Ears(listener, staysHere))
            startListening(
                Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                    .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    .putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, app.packageName)
            )
        }
    }

    fun stopListening() {
        recognizer?.destroy()
        recognizer = null
    }

    private inner class Ears(private val listener: Listener, private val staysHere: Boolean) : RecognitionListener {
        override fun onPartialResults(results: Bundle?) = first(results)?.let(listener::hears) ?: Unit

        override fun onRmsChanged(decibels: Float) = listener.loudness(((decibels + 2) / 12).coerceIn(0f, 1f))

        override fun onResults(results: Bundle?) {
            stopListening()
            first(results)?.let(listener::heard) ?: listener.problem(NOTHING)
        }

        override fun onError(error: Int) {
            stopListening()
            val lacksLanguage = error == SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED || error == SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE
            if (staysHere && lacksLanguage && SpeechRecognizer.isRecognitionAvailable(app)) return listen(listener, staysHere = false)
            listener.problem(
                when (error) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> NOTHING
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Allow Groot the microphone in the phone's settings."
                    SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER ->
                        "The phone's speech recognition can't reach its service."
                    else -> "The phone's speech recognition didn't work. Try again, or type."
                }
            )
        }

        private fun first(results: Bundle?): String? =
            results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.takeIf(String::isNotBlank)

        override fun onReadyForSpeech(params: Bundle?) = Unit
        override fun onBeginningOfSpeech() = Unit
        override fun onBufferReceived(buffer: ByteArray?) = Unit
        override fun onEndOfSpeech() = Unit
        override fun onEvent(eventType: Int, params: Bundle?) = Unit
    }

    private var voice: TextToSpeech? = null
    private var isVoiceReady = false
    private var ended: () -> Unit = {}

    /** Says `text`; `onEnd` comes on the main thread once it is over, stopped or impossible. */
    fun say(text: String, onEnd: () -> Unit) {
        hush()
        ended = onEnd
        if (isVoiceReady) return speak(text)
        voice?.shutdown()
        voice = TextToSpeech(app as Context) { status ->
            app.scope.launch {
                isVoiceReady = status == TextToSpeech.SUCCESS
                if (isVoiceReady) {
                    voice?.language = Locale.getDefault()
                    voice?.setOnUtteranceProgressListener(Progress())
                    speak(text)
                } else end()
            }
        }
    }

    private fun speak(text: String) {
        val limit = TextToSpeech.getMaxSpeechInputLength()
        val parts = text.chunked(limit)
        for ((index, part) in parts.withIndex()) {
            val how = if (index == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
            if (voice?.speak(part, how, null, if (index == parts.lastIndex) LAST else "part") != TextToSpeech.SUCCESS) return end()
        }
    }

    fun hush() {
        voice?.stop()
        end()
    }

    private fun end() {
        val then = ended
        ended = {}
        then()
    }

    private inner class Progress : UtteranceProgressListener() {
        override fun onStart(id: String?) = Unit
        override fun onDone(id: String?) = over(id)
        @Deprecated("Android still calls it")
        override fun onError(id: String?) = over(id)

        private fun over(id: String?) {
            if (id == LAST) app.scope.launch { end() }
        }
    }

    private companion object {
        const val NOTHING = "Groot didn't hear anything."
        const val LAST = "last"
    }
}
