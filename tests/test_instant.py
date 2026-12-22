"""Instant commands: scrolling, tabs and going back, without the model."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from groot.agent import instant
from groot.agent.loop import AgentLoop
from groot.config import Settings
from groot.core.events import EventResult, UserMessage
from groot.core.handler import EventHandler
from groot.domain.screen import UNCHANGED
from groot.servers.computer.server import build_server as build_computer_server
from groot.storage.actions import ActionStore
from groot.storage.database import connect
from groot.storage.request_log import RequestLog
from groot.storage.writes import WriteLog
from groot.tools.hub import ToolHub
from tests.conftest import FakeHelper, ScriptedProvider, shipped_spec, text_turn


@pytest.mark.parametrize(
    ("said", "tool", "arguments", "done"),
    [
        ("scroll down", "scroll", {"direction": "down", "amount": 8}, "Scrolled down."),
        ("Scroll up a little.", "scroll", {"direction": "up", "amount": 3}, "Scrolled up."),
        ("scroll down a lot", "scroll", {"direction": "down", "amount": 20}, "Scrolled down."),
        ("scroll down 4 times", "scroll", {"direction": "down", "amount": 12}, "Scrolled down."),
        ("Hey Groot, scroll down please", "scroll", {"direction": "down", "amount": 8}, None),
        ("page down", "press_key", {"key": "page_down", "modifiers": []}, "Paged down."),
        ("scroll to the top", "press_key", {"key": "up", "modifiers": ["command"]}, None),
        ("next tab", "press_key", {"key": "tab", "modifiers": ["control"]}, None),
        ("Previous tab.", "press_key", {"key": "tab", "modifiers": ["control", "shift"]}, None),
        ("go back", "press_key", {"key": "[", "modifiers": ["command"]}, "Went back."),
        ("go forward", "press_key", {"key": "]", "modifiers": ["command"]}, None),
        ("reload the page", "press_key", {"key": "r", "modifiers": ["command"]}, None),
        ("tab 3", "press_key", {"key": "3", "modifiers": ["command"]}, None),
        (
            "move this to the other screen",
            "move_window",
            {"display": "next"},
            "Moved it to the other display.",
        ),
        ("Move it to the main monitor.", "move_window", {"display": 1}, "Moved it to display 1."),
        ("move this window to display 2", "move_window", {"display": 2}, None),
        ("send it to the second display", "move_window", {"display": 2}, None),
    ],
)
def test_a_bare_navigation_phrase_is_an_instant_command(
    said: str, tool: str, arguments: dict[str, object], done: str | None
) -> None:
    # Act
    command = instant.match(said)

    # Assert
    assert command is not None
    assert command.steps == (instant.Step(tool, arguments),)
    assert done is None or command.done == done


@pytest.mark.parametrize(
    "said",
    [
        "scroll down to the comments",
        "scroll down and click play",
        "go back to the inbox",
        "don't scroll down",
        "what's in the next tab?",
        "scroll down 0 times",
        "back up my files",
        "again",
        "move this to the other screen and make it bigger",
        "move it to display 0",
    ],
)
def test_anything_more_than_the_phrase_goes_to_the_model(said: str) -> None:
    # Act
    command = instant.match(said)

    # Assert
    assert command is None


def test_keys_that_mean_something_else_outside_a_browser_are_browser_only() -> None:
    # Act
    back, tab = instant.match("go back"), instant.match("next tab")

    # Assert
    assert back is not None and back.browser_only
    assert tab is not None and not tab.browser_only


@pytest.mark.parametrize(
    ("said", "since", "amount"),
    [("again", 3.0, 8), ("keep going", 14.0, 8), ("a little more", 3.0, 4), ("again", 20.0, None)],
)
def test_again_repeats_a_recent_command(said: str, since: float, amount: int | None) -> None:
    # Arrange
    last = instant.match("scroll down")

    # Act
    command = instant.repeat(said, last, since=since)

    # Assert
    if amount is None:
        assert command is None
    else:
        assert command is not None
        assert command.steps[0].arguments["amount"] == amount


@pytest.mark.parametrize(
    ("app", "browser"),
    [("Google Chrome", True), ("Safari Technology Preview", True), ("Arc", True), ("Notes", False)],
)
def test_browsers_are_known_by_name(app: str, browser: bool) -> None:
    # Act
    known = instant.is_browser(app)

    # Assert
    assert known is browser


@dataclass
class Groot:
    handler: EventHandler
    provider: ScriptedProvider
    helper: FakeHelper
    log: RequestLog

    async def ask(self, text: str, *, can_control: bool = True) -> EventResult:
        message = UserMessage(text=text, client="voice", can_control=can_control)
        return await self.handler.handle(message)


@asynccontextmanager
async def groot(settings: Settings, helper: FakeHelper | None = None) -> AsyncIterator[Groot]:
    """Groot with a Mac helper and a model that answers "From the model." once."""
    helper = helper or FakeHelper()
    provider = ScriptedProvider(settings, [text_turn("From the model.")])
    async with ToolHub([(shipped_spec("computer"), build_computer_server(helper))]) as hub:
        conn = connect(None)
        loop = AgentLoop(provider, hub, ActionStore(conn), writes=WriteLog(conn), max_rounds=4)
        log = RequestLog(conn)
        yield Groot(EventHandler(settings, loop, log, {}), provider, helper, log)


@pytest.mark.anyio
async def test_scroll_down_runs_at_once_without_the_model(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        result = await g.ask("Scroll down.")

    # Assert
    assert g.helper.commands == [{"action": "scroll", "direction": "down", "amount": 8}]
    assert result.answer == "Scrolled down."
    assert not result.speak
    assert g.provider.systems == []
    assert "tool:computer__scroll" in result.timings


@pytest.mark.anyio
async def test_again_scrolls_once_more(settings: Settings) -> None:
    async with groot(settings) as g:
        # Arrange
        await g.ask("scroll down")

        # Act
        result = await g.ask("again")

    # Assert
    assert len(g.helper.commands) == 2
    assert g.helper.commands[0] == g.helper.commands[1]
    assert result.answer == "Scrolled down."


@pytest.mark.anyio
async def test_go_back_in_a_browser_presses_command_bracket(settings: Settings) -> None:
    async with groot(settings, FakeHelper(app="Google Chrome")) as g:
        # Act
        await g.ask("go back")

    # Assert
    assert g.helper.commands == [
        {"action": "screenshot"},
        {"action": "key", "key": "[", "modifiers": ["command"]},
    ]


@pytest.mark.anyio
async def test_go_back_outside_a_browser_goes_to_the_model(settings: Settings) -> None:
    async with groot(settings, FakeHelper(app="Notes")) as g:
        # Act
        result = await g.ask("go back")

    # Assert
    assert {c["action"] for c in g.helper.commands} == {"screenshot"}
    assert result.answer == "From the model."


@pytest.mark.anyio
async def test_a_client_that_cannot_act_asks_the_model(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        result = await g.ask("scroll down", can_control=False)

    # Assert
    assert g.helper.commands == []
    assert result.answer == "From the model."


@pytest.mark.anyio
async def test_instant_commands_can_be_turned_off(settings: Settings) -> None:
    # Arrange
    settings = settings.model_copy(update={"instant_commands": False})

    async with groot(settings) as g:
        # Act
        result = await g.ask("scroll down")

    # Assert
    assert {c["action"] for c in g.helper.commands} <= {"screenshot"}
    assert result.answer == "From the model."


@pytest.mark.anyio
async def test_a_refused_step_is_said_aloud(settings: Settings) -> None:
    # Arrange
    refusal = "The user stopped the task with Esc. Stop and say so."

    async with groot(settings, FakeHelper(refusal)) as g:
        # Act
        result = await g.ask("scroll down")

    # Assert
    assert result.speak
    assert result.answer.startswith("Couldn't do that.")
    assert g.provider.systems == []


@pytest.mark.anyio
async def test_a_scroll_that_moved_nothing_is_said_aloud(settings: Settings) -> None:
    # Arrange
    helper = FakeHelper(note=f"Scrolled. {UNCHANGED}")

    async with groot(settings, helper) as g:
        # Act
        result = await g.ask("scroll down")

    # Assert
    assert result.speak
    assert result.answer == "Nothing changed on screen."
    assert g.provider.systems == []


@pytest.mark.anyio
async def test_moving_a_window_needs_no_model(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        result = await g.ask("move this to the other monitor")

    # Assert
    assert g.helper.commands == [{"action": "move_window", "display": "next"}]
    assert result.answer == "Moved it to the other display."
    assert not result.speak


@pytest.mark.parametrize(
    ("said", "tool", "arguments", "done"),
    [
        ("open youtube", "open_url", {"url": "https://www.youtube.com"}, "Opened Youtube."),
        (
            "search youtube for lofi beats",
            "open_url",
            {"url": "https://www.youtube.com/results?search_query=lofi+beats"},
            None,
        ),
        (
            "show me pune railway station on the map",
            "open_url",
            {"url": "https://www.google.com/maps/search/pune+railway+station"},
            "Showing pune railway station on the map.",
        ),
        ("open github.com", "open_url", {"url": "https://github.com"}, "Opened github.com."),
    ],
)
def test_a_conversation_runs_more_commands_without_the_model(
    said: str, tool: str, arguments: dict[str, object], done: str | None
) -> None:
    # Act
    command = instant.match_session(said)

    # Assert
    assert command is not None
    assert command.steps == (instant.Step(tool, arguments),)
    assert done is None or command.done == done


@pytest.mark.parametrize("said", ["open the file I sent yesterday", "open chrome and find my tabs"])
def test_a_conversation_sends_longer_requests_to_the_model(said: str) -> None:
    # Act
    command = instant.match_session(said)

    # Assert
    assert command is None


@pytest.mark.anyio
async def test_an_unknown_app_falls_back_to_the_model(settings: Settings) -> None:
    # Arrange
    helper = FakeHelper("No app named Zorp.")

    async with groot(settings, helper) as g:
        # Act
        result = await g.handler.handle(
            UserMessage(text="open zorp", client="voice", can_control=True, in_session=True)
        )

    # Assert
    assert result.answer == "From the model."


@pytest.mark.anyio
async def test_a_held_question_does_not_open_apps_by_itself(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        result = await g.ask("open chrome")

    # Assert
    assert result.answer == "From the model."


@pytest.mark.anyio
async def test_the_model_is_told_what_an_instant_command_did(settings: Settings) -> None:
    async with groot(settings) as g:
        # Arrange
        await g.ask("scroll down")

        # Act
        await g.ask("click the play button")

    # Assert
    assert "“scroll down”; Groot did it without you" in g.provider.user_texts[0]
    assert "scroll direction=down amount=8" in g.provider.user_texts[0]


@pytest.mark.anyio
async def test_a_task_on_the_screen_starts_with_a_screenshot(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        await g.ask("click the play button")

    # Assert
    assert g.helper.commands[0] == {"action": "screenshot"}
    assert g.provider.user_images[0] is not None
    assert "The screen now" in g.provider.user_texts[0]


@pytest.mark.anyio
async def test_a_request_for_groots_own_records_takes_no_screenshot(settings: Settings) -> None:
    async with groot(settings) as g:
        # Act
        await g.ask("remember that this is my work laptop")

    # Assert
    assert g.helper.commands == []
    assert g.provider.user_images[0] is None


@pytest.fixture
def apps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("Google Chrome", "Grammarly Desktop", "Dropover", "Slack"):
        (tmp_path / f"{name}.app").mkdir()
    monkeypatch.setattr(instant, "APP_FOLDERS", (tmp_path,))


@pytest.mark.usefixtures("apps")
@pytest.mark.parametrize(
    ("said", "app"),
    [
        ("open chrome", "Google Chrome"),
        ("switch to slack", "Slack"),
        ("open Google Chrome", "Google Chrome"),
    ],
)
def test_an_app_is_opened_by_its_name_on_this_mac(said: str, app: str) -> None:
    # Act
    command = instant.match_session(said)

    # Assert
    assert command is not None
    assert command.steps == (instant.Step("open_app", {"name": app}),)
    assert command.done == f"Opened {app}."


@pytest.mark.usefixtures("apps")
@pytest.mark.parametrize("said", ["go to top", "start over", "open zorp"])
def test_a_word_inside_an_app_name_opens_nothing(said: str) -> None:
    # Act
    command = instant.match_session(said)

    # Assert
    assert command is None
