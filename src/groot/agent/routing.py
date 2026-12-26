"""Choose a stable subset of the registry. Routing never authorizes execution.

Anything that can be about the Mac gets every tool: a Mac conversation runs
in one session, so its transcript, screenshots and open connection survive
from one command to the next. Only a clear calendar or workspace question
gets a smaller set, and a conversation's set only ever widens.
"""

import re
from enum import StrEnum

from groot.agent.instant import phrase
from groot.domain.intent import normal
from groot.llm.base import ToolSpec
from groot.tools.hub import SEPARATOR


class Scope(StrEnum):
    ALL = "all"
    PERSONAL = "personal"
    WORK = "workspace"


_PERSONAL = re.compile(
    r"\b(calendar|meetings?|schedule|events?|inbox|emails?|mail|remind|reminders?|"
    r"remember|forget|to do|todos?|free tomorrow|free today|on tomorrow)\b"
)
_WORK = re.compile(r"\b(workspace|repository|repo|agent|research|notebook|codebase)\b")
# A step on the Mac, or something on the screen ("reply to this email").
_MAC = re.compile(
    r"^(open|click|tap|launch|play|pause|scroll|drag|press|switch to|move (this|the) window|"
    r"close|go to|zoom|draw|watch|type|search youtube|search google|show me on the map)\b"
    r"|\b(this|that|these|those) (email|mail|message|thread|invite|page|video|tab|window|"
    r"button|link|one)\b|\b(on|in) (the|my|this) (screen|window|browser)\b|\bhere\b"
)


def scope_for(question: str, *, can_control: bool, previous: Scope | None = None) -> Scope:
    """`previous` is the scope of the conversation this question follows up on."""
    words = normal(phrase(question))
    if can_control and _MAC.search(words):
        return Scope.ALL
    matches = {
        scope
        for pattern, scope in ((_PERSONAL, Scope.PERSONAL), (_WORK, Scope.WORK))
        if pattern.search(words)
    }
    if previous is not None:
        # A follow-up keeps what its conversation has, and anything new widens it.
        return previous if matches <= {previous} else Scope.ALL
    if len(matches) != 1 or _MAC.search(words):
        return Scope.ALL
    return matches.pop()


def covers(scope: Scope, wanted: Scope) -> bool:
    """Whether a conversation started with `scope` has every tool `wanted` needs."""
    return scope in (Scope.ALL, wanted)


def selected(tools: list[ToolSpec], scope: Scope) -> list[ToolSpec]:
    if scope == Scope.ALL:
        return tools
    servers = {"memory", "recall", "desk", "rules", "reminders", "todos"}
    if scope == Scope.WORK:
        servers.update(("workspace", "tasks"))
    return [t for t in tools if t.name.partition(SEPARATOR)[0] in servers]
