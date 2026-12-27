"""Hears the wake phrase with the configured transcriber: no extra model, any
language it knows. Best with engines that report words as they come (apple,
vosk); with whisper it checks each thing said once a pause ends it."""

from groot.config import Settings
from groot.voice.audio import FRAME_SECONDS, loudness
from groot.voice.base import Transcriber, TranscriptStream, WakeDetector, WakeStream
from groot.voice.endpoint import Endpointer
from groot.voice.phrases import contains, phrases
from groot.voice.stt.apple import AppleTranscriber

# A wake phrase is short: anything longer is talk to someone else, started afresh.
LONGEST_SECONDS = 8.0


class PhraseWake(WakeDetector):
    name = "phrase"

    def prepare(self) -> None:
        self.transcriber.prepare()

    def open(self) -> WakeStream:
        return _PhraseStream(self)


class AppleWake(PhraseWake):
    """Apple listens for the name. Replay the wake and question to the selected STT."""

    name = "apple"
    preroll_seconds = LONGEST_SECONDS

    def __init__(self, settings: Settings, transcriber: Transcriber) -> None:
        if not isinstance(transcriber, AppleTranscriber):
            transcriber = AppleTranscriber(settings)
        super().__init__(settings, transcriber)


class _PhraseStream(WakeStream):
    def __init__(self, detector: PhraseWake) -> None:
        self._detector = detector
        self._wake = phrases(detector.settings.voice_wake_phrases)
        self._pause = detector.settings.voice_pause_seconds
        self._released = False
        self._stream = detector.transcriber.open_wake()
        self._endpointer = Endpointer(self._pause, LONGEST_SECONDS)
        self._at = 0.0

    def feed(self, frame: bytes) -> bool:
        self._at += FRAME_SECONDS
        self._endpointer.sounded(self._at, loudness(frame))
        if self._stream.feed(frame):
            self._endpointer.heard(self._at)
        if contains(self._stream.partial(), self._wake):
            return True
        if self._endpointer.finished(self._at):
            utterance = self._stream.finish()
            matched = contains(utterance, self._wake)
            if matched or contains(self._stream.partial(), self._wake):
                # A late partial can wake us, but only a verified final
                # transcript may supply a question in the same breath.
                self.utterance = utterance if matched else ""
                self._released = True
                return True
            self._restart()
        elif (
            not self._detector.transcriber.streams_words
            and not self._endpointer.started
            and self._at >= LONGEST_SECONDS
            and not self._stream.partial()
        ):
            # Bound batch audio, but keep streaming recognizers warm. A quiet
            # stream may still be decoding the start of the wake phrase.
            self._stream.cancel()
            self._restart()
        return False

    def _restart(self) -> None:
        self.generation += 1
        self._stream = self._detector.transcriber.open_wake()
        self._endpointer = Endpointer(self._pause, LONGEST_SECONDS)
        self._at = 0.0

    def take_stream(self) -> TranscriptStream | None:
        if self._released:
            return None
        self._released = True
        return self._stream

    def close(self) -> None:
        if not self._released:
            self._released = True
            self._stream.cancel()
