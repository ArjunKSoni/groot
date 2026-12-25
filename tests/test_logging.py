"""What the service writes to its log: ids, names, counts and times, never content."""

import logging
from datetime import datetime

import pytest

from groot.agent.loop import AgentLoop
from groot.cli import LOG_DATE_FORMAT, LOG_FORMAT
from groot.config import Settings
from groot.core.events import UserMessage
from groot.core.handler import EventHandler
from groot.servers.computer.server import build_server as build_computer_server
from groot.storage.actions import ActionStore
from groot.storage.database import connect
from groot.storage.request_log import RequestLog
from groot.storage.writes import WriteLog
from groot.tools.hub import ToolHub
from tests.conftest import FakeHelper, ScriptedProvider, shipped_spec, text_turn, tool_turn

QUESTION = "click the second secret button"
ANSWER = "Clicked the secret button."


async def ask(settings: Settings) -> None:
    provider = ScriptedProvider(
        settings, [tool_turn(("computer__click", {"x": 4321, "y": 8765})), text_turn(ANSWER)]
    )
    async with ToolHub([(shipped_spec("computer"), build_computer_server(FakeHelper()))]) as hub:
        conn = connect(None)
        loop = AgentLoop(provider, hub, ActionStore(conn), writes=WriteLog(conn), max_rounds=4)
        handler = EventHandler(settings, loop, RequestLog(conn), {})
        await handler.handle(UserMessage(text=QUESTION, client="voice", can_control=True))


@pytest.mark.anyio
async def test_a_question_logs_its_tool_and_outcome(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    caplog.set_level(logging.INFO, logger="groot")

    # Act
    await ask(settings)

    # Assert
    messages = [record.getMessage() for record in caplog.records]
    # The screenshot Groot takes first, then the model's click.
    assert any(m.startswith("tool computer__click (local_control) ok in ") for m in messages)
    assert any(" voice user_message ok in " in m and ", 2 tools, " in m for m in messages)


@pytest.mark.anyio
async def test_the_log_never_holds_the_question_answer_or_arguments(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    caplog.set_level(logging.INFO, logger="groot")

    # Act
    await ask(settings)

    # Assert
    logged = caplog.text
    assert "secret" not in logged
    assert "4321" not in logged and "8765" not in logged


def test_log_lines_start_with_a_timestamp_the_logs_window_reads() -> None:
    # Arrange
    record = logging.LogRecord("groot.core.handler", logging.INFO, "", 0, "hello", None, None)
    record.created = datetime(2026, 12, 23, 9, 5, 7, 250000).timestamp()
    record.msecs = 250

    # Act
    line = logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT).format(record)

    # Assert
    assert line == "2026-12-23 09:05:07.250 INFO groot.core.handler: hello"
