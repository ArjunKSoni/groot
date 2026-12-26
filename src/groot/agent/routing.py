"""Choose a stable subset of the registry. Routing never authorizes execution."""

import re
from enum import StrEnum

from groot.agent.instant import phrase
from groot.domain.intent import normal
from groot.llm.base import ToolSpec
from groot.tools.hub import SEPARATOR


class Scope(StrEnum):
    ALL = "all"
    PERSONAL = "personal"
    MAC = "mac"
    NAVIGATION = "navigation"
    WORK = "workspace"


_PERSONAL = re.compile(
    r"\b(calendar|meetings?|schedule|events?|inbox|emails?|mail|remind|reminders?|"
    r"remember|forget|to do|todos?|free tomorrow|free today|on tomorrow)\b"
)
_WORK = re.compile(r"\b(workspace|repository|repo|agent|research|notebook|codebase)\b")
_MAC = re.compile(
    r"^(open|click|tap|launch|play|pause|scroll|drag|press|switch to|move (this|the) window|"
    r"close|go to|zoom|draw|watch|type|search youtube|search google|show me on the map)\b"
)


# Navigation needs to see the results before choosing a target. No drag,
# drawing or batch schemas. Always keep confirmation and visual fallback.
_NAVIGATION = frozenset(
    {
        "click",
        "open_url",
        "open_app",
        "press_key",
        "screenshot",
        "zoom",
        "scroll",
        "wait_for",
        "confirm",
        "move_pointer",
    }
)


def scope_for(question: str, *, can_control: bool, previous: Scope = Scope.ALL) -> Scope:
    words = normal(phrase(question))
    matches = [
        scope
        for pattern, scope in ((_PERSONAL, Scope.PERSONAL), (_MAC, Scope.MAC), (_WORK, Scope.WORK))
        if pattern.search(words)
    ]
    if not matches and re.match(
        r"^(and|what about|how about|also|then|it|that|the other|again|why)\b", words
    ):
        return previous
    if len(matches) != 1 or (matches[0] == Scope.MAC and not can_control):
        return Scope.ALL
    if (
        matches[0] == Scope.MAC
        and re.match(r"^(play|watch|pause|click|tap|scroll)\b", words)
        and not re.search(
            r"\b(and|then|after|before|while|seconds?|minutes?|drag|type|hold|draw)\b", words
        )
    ):
        return Scope.NAVIGATION
    return matches[0]


def selected(tools: list[ToolSpec], scope: Scope) -> list[ToolSpec]:
    if scope == Scope.ALL:
        return tools
    if scope == Scope.NAVIGATION:
        return [
            tool
            for tool in tools
            if tool.name.startswith("computer__")
            and tool.name.partition(SEPARATOR)[2] in _NAVIGATION
        ]
    servers = {"memory", "recall", "desk"}
    if scope == Scope.MAC:
        servers.update(("computer", "tasks"))
    else:
        servers.update(("rules", "reminders", "todos"))
        if scope == Scope.WORK:
            servers.update(("workspace", "tasks"))
    return [t for t in tools if t.name.partition(SEPARATOR)[0] in servers]
