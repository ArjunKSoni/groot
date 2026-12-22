"""The agent loop. Provider-neutral and MCP-only: it knows tools solely through the hub."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from groot.agent.instant import Instant, is_browser
from groot.agent.prompt import QUIET_MARK, build_system_prompt, build_user_turn
from groot.domain.permissions import Decision, PermissionLevel, RunState, decide
from groot.domain.screen import UNCHANGED, ScreenCapture
from groot.domain.timing import MODEL, TOOL, Timings
from groot.errors import ToolError
from groot.llm.base import (
    BaseLLMProvider,
    ImageInput,
    LLMSession,
    StopReason,
    ToolCall,
    ToolOutcome,
    Usage,
)
from groot.storage.actions import ActionStore, PendingAction
from groot.storage.writes import Write, WriteLog, ref_of
from groot.tools.hub import SEPARATOR, ToolHub


class Outcome(StrEnum):
    OK = "ok"
    REFUSED = "refused"
    TRUNCATED = "truncated"
    MAX_ROUNDS = "max_rounds"


@dataclass
class AgentRun:
    answer: str = ""
    outcome: Outcome = Outcome.OK
    usage: Usage = field(default_factory=Usage)
    tools_called: list[str] = field(default_factory=list)
    proposals: list[PendingAction] = field(default_factory=list)
    # Text for the client to type into the user's focused field (local_input).
    fills: list[str] = field(default_factory=list)
    # Whether a step ran on the user's Mac (local_control): the run then gets
    # the larger round budget a task needs.
    controlled: bool = False
    # A tool failed or asked the user for a yes: the reply is then always spoken.
    must_speak: bool = False
    # Whether a voice client reads the answer aloud (see `_keep_quiet`).
    speak: bool = True
    # Time spent waiting for the model and in each tool, for `groot perf`.
    timings: Timings = field(default_factory=Timings)


@dataclass
class Conversation:
    """One model conversation, kept for a few minutes so the user can follow up.

    It holds the transcript (inside the session) and what the conversation has
    been exposed to, so a follow-up stays tainted once anything has read other
    people's text. Kept in memory only, never written to disk.
    """

    session: LLMSession
    state: RunState = field(default_factory=RunState)
    questions: int = 0


_FALLBACK_ANSWERS = {
    Outcome.REFUSED: "I can't help with that one.",
    Outcome.TRUNCATED: "My answer ran too long and was cut off. Try a narrower question.",
    Outcome.MAX_ROUNDS: "I couldn't finish looking that up. Try a narrower question.",
}

# The computer server's step result names the app in front (`as_content`).
_FRONT_APP = re.compile(r"Front app: (.+)\.$")
COMPUTER = "computer"

_QUIET = re.compile(re.escape(QUIET_MARK) + r"\s*", re.IGNORECASE)
# Words that ask Groot to say something back: such a reply is always spoken.
_ASKS_TO_HEAR = re.compile(
    r"\b(tell|say|speak|read|aloud|out loud|let me know|announce|confirm)\b", re.IGNORECASE
)


class AgentLoop:
    def __init__(
        self,
        provider: BaseLLMProvider,
        hub: ToolHub,
        actions: ActionStore,
        *,
        writes: WriteLog,
        max_rounds: int,
        control_rounds: int | None = None,
    ) -> None:
        """`control_rounds` is the budget once a run starts a task on the Mac,
        one round per step; without it a task gets `max_rounds` like a question."""
        self._provider = provider
        self._hub = hub
        self._actions = actions
        self._writes = writes
        self._max_rounds = max_rounds
        self._control_rounds = max(max_rounds, control_rounds or max_rounds)

    @property
    def provider(self) -> BaseLLMProvider:
        return self._provider

    def start(self, profile: str) -> Conversation:
        """Open a new conversation. The system prompt and tool list stay fixed for its life."""
        session = self._provider.open_session(
            system=build_system_prompt(profile), tools=self._hub.specs()
        )
        return Conversation(session)

    async def run(
        self,
        question: str,
        conversation: Conversation,
        *,
        now: datetime,
        request_id: str,
        screen: ScreenCapture | None = None,
        can_fill: bool = False,
        can_control: bool = False,
    ) -> AgentRun:
        """Answer one question, the first in `conversation` or a follow-up.

        `screen` is the user's front window, captured because they asked: other
        people's text, so the conversation is tainted from here on. `can_fill`
        says whether the client can type into the user's focused field this time,
        and `can_control` whether it can do steps on the user's Mac.
        """
        image = None
        if screen is not None and screen.image_base64:
            image = ImageInput(screen.image_media_type, screen.image_base64)
        if screen is not None:
            conversation.state.read_untrusted = True
        session = conversation.session
        session.add_user_text(
            build_user_turn(question, now, screen, can_fill=can_fill, can_control=can_control),
            image,
        )
        conversation.questions += 1
        run = AgentRun()
        state = conversation.state

        rounds = 0
        while rounds < (self._control_rounds if run.controlled else self._max_rounds):
            rounds += 1
            with run.timings.measure(MODEL):
                turn = await session.complete()
            run.usage += turn.usage

            if turn.stop is StopReason.TOOL_USE and turn.tool_calls:
                outcomes = [
                    await self._execute(
                        call,
                        state,
                        run,
                        can_fill=can_fill,
                        can_control=can_control,
                        now=now,
                        request_id=request_id,
                    )
                    for call in turn.tool_calls
                ]
                run.must_speak = run.must_speak or any(o.is_error for o in outcomes)
                session.add_tool_outcomes(outcomes)
                continue

            if turn.stop is StopReason.REFUSAL:
                return self._finish(run, Outcome.REFUSED, turn.text, question)
            if turn.stop is StopReason.MAX_TOKENS:
                return self._finish(run, Outcome.TRUNCATED, turn.text, question)
            return self._finish(run, Outcome.OK, turn.text, question)

        return self._finish(run, Outcome.MAX_ROUNDS, "", question)

    async def _execute(
        self,
        call: ToolCall,
        state: RunState,
        run: AgentRun,
        *,
        can_fill: bool,
        can_control: bool,
        now: datetime,
        request_id: str,
    ) -> ToolOutcome:
        run.tools_called.append(call.name)
        tool = self._hub.get(call.name)
        if tool is None:
            return ToolOutcome(call.id, f"Unknown tool {call.name!r}.", is_error=True)
        if tool.tool_name in tool.server.approval_tools:
            run.must_speak = True
        filling = tool.permission is PermissionLevel.LOCAL_INPUT
        if filling and not can_fill:
            return ToolOutcome(
                call.id,
                "The user has no field to type into this time. Give the text in your answer.",
                is_error=True,
            )
        if filling and run.fills:
            return ToolOutcome(call.id, "Only one fill per answer.", is_error=True)
        controlling = tool.permission is PermissionLevel.LOCAL_CONTROL
        if controlling and not can_control:
            return ToolOutcome(
                call.id,
                "This client can't act on the user's Mac. Tell them to ask from the "
                "Groot helper (hold the talk keys or press the type shortcut).",
                is_error=True,
            )

        decision = decide(tool.permission, state, clean_run_only=tool.server.clean_run_only)
        if decision is Decision.DENY:
            return ToolOutcome(
                call.id,
                "Denied: this action cannot run in a conversation that has read "
                'content written by other people. Ask the user to say "new question" '
                "and then say it again.",
                is_error=True,
            )
        if decision is Decision.CONFIRM:
            # Never run: store the exact call for the user to confirm or reject.
            action = self._actions.propose(
                request_id=request_id,
                tool=call.name,
                arguments=call.arguments,
                permission=tool.permission,
                tainted=state.read_untrusted,
                now=now,
            )
            run.proposals.append(action)
            return ToolOutcome(
                call.id,
                f"Proposed as action {action.id}. It has NOT run: the user must confirm "
                "it first. Tell them what you proposed.",
            )

        try:
            with run.timings.measure(TOOL + call.name):
                result = await self._hub.call(tool, call.arguments)
        except ToolError as exc:
            return ToolOutcome(call.id, str(exc), is_error=True)
        if tool.server.untrusted_content:
            state.read_untrusted = True
        if controlling:
            # Clicks and keys change nothing Groot keeps: the request log
            # counts them by tool name, and there is nothing for history.
            run.controlled = run.controlled or not result.is_error
        elif tool.permission is not PermissionLevel.READ and not result.is_error:
            # Ran without asking: kept for `groot history`, by kind and id only.
            self._writes.record(
                Write(
                    now,
                    request_id,
                    call.name,
                    tool.permission,
                    ref_of(call.arguments, result.content),
                )
            )
        if filling and not result.is_error:
            # The client types this after the answer arrives; it never submits.
            run.fills.append(json.loads(result.content)["fill"])
            return ToolOutcome(call.id, "The text will be typed into the user's field.")
        return ToolOutcome(call.id, result.content, is_error=result.is_error, image=result.image)

    async def run_instant(
        self, instant: Instant, *, can_control: bool, now: datetime, request_id: str
    ) -> AgentRun | None:
        """Do an instant command's steps without the model, through the same
        checks as the model's own steps. None when it can't run here (no
        computer server, or a browser-only key outside a browser): the
        question then goes to the model."""
        calls = [
            ToolCall(f"instant-{index}", f"{COMPUTER}{SEPARATOR}{step.tool}", step.arguments)
            for index, step in enumerate(instant.steps)
        ]
        if not can_control or any(self._hub.get(call.name) is None for call in calls):
            return None
        # A fresh state: what the screen shows here reaches no model.
        state, run = RunState(), AgentRun()

        async def step(call: ToolCall) -> ToolOutcome:
            return await self._execute(
                call, state, run, can_fill=False, can_control=True, now=now, request_id=request_id
            )

        if instant.browser_only:
            seen = await step(ToolCall("instant-look", f"{COMPUTER}{SEPARATOR}screenshot", {}))
            front = _FRONT_APP.search(seen.content) if not seen.is_error else None
            if front is None or not is_browser(front[1]):
                return None
        moved = False
        for call in calls:
            outcome = await step(call)
            if outcome.is_error:
                run.must_speak = True
                return self._finish(run, Outcome.OK, f"Couldn't do that. {outcome.content}", "")
            moved = moved or UNCHANGED not in outcome.content
        run.controlled = True
        if not moved:
            # Said aloud: a scroll at the end of a page looks like nothing happened.
            run.must_speak = True
            return self._finish(run, Outcome.OK, "Nothing changed on screen.", "")
        return self._finish(run, Outcome.OK, QUIET_MARK + instant.done, "")

    @staticmethod
    def _finish(run: AgentRun, outcome: Outcome, text: str, question: str) -> AgentRun:
        marked = _QUIET.match(text.lstrip()) is not None
        run.outcome = outcome
        run.answer = _QUIET.sub("", text).strip() or _FALLBACK_ANSWERS.get(outcome, "")
        run.speak = not (marked and _keep_quiet(run, question))
        return run


def _keep_quiet(run: AgentRun, question: str) -> bool:
    """Whether a reply the model marked quiet may really stay unspoken.

    Only a finished task on the Mac whose steps all worked, with nothing
    waiting for the user, nothing typed, no question back and no request to
    hear something: the screen already shows the result.
    """
    return (
        run.outcome is Outcome.OK
        and run.controlled
        and not run.must_speak
        and not run.proposals
        and not run.fills
        and bool(run.answer)
        and not run.answer.endswith("?")
        and _ASKS_TO_HEAR.search(question) is None
    )
