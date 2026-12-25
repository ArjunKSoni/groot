"""A reply sent to a voice client a sentence at a time while the model writes it.

The voice client starts speaking the first sentence instead of waiting for the
whole reply. The quiet mark is never sent. A reply the model marks quiet after
a step on the Mac may stay unspoken, so it is held back and the client decides
with the whole reply in hand, as before; anywhere else the mark can't keep a
reply quiet, so it streams like any other. A reply with another request queued
behind it is held back too: the client stops listening for corrections once it
speaks, and the next task still needs them. A reply cut off half way is written
again from the start by the adapter: what was said of it is not said twice.
"""

import re
from collections.abc import Callable

from groot.agent.prompt import NOT_FOR_ME, QUIET_MARK

# Receives one sentence (or line) of the reply, in order.
Say = Callable[[str], None]

# The mark and what the model puts after it ("[quiet]: Opened.").
QUIET = re.compile(re.escape(QUIET_MARK) + r"[\s:;,.\-\u2013\u2014]*", re.IGNORECASE)

# A sentence ends at . ! ? followed by space, or at a line break. Only once the
# space has come is it certain: "3.5" and "e.g." without one stay together.
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")


class SpokenReply:
    """Collects one model turn's text as it streams and sends each sentence
    once it is complete. `may_stay_quiet` says whether a quiet mark could keep
    this reply unspoken (see `_keep_quiet` in the loop), and `held()`, asked
    before the first sentence goes, whether it must wait for the whole result.
    `overhearing` says it may turn out that nobody spoke to Groot: then nothing
    is said."""

    def __init__(
        self,
        say: Say,
        *,
        may_stay_quiet: bool,
        held: Callable[[], bool] = lambda: False,
        overhearing: bool = False,
    ) -> None:
        self._say = say
        self._may_stay_quiet = may_stay_quiet
        self._held = held
        self._overhearing = overhearing
        self._said: list[str] = []
        self._text = ""
        self._sent = 0
        # Whether it is held back; None until enough has come to tell.
        self._quiet: bool | None = None

    def feed(self, delta: str) -> None:
        """A piece of the reply as the model writes it."""
        self._text += delta
        if self._overhearing and NOT_FOR_ME in self._text.lower():
            self._quiet = True
        if self._quiet is None:
            self._settle_mark(final=False)
        if self._quiet is False:
            self._send(final=False)

    def finish(self, text: str) -> bool:
        """The turn's whole text: sends what is left. True when the reply went
        out in full, so the client must not say it again."""
        if not self._text.strip() or not text.strip().endswith(self._text.strip()):
            # Not streamed (an adapter that doesn't), or not this reply. What
            # comes before the answer in `text` was never meant to be said.
            return self._go_on(text)
        if self._quiet is None:
            self._settle_mark(final=True)
        if self._quiet:
            return False
        self._send(final=True)
        return bool(self._said)

    def _go_on(self, text: str) -> bool:
        """The reply was cut off after some of it was said, and `text` is it
        written again: says what follows the part already said. False when
        nothing was said, or the words are others, so all of it must be."""
        sentences = _sentences(QUIET.sub("", text))
        if not self._said or self._said[0] not in sentences:
            return False
        rest = sentences[sentences.index(self._said[0]) :]
        same = 0
        for before, now in zip(self._said, rest, strict=False):
            if before != now:
                break
            same += 1
        for sentence in rest[same:]:
            self._say(sentence)
        return True

    def _settle_mark(self, *, final: bool) -> None:
        """Decides, once enough has come, whether the reply is held back, and
        skips the mark when it is not."""
        start = self._text.lstrip()
        mark = QUIET_MARK.lower()
        if len(start) < len(mark) and mark.startswith(start.lower()) and not final:
            return  # Too little to tell yet.
        found = QUIET.match(start)
        if found is None:
            self._quiet = False
            return
        if self._may_stay_quiet:
            self._quiet = True
            return
        if found.end() == len(start) and not final:
            return  # What follows the mark may still be part of it.
        self._quiet = False
        self._sent = len(self._text) - len(start) + found.end()

    def _send(self, *, final: bool) -> None:
        pending = self._text[self._sent :]
        end = len(pending)
        if not final:
            boundaries = list(_BOUNDARY.finditer(pending))
            if not boundaries:
                return
            end = boundaries[-1].end()
        if not self._said and self._held():
            self._quiet = True
            return
        for sentence in _sentences(pending[:end]):
            self._said.append(sentence)
            self._say(sentence)
        self._sent += end


def _sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in _BOUNDARY.split(text) if sentence.strip()]
