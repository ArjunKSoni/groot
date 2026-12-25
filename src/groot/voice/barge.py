"""Stopping Groot while it answers aloud in a conversation (barge-in).

The microphone stays open while an awake Groot speaks, and it keeps speaking
through background noise, other people talking and its own voice coming back
from the speakers. Only a clear call stops it: a stop phrase
(`voice_interrupt_phrases`: "stop", "wait", "hold on"...) or the wake phrase.
When questions are transcribed at the end, a streaming wake recognizer can
still listen for stop phrases. Otherwise only a wake phrase stops speech.
"""

from collections.abc import Callable

from groot.voice.base import Transcriber, TranscriptStream, WakeDetector, WakeStream
from groot.voice.phrases import contains, occurrences, tokens, words


def talks_over(heard: str, spoken: str, stops: list[list[str]]) -> bool:
    """Whether a stop phrase was heard while Groot said `spoken`, more often
    than Groot's own answer says it, so its own voice can't stop it."""
    # The last word may still be forming ("wait" before "waiting").
    settled = words(heard)[:-1]
    # Most frames contain no stop phrase. Only scan the growing reply if
    # there's something to distinguish from the speaker's own voice.
    for stop in stops:
        count = occurrences(settled, stop)
        if count and count > occurrences(words(spoken), stop):
            return True
    return False


def after_interrupt(
    question: str, spoken: str, stops: list[list[str]], sleeps: list[list[str]]
) -> str:
    """What was asked by stopping Groot: what follows the stop phrase, without
    the stop phrases and the rest of Groot's answer heard before it went quiet.
    "...meetings. Wait, three... what about Friday?" is "what about Friday?";
    a sleep phrase is kept to end the conversation; a stop alone is ""."""
    found = tokens(question)
    said = [word for _, word in found]
    own = words(spoken)
    # Where the person began: the first stop or sleep phrase Groot isn't saying itself.
    fresh = [phrase for phrase in stops + sleeps if not contains(spoken, [phrase])]
    start = next((at for at in range(len(said)) if _match(said, at, fresh)), None)
    if start is None:
        return ""
    for sleep in sleeps:
        end = start + len(sleep)
        if said[start:end] == sleep and _skip(said, end, stops, own) == len(said):
            return question[found[start][0].start() : found[end - 1][0].end()]
    rest = _skip(said, start, stops, own)
    return question[found[rest][0].start() :].strip() if rest < len(said) else ""


def _match(said: list[str], at: int, wanted: list[list[str]]) -> int:
    """The length of the phrase starting at `at`, or 0."""
    return next((len(phrase) for phrase in wanted if said[at : at + len(phrase)] == phrase), 0)


def _skip(said: list[str], at: int, stops: list[list[str]], own: list[str]) -> int:
    """Past stop phrases and words of Groot's answer (or the start of one)."""
    while at < len(said):
        if length := _match(said, at, stops):
            at += length
        elif any(word.startswith(said[at]) for word in own):
            at += 1
        else:
            break
    return at


class _StopListener(WakeStream):
    def __init__(
        self, stream: TranscriptStream, spoken: Callable[[], str], stops: list[list[str]]
    ) -> None:
        self._stream = stream
        self._spoken = spoken
        self._stops = stops

    def feed(self, frame: bytes) -> bool:
        self._stream.feed(frame)
        return talks_over(self._stream.partial(), self._spoken(), self._stops)

    def close(self) -> None:
        self._stream.cancel()


def listen_over(
    spoken: Callable[[], str], transcriber: Transcriber, wake: WakeDetector, stops: list[list[str]]
) -> WakeStream:
    """Listens while Groot speaks: `feed` is True once someone stops it.
    `spoken()` is what Groot is saying, read on every frame, since a streamed
    reply grows while it is said."""
    listener = transcriber if transcriber.streams_words else wake.transcriber
    if listener.streams_words:
        return _StopListener(listener.open(), spoken, stops)
    return wake.open()
