"""Performance tracking: where each question's time went, and `groot perf`."""

from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from groot.agent.loop import AgentLoop
from groot.config import Settings
from groot.core.events import UserMessage
from groot.core.handler import EventHandler
from groot.core.performance import hints, one_line, report
from groot.domain.timing import Timings
from groot.llm.base import Usage
from groot.servers.computer.server import build_server as build_computer_server
from groot.storage.actions import ActionStore
from groot.storage.database import connect
from groot.storage.request_log import (
    INSTANT_PROVIDER,
    OTHER,
    TIMER_CLIENT,
    RequestLog,
    RequestRecord,
)
from groot.storage.writes import WriteLog
from groot.tools.hub import ToolHub
from tests.conftest import IST, FakeHelper, ScriptedProvider, shipped_spec, text_turn, tool_turn

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=IST)


def record(
    log: RequestLog,
    request_id: str,
    latency_ms: int,
    stages: dict[str, tuple[int, int]],
    *,
    client: str = "voice",
    provider: str = "scripted",
) -> None:
    timings = Timings()
    for name, (ms, count) in stages.items():
        timings.add(name, ms, count)
    log.add(
        RequestRecord(
            id=request_id,
            created_at=NOW,
            client=client,
            event_type="user_message",
            provider=provider,
            model="m",
            outcome="ok",
            tools_called=[],
            usage=Usage(),
            latency_ms=latency_ms,
            timings=timings,
        )
    )


@pytest.mark.anyio
async def test_a_question_reports_model_rounds_tools_and_the_voice_stages(
    settings: Settings,
) -> None:
    # Arrange
    provider = ScriptedProvider(
        settings, [tool_turn(("computer__click", {"x": 1, "y": 2})), text_turn("Clicked.")]
    )
    async with ToolHub([(shipped_spec("computer"), build_computer_server(FakeHelper()))]) as hub:
        conn = connect(None)
        loop = AgentLoop(provider, hub, ActionStore(conn), writes=WriteLog(conn), max_rounds=4)
        handler = EventHandler(settings, loop, RequestLog(conn), {})
        message = UserMessage(
            text="click it",
            client="voice",
            can_control=True,
            timings={"pause": 1200, "transcribe": 300},
        )

        # Act
        result = await handler.handle(message)

    # Assert
    stages = {
        row["stage"]: row["count"]
        for row in conn.execute("SELECT stage, count FROM request_timing").fetchall()
    }
    assert stages == {
        "model": 2,
        "tool:computer__click": 1,
        "tool:computer__screenshot": 1,
        "voice:pause": 1,
        "voice:transcribe": 1,
    }
    assert set(result.timings) == {*stages, OTHER}
    assert result.timings["voice:pause"] == 1200


def test_only_known_voice_stages_are_accepted() -> None:
    # Act & Assert
    with pytest.raises(ValidationError):
        UserMessage.model_validate({"text": "hi", "timings": {"question": 5}})


def test_perf_adds_the_voice_stages_and_finds_groots_own_time() -> None:
    # Arrange
    log = RequestLog(connect(None))
    record(log, "a", 5000, {"model": (4000, 2), "voice:pause": (1200, 1)})
    record(log, "b", 900, {"tool:computer__scroll": (800, 1)}, provider=INSTANT_PROVIDER)
    record(log, "t", 9000, {"model": (9000, 1)}, client=TIMER_CLIENT)

    # Act
    perf = log.performance(since=NOW - timedelta(days=1))

    # Assert
    assert (perf.requests, perf.instant) == (2, 1)
    assert perf.total_ms == 6200 + 900
    assert [s.stage for s in perf.stages] == [
        "model",
        "voice:pause",
        OTHER,
        "tool:computer__scroll",
    ]
    model = perf.stages[0]
    assert (model.requests, model.passes, model.median_ms) == (1, 2, 4000)
    assert perf.slowest[0].total_ms == 6200
    assert perf.slowest[0].stages == {"model": 4000, "voice:pause": 1200, OTHER: 1000}


def test_perf_names_the_slow_stages_and_what_would_help(settings: Settings) -> None:
    # Arrange
    log = RequestLog(connect(None))
    record(
        log,
        "a",
        9000,
        {"model": (6000, 3), "tool:computer__click": (3000, 2), "voice:pause": (1500, 1)},
    )
    perf = log.performance(since=NOW - timedelta(days=1))
    settings = settings.model_copy(update={"effort": "medium", "voice_pause_seconds": 1.5})

    # Act
    tips = hints(perf, settings)

    # Assert
    assert len(tips) == 3
    assert "GROOT_EFFORT=low" in tips[0]
    assert "Mac steps take 29% of the time, 1.5 s each" in tips[1]
    assert "voice_pause_seconds" in tips[2]


def test_perf_without_timed_questions_says_so(settings: Settings) -> None:
    # Arrange
    perf = RequestLog(connect(None)).performance(since=NOW - timedelta(days=7))

    # Act
    lines = report(perf, settings, days=7)

    # Assert
    assert lines == ["No timed questions in the last 7 day(s). Ask Groot something first."]


def test_one_answer_timing_reads_as_a_line() -> None:
    # Act
    line = one_line({"model": 4100, "tool:computer__click": 1300, OTHER: 90})

    # Assert
    assert (
        line
        == "Took 5.5 s: waiting for the model 4.1 s, computer: click 1.3 s, Groot itself 90 ms."
    )
