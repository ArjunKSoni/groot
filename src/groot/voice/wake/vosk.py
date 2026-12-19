"""A light wake listener: Vosk limited to the wake phrases, cheap enough to run
all day on a Raspberry Pi. Words the model doesn't know can't be heard, so
`voice_wake_phrases` should be spelled with words it knows: the runtime checks
that it knows at least one complete phrase at startup."""

import json
from typing import TYPE_CHECKING

from groot.errors import VoiceError
from groot.voice.audio import SAMPLE_RATE
from groot.voice.base import WakeDetector, WakeStream
from groot.voice.models import vosk_model_path
from groot.voice.phrases import contains, phrases
from groot.voice.stt.vosk import model

if TYPE_CHECKING:
    import vosk


class VoskWake(WakeDetector):
    name = "vosk"

    def prepare(self) -> None:
        voice = model(vosk_model_path(self.settings))
        wake = phrases(self.settings.voice_wake_phrases)
        # Most small models embed their vocabulary in the graph.
        self._known = [
            phrase
            for phrase in wake
            if all(voice.vosk_model_find_word(word) >= 0 for word in phrase)
        ]
        if not self._known:
            raise VoiceError(
                "the Vosk model knows no complete wake phrase. Add a sound-alike "
                "to GROOT_VOICE_WAKE_PHRASES or set GROOT_VOICE_WAKE=phrase"
            )

    def open(self) -> WakeStream:
        import vosk

        wake = self._known
        grammar = json.dumps([" ".join(phrase) for phrase in wake] + ["[unk]"])
        recognizer = vosk.KaldiRecognizer(
            model(vosk_model_path(self.settings)), SAMPLE_RATE, grammar
        )
        return _VoskWakeStream(recognizer, wake)


class _VoskWakeStream(WakeStream):
    def __init__(self, recognizer: "vosk.KaldiRecognizer", wake: list[list[str]]) -> None:
        self._recognizer = recognizer
        self._wake = wake

    def feed(self, frame: bytes) -> bool:
        if self._recognizer.AcceptWaveform(frame):
            said = json.loads(self._recognizer.Result()).get("text", "")
        else:
            said = json.loads(self._recognizer.PartialResult()).get("partial", "")
        if contains(said, self._wake):
            self._recognizer.Reset()
            return True
        return False

    def close(self) -> None:
        self._recognizer.Reset()
