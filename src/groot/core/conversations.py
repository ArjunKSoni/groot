"""The conversation the user can follow up on.

A question asked within `window` of the last answer continues that
conversation; anything later, or a question starting "new question", starts
fresh. A question asked in a conversation session (the helper's ⌥⇧/, which
keeps listening until it is pressed again) continues it however long the pause
was. There is one user, so there is one conversation, whichever client asks.
It lives in memory only: a restart forgets it, and nothing is written to disk.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from groot.agent.loop import Conversation

# A conversation this long starts fresh, so the transcript (and its cost) stays small.
MAX_QUESTIONS = 10
# A session is one long talk, so it carries on longer before starting fresh.
MAX_SESSION_QUESTIONS = 30

_FRESH_START = re.compile(r"^\s*new (?:question|topic|conversation)\b[\s,.:;!?-]*", re.IGNORECASE)


def fresh_start(text: str) -> tuple[bool, str]:
    """Whether `text` asks to start fresh ("New question: ..."), and the question without it."""
    match = _FRESH_START.match(text)
    if match is None:
        return False, text
    return True, text[match.end() :]


@dataclass
class _Kept:
    conversation: Conversation
    last_answer: datetime


class Conversations:
    def __init__(self, window: timedelta) -> None:
        self._window = window
        self._kept: _Kept | None = None

    def take(self, now: datetime, *, in_session: bool = False) -> Conversation | None:
        """The conversation to continue, if one is still open.

        In a session the window does not apply: the user is still talking.
        Taking it empties the slot, so a second question asked before the first
        is answered starts its own conversation instead of sharing a transcript.
        """
        kept, self._kept = self._kept, None
        if kept is None:
            return None
        if not in_session and now - kept.last_answer > self._window:
            return None
        limit = MAX_SESSION_QUESTIONS if in_session else MAX_QUESTIONS
        if kept.conversation.questions >= limit:
            return None
        return kept.conversation

    def keep(self, conversation: Conversation, now: datetime, *, in_session: bool = False) -> None:
        """Keep a conversation whose last question was answered, for follow-ups.

        A session keeps it even with follow-ups turned off: that is what it is for.
        """
        if in_session or self._window > timedelta(0):
            self._kept = _Kept(conversation, now)

    def forget(self) -> None:
        self._kept = None
