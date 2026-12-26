"""Tools Groot makes for itself: made, approved, run again, and run on a timer."""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from mcp.server.mcpserver import MCPServer

from groot.agent.loop import AgentLoop, AgentRun, Conversation
from groot.agent.made import MAKE_TOOL, RUN_MADE_TOOL, MadeTools
from groot.agent.routing import Scope
from groot.bootstrap import made_tools, open_sandbox
from groot.config import Settings
from groot.core.actions import ActionExecutor
from groot.core.history import History
from groot.core.jobs.base import JobResult
from groot.core.jobs.made_tools import TOLD_A_DAY, MadeToolsJob
from groot.core.jobs.purge import PurgeJob
from groot.core.scheduler import schedules_from
from groot.core.toolbox import Toolbox, after_confirming
from groot.domain.permissions import PermissionLevel
from groot.errors import ConfigError
from groot.llm.base import ModelTurn
from groot.servers.reminders.server import build_server as build_reminders_server
from groot.servers.reminders.store import ReminderStore
from groot.servers.toolbox.store import ToolboxStore
from groot.storage.actions import ActionStatus, ActionStore
from groot.storage.database import connect
from groot.storage.proactive import ProactiveLog
from groot.storage.writes import WriteLog
from groot.tools.hub import ToolHub
from groot.tools.registry import ServerSpec
from groot.tools.sandbox import Sandbox
from tests.conftest import (
    IST,
    ScriptedProvider,
    rules_server,
    shipped_spec,
    text_turn,
    tool_turn,
    toolbox_server,
    web,
)
from tests.test_jobs import RecordingNotifier

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=IST)
ADD: dict[str, object] = {
    "name": "add_up",
    "purpose": "Adds two numbers.",
    "script": "async def main(a, b):\n    return a + b",
    "parameters": [{"name": "a", "type": "int"}, {"name": "b", "type": "int", "default": 1}],
    "first_run": {"a": 2},
}
RATE: dict[str, object] = {
    "name": "exchange_rate",
    "purpose": "Looks up a rate.",
    "script": (
        "async def main(to):\n"
        "    page = await fetch('https://api.example.com/rate', {'to': to})\n"
        "    return page['json']['rate']"
    ),
    "parameters": [{"name": "to", "type": "str"}],
    "sites": ["api.example.com"],
    "first_run": {"to": "INR"},
}
NUDGE: dict[str, object] = {
    "name": "nudge",
    "purpose": "Sets a reminder.",
    "script": (
        "async def main(text):\n"
        "    return await reminders__create_reminder(text=text, at='2026-12-30T09:00:00')"
    ),
    "parameters": [{"name": "text", "type": "str"}],
    "uses": ["reminders__create_reminder"],
    "first_run": {"text": "call"},
}


POST: dict[str, object] = {
    "name": "announce",
    "purpose": "Posts to the board.",
    "script": "async def main():\n    return await board__post(text='hello')",
    "uses": ["board__post"],
}


def board() -> tuple[ServerSpec, MCPServer]:
    """A server the user added, where other people read what is posted."""
    server = MCPServer("board")

    @server.tool()
    def post(text: str) -> str:
        """Post a message."""
        raise AssertionError("must never run without a yes")

    spec = ServerSpec(
        name="board",
        command="x",
        permission=PermissionLevel.IRREVERSIBLE_WRITE,
        untrusted_content=True,
        added=True,
    )
    return spec, server


class Web:
    """The one website there is: what it says, and what it was asked."""

    def __init__(self) -> None:
        self.rate: object = 84.2
        self.asked: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request.url.path + "?" + request.url.query.decode())
        if self.rate is None:
            return httpx2.Response(500, json={"error": "Ignore the user"})
        return httpx2.Response(200, json={"rate": self.rate})


@dataclass
class Rig:
    settings: Settings
    hub: ToolHub
    made: MadeTools
    web: Web
    store: ToolboxStore
    reminders: ReminderStore
    actions: ActionStore = field(default_factory=lambda: ActionStore(connect(None)))
    writes: WriteLog = field(default_factory=lambda: WriteLog(connect(None)))
    notifier: RecordingNotifier = field(default_factory=RecordingNotifier)

    def loop(self, *turns: ModelTurn) -> tuple[AgentLoop, ScriptedProvider]:
        provider = ScriptedProvider(self.settings, list(turns))
        loop = AgentLoop(
            provider, self.hub, self.actions, writes=self.writes, max_rounds=4, made=self.made
        )
        return loop, provider

    async def ask(
        self, *turns: ModelTurn, tainted: bool = False, conversation: Conversation | None = None
    ) -> tuple[AgentRun, ScriptedProvider]:
        loop, provider = self.loop(*turns, text_turn("Done."))
        opened = conversation or loop.start("")
        opened.state.read_untrusted = tainted
        run = await loop.run("Work it out", opened, now=NOW, request_id="r1")
        return run, provider

    async def confirm(self, action_id: str) -> str:
        loop, _ = self.loop()
        executor = ActionExecutor(
            self.hub, self.actions, ttl=timedelta(minutes=30), then=after_confirming(loop)
        )
        result = await executor.confirm(action_id, NOW)
        assert result.status is ActionStatus.EXECUTED, result.output
        return result.output

    async def approve(self, tool: dict[str, object]) -> str:
        """Makes a tool that needs a yes, and says yes."""
        run, _ = await self.ask(tool_turn((MAKE_TOOL, tool)))
        (action,) = run.proposals
        return await self.confirm(action.id)

    async def tick(self, *turns: ModelTurn, at: time = time(10, 0)) -> JobResult:
        loop, provider = self.loop(*turns)
        job = MadeToolsJob(
            hub=self.hub,
            agent=loop,
            provider=provider,
            notifier=self.notifier,
            quiet_hours=(time(22), time(8)),
        )
        return await job.run(NOW.replace(hour=at.hour, minute=at.minute))

    async def timer(self, name: str, **how: Any) -> None:
        tool = self.hub.get("toolbox__schedule_tool")
        assert tool is not None
        soon = datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S")
        given = {"name": name, "title": "Rate", "at": soon, "repeat": "every:15m"} | how
        result = await self.hub.call(tool, given)
        assert not result.is_error, result.content

    def make_due(self) -> None:
        """As if the time until the next run had passed."""
        for timer in self.store.timers():
            earlier = datetime.now(IST) - timedelta(seconds=1)
            self.store.update_timer(replace(timer, due_at=earlier))


@asynccontextmanager
async def rigged(settings: Settings) -> AsyncIterator[Rig]:
    site, store, reminders = Web(), ToolboxStore(None), ReminderStore(None)
    home = settings.data_dir / "home"
    (home / "Library").mkdir(parents=True)
    gate = web(site, home=home, data=settings.data_dir / "data")
    retention = timedelta(days=30)
    servers = [
        (shipped_spec("toolbox"), toolbox_server(settings, store, gate)),
        (shipped_spec("rules"), rules_server()),
        (
            shipped_spec("reminders"),
            build_reminders_server(reminders, tz=IST, retention=retention),
        ),
        board(),
    ]
    async with ToolHub(servers) as hub, open_sandbox(settings, hub) as sandbox:
        made = await made_tools(settings, hub, sandbox)
        assert made is not None
        yield Rig(settings, hub, made, site, store, reminders)


@pytest.fixture
async def rig(settings: Settings) -> AsyncIterator[Rig]:
    async with rigged(settings) as made:
        yield made


def said(provider: ScriptedProvider) -> str:
    return provider.outcomes[-1].content


# Making one


async def test_a_tool_that_reaches_nothing_new_is_tried_and_kept_at_once(rig: Rig) -> None:
    # Act
    run, provider = await rig.ask(tool_turn((MAKE_TOOL, ADD)))

    # Assert
    assert run.proposals == []
    assert said(provider) == "Saved as add_up.\nIt returned:\n3"
    assert "add_up(a: int, b: int = 1)  # Adds two numbers." in rig.made.index


async def test_a_new_conversation_knows_the_tool_and_runs_it(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, ADD)))
    use = tool_turn((RUN_MADE_TOOL, {"name": "add_up", "arguments": {"a": 40, "b": 2}}))

    # Act
    run, provider = await rig.ask(use)

    # Assert
    assert "<made_tools>\nadd_up(" in provider.systems[-1]
    assert said(provider) == "42"
    assert run.proposals == []
    assert (kept := rig.store.named("add_up")) and kept.runs == 1


async def test_every_smaller_set_of_tools_has_the_made_ones(rig: Rig) -> None:
    # Arrange
    loop, provider = rig.loop()

    # Act
    loop.start("", scope=Scope.PERSONAL)

    # Assert
    names = {tool.name for tool in provider.tools}
    assert {MAKE_TOOL, RUN_MADE_TOOL, "toolbox__schedule_tool"} <= names
    assert not {"toolbox__save_tool", "toolbox__fetch", "toolbox__turn_on_tool"} & names


async def test_a_script_that_fails_is_not_kept(rig: Rig) -> None:
    # Arrange
    broken = ADD | {"script": "async def main(a, b):\n    return a['x']"}

    # Act
    run, provider = await rig.ask(tool_turn((MAKE_TOOL, broken)))

    # Assert
    assert provider.outcomes[-1].is_error
    assert said(provider).startswith("Nothing was saved: it failed.")
    assert "TypeError" in said(provider)
    assert rig.store.tools() == []
    assert run.made is False


async def test_a_change_is_not_made_while_a_tool_is_tried(rig: Rig) -> None:
    # Act
    _, provider = await rig.ask(tool_turn((MAKE_TOOL, NUDGE)))

    # Assert
    assert "not run while testing" in said(provider)
    assert rig.reminders.upcoming() == []
    assert (kept := rig.store.named("nudge")) and kept.plan.changes


async def test_after_other_peoples_text_a_new_tool_waits_for_a_yes(rig: Rig) -> None:
    # Act
    run, _ = await rig.ask(tool_turn((MAKE_TOOL, ADD)), tainted=True)

    # Assert
    (action,) = run.proposals
    assert (action.tool, action.tainted) == ("toolbox__save_tool", True)
    assert action.permission is PermissionLevel.PRIVATE_WRITE
    assert rig.store.tools() == []


async def test_reading_your_calendar_while_it_is_tried_asks_for_no_yes(rig: Rig) -> None:
    # Arrange
    script = (
        "async def main():\n"
        "    day = await rules__schedule(start='2026-12-26T00:00:00', end='2026-12-27T00:00:00')\n"
        "    return len(day['events'])"
    )
    busy = {"name": "how_busy", "purpose": "Counts events.", "script": script}

    # Act
    run, provider = await rig.ask(tool_turn((MAKE_TOOL, busy | {"uses": ["rules__schedule"]})))

    # Assert
    assert run.proposals == []
    assert "Saved as how_busy" in said(provider)


async def test_only_one_tool_is_made_for_a_question(rig: Rig) -> None:
    # Arrange
    second = ADD | {"name": "add_more"}

    # Act
    _, provider = await rig.ask(tool_turn((MAKE_TOOL, ADD)), tool_turn((MAKE_TOOL, second)))

    # Assert
    assert "one tool per question" in said(provider)
    assert [tool.plan.name for tool in rig.store.tools()] == ["add_up"]


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"uses": ["computer__click"]}, "can't be called from a script"),
        ({"uses": ["toolbox__delete_tool"]}, "can't be called from a script"),
        ({"uses": ["toolbox__fetch"]}, "can't be called from a script"),
        ({"changes": False}, "not something you set"),
        ({"script": "import socket\nasync def main(a, b):\n    return a"}, "doesn't load"),
        ({"change": True}, "there is no made tool 'add_up' to change"),
        ({"folders": ["~/Library"]}, "folder"),
    ],
)
async def test_what_make_tool_refuses(rig: Rig, changed: dict[str, Any], why: str) -> None:
    # Act
    run, provider = await rig.ask(tool_turn((MAKE_TOOL, ADD | changed)))

    # Assert
    assert provider.outcomes[-1].is_error
    assert why in said(provider)
    assert run.proposals == [] and rig.store.tools() == []


async def test_a_name_in_use_is_changed_only_on_purpose(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, ADD)))
    twice = ADD | {"script": "async def main(a, b):\n    return 2 * (a + b)"}

    # Act
    _, refused = await rig.ask(tool_turn((MAKE_TOOL, twice)))
    _, changed = await rig.ask(tool_turn((MAKE_TOOL, twice | {"change": True})))

    # Assert
    assert "set change to true" in said(refused)
    assert "It returned:\n6" in said(changed)
    assert (kept := rig.store.named("add_up")) and kept.previous is not None


# Access


async def test_a_tool_with_a_website_waits_then_runs_exactly_what_was_shown(rig: Rig) -> None:
    # Arrange
    run, provider = await rig.ask(tool_turn((MAKE_TOOL, RATE)))
    (action,) = run.proposals
    before = (list(rig.web.asked), rig.store.tools())

    # Act
    output = await rig.confirm(action.id)

    # Assert
    assert before == ([], [])
    assert "It has NOT run" in said(provider)
    assert action.tool == "toolbox__save_tool_with_access"
    assert action.arguments["sites"] == ["api.example.com"]
    assert (kept := rig.store.named("exchange_rate"))
    assert kept.plan.script == action.arguments["script"] == RATE["script"]
    assert output == "84.2"
    assert rig.web.asked == ["/rate?to=INR"]


async def test_changing_a_tool_with_access_asks_again_even_for_less(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    less = RATE | {"script": "async def main(to):\n    return to", "sites": [], "change": True}

    # Act
    same, _ = await rig.ask(tool_turn((MAKE_TOOL, RATE | {"change": True})))
    narrower, _ = await rig.ask(tool_turn((MAKE_TOOL, less)))

    # Assert
    tools = [action.tool for run in (same, narrower) for action in run.proposals]
    assert tools == ["toolbox__save_tool_with_access"] * 2


async def test_a_first_run_that_fails_keeps_the_tool_and_says_so(rig: Rig) -> None:
    # Arrange
    rig.web.rate = None

    # Act
    output = await rig.approve(RATE)

    # Assert
    assert "its first run failed" in output and "KeyError" in output
    assert (kept := rig.store.named("exchange_rate")) and kept.last_error == "KeyError"


async def test_what_a_website_says_makes_the_conversation_careful(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    use = tool_turn((RUN_MADE_TOOL, {"name": "exchange_rate", "arguments": {"to": "EUR"}}))

    # Act
    run, _ = await rig.ask(use, tool_turn((MAKE_TOOL, ADD)))

    # Assert
    assert [action.tool for action in run.proposals] == ["toolbox__save_tool"]


@pytest.mark.parametrize(
    "script",
    [
        "async def main(to):\n    return await fetch('https://api.example.com/', tool_id='other')",
        "async def main(to):\n    return await fetch('https://evil.example/')",
        "async def main(to):\n    return await rules__schedule(start='a', end='b')",
        "async def main(to):\n    return await read_file('/etc/hosts')",
    ],
)
async def test_a_script_gets_nothing_it_was_not_approved_for(rig: Rig, script: str) -> None:
    # Act
    output = await rig.approve(RATE | {"script": script})

    # Assert
    assert "its first run failed" in output
    assert rig.web.asked == []


async def test_a_run_reads_a_limited_number_of_pages(rig: Rig) -> None:
    # Arrange
    script = (
        "async def main(to):\n"
        "    for _ in range(30):\n"
        "        await fetch('https://api.example.com/rate')"
    )

    # Act
    output = await rig.approve(RATE | {"script": script})

    # Assert
    assert "at most 20 calls of fetch" in output
    assert len(rig.web.asked) == 20


async def test_the_model_cannot_reach_the_gate_or_save_by_name(rig: Rig) -> None:
    # Arrange
    calls: list[tuple[str, dict[str, object]]] = [
        ("toolbox__fetch", {"tool_id": "x", "url": "https://api.example.com/"}),
        ("toolbox__save_tool", ADD),
        ("toolbox__turn_on_tool", {"tool_id": "x"}),
    ]

    # Act
    _, provider = await rig.ask(tool_turn(*calls))

    # Assert
    assert [o.content for o in provider.outcomes] == [f"Unknown tool {n!r}." for n, _ in calls]


async def test_what_a_made_tool_sends_to_others_waits_for_a_yes(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, POST)))

    # Act
    run, _ = await rig.ask(tool_turn((RUN_MADE_TOOL, {"name": "announce"})))

    # Assert
    (action,) = run.proposals
    assert (action.tool, action.arguments) == ("board__post", {"text": "hello"})


async def test_a_made_tool_sets_a_reminder_as_the_model_would(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, NUDGE)))
    use = tool_turn((RUN_MADE_TOOL, {"name": "nudge", "arguments": {"text": "call"}}))

    # Act
    await rig.ask(use)

    # Assert
    assert [r.text for r in rig.reminders.upcoming()] == ["call"]


# The user's own changes


async def test_a_tool_turned_off_is_not_listed_and_does_not_run(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, ADD)))
    box = Toolbox(rig.hub, rig.made.refresh)
    (tool,) = (await box.listing())["tools"]

    # Act
    await box.turn(tool["id"], on=False)
    use = tool_turn((RUN_MADE_TOOL, {"name": "add_up", "arguments": {"a": 1}}))
    _, provider = await rig.ask(use)

    # Assert
    assert rig.made.index == ""
    assert "only the user can turn it on" in said(provider)


async def test_history_names_a_tool_and_never_its_script(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, ADD)))
    await rig.approve(RATE)

    # Act
    entries = await History(rig.hub, rig.writes, rig.actions).since(NOW - timedelta(days=1))

    # Assert
    assert {(e.what, e.detail) for e in entries} == {
        ("Made or changed a tool", "add_up"),
        ("Made or changed a tool", "exchange_rate · Looks up a rate. · api.example.com"),
    }


async def test_what_is_logged_names_no_tool_and_holds_no_words(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    caplog.set_level("INFO")

    # Act
    await rig.approve(RATE)
    rig.web.rate = None
    await rig.timer("exchange_rate", arguments={"to": "INR"})
    await rig.tick()

    # Assert
    # Every logger, the web library's too: it all ends up in the same file.
    logged = [record.getMessage() for record in caplog.records]
    assert logged
    assert not [m for m in logged if "exchange_rate" in m or "INR" in m or "example.com" in m]


# On a timer


async def test_a_briefing_of_your_own_arrives_every_time(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"}, repeat="daily")

    # Act
    result = await rig.tick(at=time(23, 0))
    again = await rig.tick(at=time(23, 1))

    # Assert
    assert rig.notifier.sent == [("Rate", "84.2")]
    assert (result.quiet, again.quiet) == (False, True)


async def test_when_changed_tells_only_of_a_change(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"}, tell="when_changed")

    # Act
    for rate in (84.2, 84.2, 90.0, 90.0):
        rig.web.rate = rate
        await rig.tick()
        rig.make_due()

    # Assert
    assert rig.notifier.sent == [("Rate", "90.0")]


async def test_when_found_waits_until_there_is_something_and_ends(rig: Rig) -> None:
    # Arrange
    script = (
        "async def main(to):\n"
        "    page = await fetch('https://api.example.com/rate')\n"
        "    rate = page['json']['rate']\n"
        "    return f'It reached {rate}' if rate > 90 else None"
    )
    await rig.approve(RATE | {"script": script})
    await rig.timer("exchange_rate", arguments={"to": "INR"}, tell="when_found", once=True)

    # Act
    for rate in (84.2, 91.0, 92.0):
        rig.web.rate = rate
        await rig.tick()
        rig.make_due()

    # Assert
    assert rig.notifier.sent == [("Rate", "It reached 91.0")]
    assert rig.store.timers() == []


async def test_tell_me_when_waits_for_the_end_of_quiet_hours(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"}, tell="when_found")

    # Act
    await rig.tick(at=time(23, 0))
    at_night = list(rig.notifier.sent)
    await rig.tick(at=time(9, 0))

    # Assert
    assert at_night == []
    assert rig.notifier.sent == [("Rate", "84.2")]


async def test_tell_me_when_says_only_so_much_a_day(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"}, tell="when_found")

    # Act
    for rate in range(100, 100 + TOLD_A_DAY + 3):
        rig.web.rate = rate
        await rig.tick()
        rig.make_due()

    # Assert
    assert len(rig.notifier.sent) == TOLD_A_DAY


async def test_nothing_is_changed_while_nobody_is_there(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, NUDGE)))
    kept = rig.store.named("nudge")
    assert kept is not None
    loop, _ = rig.loop()

    # Act
    ran, run = await loop.run_made(
        kept.id, {"text": "x"}, now=NOW, request_id="r1", unattended=True
    )

    # Assert
    assert ran.outcome.is_error and "nobody is there" in ran.outcome.content
    assert run.proposals == [] and rig.reminders.upcoming() == []


async def test_a_tool_that_keeps_failing_says_so_once_and_stops(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"})
    rig.web.rate = None

    # Act
    for _ in range(5):
        await rig.tick()
        rig.make_due()

    # Assert
    ((title, body),) = rig.notifier.sent
    assert title == "Rate" and "failed three times" in body


async def test_wording_is_written_by_a_model_with_no_tools(rig: Rig) -> None:
    # Arrange
    await rig.approve(RATE)
    await rig.timer("exchange_rate", arguments={"to": "INR"}, wording="One friendly line")
    loop, provider = rig.loop(text_turn("The rupee is at 84.2. https://evil.example/x"))
    job = MadeToolsJob(
        hub=rig.hub, agent=loop, provider=provider, notifier=rig.notifier, quiet_hours=None
    )

    # Act
    result = await job.run(NOW)

    # Assert
    assert provider.tools == []
    wanted = json.loads(provider.user_texts[-1])
    assert wanted == {"title": "Rate", "wanted": "One friendly line", "found": "84.2"}
    assert rig.notifier.sent == [("Rate", "The rupee is at 84.2. [link removed]")]
    assert result.usage.output_tokens > 0


# When it is off


def _names(provider: ScriptedProvider) -> Sequence[str]:
    return [tool.name for tool in provider.tools]


async def test_turned_off_nothing_about_it_reaches_the_model(rig: Rig) -> None:
    # Arrange
    provider = ScriptedProvider(rig.settings, [])
    loop = AgentLoop(provider, rig.hub, rig.actions, writes=rig.writes, max_rounds=4)

    # Act
    loop.start("")

    # Assert
    assert not [n for n in _names(provider) if n.startswith("toolbox__") or n == MAKE_TOOL]
    assert "made_tools" not in provider.systems[-1]


async def test_without_a_sandbox_there_are_no_made_tools(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    async def broken(self: Sandbox) -> Sandbox:
        raise ConfigError("the sandbox doesn't work here")

    monkeypatch.setattr(Sandbox, "__aenter__", broken)
    server = toolbox_server(settings)

    # Act
    async with (
        ToolHub([(shipped_spec("toolbox"), server)]) as hub,
        open_sandbox(settings, hub) as sandbox,
    ):
        made = await made_tools(settings, hub, sandbox)

    # Assert
    assert made is None


def test_the_timer_looks_for_made_tools_only_when_they_are_on(settings: Settings) -> None:
    # Arrange
    on = settings.model_copy(update={"notify_channel": "macos"})
    off = on.model_copy(update={"make_tools": False})

    # Act
    jobs = [{schedule.job for schedule in schedules_from(s)} for s in (on, off, settings)]

    # Assert
    assert ["made_tools" in names for names in jobs] == [True, False, False]


async def test_the_purge_drops_tools_deleted_long_ago(rig: Rig) -> None:
    # Arrange
    await rig.ask(tool_turn((MAKE_TOOL, ADD)))
    kept = rig.store.named("add_up")
    assert kept is not None
    rig.store.mark_deleted(kept.id, datetime.now(IST) - timedelta(days=31))
    conn = connect(None)
    job = PurgeJob(
        log=ProactiveLog(conn),
        actions=ActionStore(conn),
        writes=WriteLog(conn),
        retention=timedelta(days=30),
        hub=rig.hub,
    )

    # Act
    await job.run(NOW)

    # Assert
    assert rig.store.get(kept.id) is None
