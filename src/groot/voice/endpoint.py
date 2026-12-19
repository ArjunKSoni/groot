"""When someone has finished saying one thing: words, then a pause.

It goes by the transcriber's "words heard", not loudness, so a fan or a hum
never counts as speech. Time is measured in audio (seconds of frames fed), so
it behaves the same on a fast Mac and a busy Pi, and in tests.
"""

from dataclasses import dataclass

# Nobody says one thing for this long; it ends even if words keep coming.
LONGEST_SECONDS = 30.0


@dataclass
class Endpointer:
    pause: float
    longest: float = LONGEST_SECONDS
    _first: float | None = None
    _last: float | None = None

    def heard(self, at: float) -> None:
        if self._first is None:
            self._first = at
        self._last = at

    @property
    def started(self) -> bool:
        return self._first is not None

    def finished(self, at: float) -> bool:
        """Has the speaker said something and paused (or gone on too long)?"""
        if self._first is None or self._last is None:
            return False
        return at >= self._last + self.pause - 1e-9 or at >= self._first + self.longest - 1e-9
