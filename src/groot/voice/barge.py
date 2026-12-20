"""Talking over Groot while it answers aloud in a conversation (barge-in).

The microphone stays open while an awake Groot speaks, so it also hears
Groot's own voice coming back from the speakers. That is no reason to stop.
With an engine that reports words as they come, Groot stops when most of the
latest words heard are ones it isn't saying, or at the wake phrase; with one
that only transcribes at the end (Whisper), the wake detector listens and
only the wake phrase stops it.
"""

from groot.voice.base import Transcriber, TranscriptStream, WakeDetector, WakeStream
from groot.voice.phrases import after_wake, contains, tokens, words

# Of the latest words heard, how many are weighed, and how many of them must be
# words Groot isn't saying. A misheard word of its own voice is one; someone
# talking over it is several.
RECENT_WORDS = 5
NEW_WORDS = 3


def talks_over(heard: str, spoken: str, wake: list[list[str]]) -> bool:
    """Whether what was heard while Groot said `spoken` is someone talking over it."""
    if contains(heard, wake) and not contains(spoken, wake):
        return True
    own = words(spoken)
    # The last word may still be forming ("bud" before "budget").
    settled = words(heard)[:-1]
    return sum(not _said(word, own) for word in settled[-RECENT_WORDS:]) >= NEW_WORDS


def without_echo(question: str, spoken: str, wake: list[list[str]]) -> str:
    """What was asked over Groot, without the end of its own answer heard just before."""
    if contains(question, wake):
        return after_wake(question, wake)
    own = words(spoken)
    for token, word in tokens(question):
        if not _said(word, own):
            return question[token.start() :].strip()
    return ""


def _said(word: str, own: list[str]) -> bool:
    """A word of Groot's answer, or the start of one."""
    return any(said.startswith(word) for said in own)


class _WordsOver(WakeStream):
    def __init__(self, stream: TranscriptStream, spoken: str, wake: list[list[str]]) -> None:
        self._stream = stream
        self._spoken = spoken
        self._wake = wake

    def feed(self, frame: bytes) -> bool:
        self._stream.feed(frame)
        return talks_over(self._stream.partial(), self._spoken, self._wake)

    def close(self) -> None:
        self._stream.cancel()


def listen_over(
    spoken: str, transcriber: Transcriber, wake: WakeDetector, wake_phrases: list[list[str]]
) -> WakeStream:
    """Listens while Groot says `spoken`: `feed` is True once someone talks over it."""
    if transcriber.streams_words:
        return _WordsOver(transcriber.open(), spoken, wake_phrases)
    return wake.open()
