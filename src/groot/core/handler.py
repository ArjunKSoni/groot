"""handle(event): the single entry point every client and trigger goes through."""

import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from groot.agent import instant
from groot.agent.loop import AgentLoop, AgentRun, Outcome
from groot.config import Settings
from groot.core.conversations import Conversations, fresh_start
from groot.core.events import (
    ClientAction,
    Event,
    EventResult,
    JobName,
    Proposal,
    TimerEvent,
    UserMessage,
)
from groot.core.jobs.base import Job, JobResult
from groot.domain.timing import VOICE, Timings
from groot.errors import ConfigError, GrootError
from groot.memory.profile import load_profile
from groot.storage.request_log import (
    INSTANT_PROVIDER,
    OTHER,
    TIMER_CLIENT,
    RequestLog,
    RequestRecord,
)


@dataclass
class _Trace:
    """What the request log needs to know about one event."""

    client: str
    event_type: str
    now: datetime
    screen: bool = False
    followup: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started: float = field(default_factory=time.monotonic)
    # What the client measured before asking (voice: the pause, transcribing).
    timings: Timings = field(default_factory=Timings)


class EventHandler:
    def __init__(
        self,
        settings: Settings,
        agent: AgentLoop,
        request_log: RequestLog,
        jobs: Mapping[JobName, Job],
    ) -> None:
        self._settings = settings
        self._agent = agent
        self._log = request_log
        self._jobs = jobs
        self._conversations = Conversations(timedelta(minutes=settings.conversation_minutes))
        self._latest_question: str | None = None
        # The last instant command that worked, and when, for "again".
        self._last_instant: instant.Instant | None = None
        self._last_instant_at = 0.0

    async def handle(self, event: Event) -> EventResult:
        match event:
            case UserMessage():
                return await self._on_user_message(event)
            case TimerEvent():
                return await self._on_timer(event)

    def forget_conversation(self) -> None:
        """Make the next question start fresh."""
        self._latest_question = None
        self._conversations.forget()

    async def _on_user_message(self, event: UserMessage) -> EventResult:
        trace = _Trace(
            event.client,
            event.type,
            datetime.now(self._settings.tz),
            screen=event.screen is not None,
        )
        for stage, ms in event.timings.items():
            trace.timings.add(VOICE + stage, ms)
        fresh, question = fresh_start(event.text)
        if fresh or event.new_conversation:
            self.forget_conversation()
        if not question.strip():
            return EventResult(request_id=trace.id, answer="Okay, new question.", outcome="ok")
        if event.can_control and self._settings.instant_commands:
            done = await self._instant(trace, question)
            if done is not None:
                return done
        self._last_instant = None
        self._latest_question = trace.id
        conversation = self._conversations.take(trace.now, in_session=event.in_session)
        trace.followup = conversation is not None
        if conversation is None:
            # Read for every new conversation, so edits to profile.md apply at once.
            conversation = self._agent.start(load_profile(self._settings.profile_path))
        run = AgentRun()
        try:
            run = await self._agent.run(
                question,
                conversation,
                now=trace.now,
                request_id=trace.id,
                screen=event.screen,
                can_fill=event.can_fill,
                can_control=event.can_control,
            )
        except GrootError:
            # The transcript may be half-written: the conversation is dropped.
            self._record(trace, run, "error")
            raise
        timings = self._record(trace, run, run.outcome)
        # A reset or newer question can arrive while the provider is answering.
        # A late reply must never replace the user's current conversation.
        if run.outcome is Outcome.OK and self._latest_question == trace.id:
            self._conversations.keep(
                conversation, datetime.now(self._settings.tz), in_session=event.in_session
            )
        return EventResult(
            request_id=trace.id,
            answer=run.answer,
            outcome=run.outcome,
            proposals=[Proposal.of(a) for a in run.proposals],
            client_actions=[ClientAction(kind="fill", text=text) for text in run.fills],
            speak=run.speak,
            timings=timings,
        )

    async def _instant(self, trace: _Trace, question: str) -> EventResult | None:
        """Scrolling, tabs and the like, done without the model (agent/instant.py).
        None when the question isn't one, or it can't run here."""
        command = instant.match(question) or instant.repeat(
            question, self._last_instant, since=time.monotonic() - self._last_instant_at
        )
        if command is None:
            return None
        run = await self._agent.run_instant(
            command, can_control=True, now=trace.now, request_id=trace.id
        )
        if run is None:
            return None
        worked = not run.must_speak
        self._last_instant = command if worked else None
        self._last_instant_at = time.monotonic()
        timings = self._record(trace, run, "ok" if worked else "error", provider=INSTANT_PROVIDER)
        return EventResult(
            request_id=trace.id,
            answer=run.answer,
            outcome=run.outcome,
            speak=run.speak,
            timings=timings,
        )

    async def _on_timer(self, event: TimerEvent) -> EventResult:
        job = self._jobs.get(event.job)
        if job is None:
            raise ConfigError(f"no job registered for {event.job!r}")
        trace = _Trace(TIMER_CLIENT, f"timer:{event.job}", datetime.now(self._settings.tz))
        result = JobResult(summary="")
        try:
            result = await job.run(trace.now)
        except GrootError:
            self._record(
                trace, AgentRun(usage=result.usage, tools_called=result.tools_called), "error"
            )
            raise
        if not result.quiet:
            self._record(
                trace, AgentRun(usage=result.usage, tools_called=result.tools_called), "ok"
            )
        return EventResult(request_id=trace.id, answer=result.summary, outcome="ok")

    def _record(
        self, trace: _Trace, run: AgentRun, outcome: str, *, provider: str | None = None
    ) -> dict[str, int]:
        """Logs the request; returns where its time went, in milliseconds per stage."""
        latency = (time.monotonic() - trace.started) * 1000
        timings = Timings()
        timings.merge(trace.timings)
        timings.merge(run.timings)
        self._log.add(
            RequestRecord(
                id=trace.id,
                created_at=trace.now,
                client=trace.client,
                event_type=trace.event_type,
                provider=provider or self._agent.provider.name,
                model="" if provider else self._agent.provider.model,
                outcome=outcome,
                tools_called=run.tools_called,
                usage=run.usage,
                latency_ms=round(latency),
                screen=trace.screen,
                followup=trace.followup,
                timings=timings,
            )
        )
        timings.add(OTHER, max(0.0, latency - run.timings.total_ms()))
        return timings.as_ms()
