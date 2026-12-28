"""Agent runs that another of the user's devices does, or that wait for one (core/work.py)."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from groot.core.actions import ActionExecutor, ActionResult
from groot.core.work import Work
from groot.errors import DeviceError, ToolError
from groot.llm.agent_cli import Agent
from groot.servers.workspace import agents
from groot.servers.workspace.server import build_server
from groot.storage.actions import ActionStatus, ActionStore, PendingAction
from groot.storage.database import connect
from groot.tools.hub import ToolHub
from groot.tools.known import KnownTools
from tests.conftest import IST, shipped_spec
from tests.fake_network import until
from tests.homes import Home, homes

pytestmark = pytest.mark.anyio

ECHO = "import sys,json; print('Report on ' + json.load(sys.stdin)['brief'])"
SLOW = "import time; time.sleep(60)"
START = "workspace__start_run"


def now() -> datetime:
    return datetime.now(IST)


class Desk:
    """A device with a notebook and, if it has any, agents."""

    def __init__(self, home: Home, hub: ToolHub, installed: set[Agent]) -> None:
        self.home = home
        self.hub = hub
        self.installed = installed
        self.store = ActionStore(connect(home.settings.db_path), device=home.devices.here)
        self.work = Work(
            home.devices,
            hub,
            self.store,
            KnownTools(home.settings.known_tools_path),
            fetch=home.sync.fetch,
            restart=lambda: None,
            has=lambda agent: agent in installed,
        )
        home.sync.changed = self._changed
        self.actions = ActionExecutor(
            hub,
            self.store,
            ttl=timedelta(minutes=30),
            then=self.work.after_confirming(),
            devices=home.devices,
        )

    def _changed(self, kind: str) -> None:
        if kind == "notebook":
            self.work.notebook_changed()

    async def start(self, space: str, **arguments: Any) -> ActionResult:
        """Proposes a run and says yes to it."""
        action = self.propose(space, **arguments)
        return await self.actions.confirm(action.id, now())

    def propose(self, space: str, **arguments: Any) -> PendingAction:
        given = {"agent": "claude", "title": "Prices", "space": space, "brief": "prices"}
        return self.store.propose(
            request_id="r1",
            tool=START,
            arguments=given | arguments,
            permission=shipped_spec("workspace").permission_for("start_run"),
            tainted=False,
            now=now(),
        )

    def runs(self) -> list[dict[str, Any]]:
        rows = self.home.notebook.db.execute("SELECT * FROM runs ORDER BY started")
        return [dict(row) for row in rows]

    def state(self) -> str:
        found = self.runs()
        return found[0]["state"] if found else ""

    async def is_(self, state: str) -> None:
        await until(lambda: self.state() == state)


@asynccontextmanager
async def desks(
    folder: Path, *with_claude: str, program: str = ECHO
) -> AsyncIterator[tuple[dict[str, Desk], str]]:
    """Three devices of which those named have Claude Code, and a space in the notebook."""
    names = ("pi", "mac", "office")

    def how(installed: set[Agent]) -> Callable[[Agent, bool], list[str]]:
        def command(agent: Agent, web: bool) -> list[str]:
            if agent not in installed:
                raise ToolError(f"Install {agent} first")
            return [sys.executable, "-c", program]

        return command

    async with homes(folder, *names) as found:
        installed: dict[str, set[Agent]] = {
            name: {"claude"} if name in with_claude else set() for name in names
        }
        hubs = {
            home.name: ToolHub(
                [
                    (
                        shipped_spec("workspace"),
                        build_server(
                            home.notebook,
                            home.settings.data_dir,
                            home.devices.here,
                            waits=lambda: True,
                            how=how(installed[home.name]),
                        ),
                    )
                ]
            )
            for home in found
        }
        async with hubs["pi"], hubs["mac"], hubs["office"]:
            at = {home.name: Desk(home, hubs[home.name], installed[home.name]) for home in found}
            space = str(found[0].notebook.edit({"kind": "space", "title": "Lab"})["id"])
            for _ in range(2):
                for home in found:
                    await home.meet()
            await until(lambda: all(home.notebook.find("space")["entries"] for home in found))
            try:
                yield at, space
            finally:
                for desk in at.values():
                    await desk.work.close()


async def test_a_run_goes_to_the_device_that_has_the_agent(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac") as (at, space):
        # Act
        result = await at["pi"].start(space)
        await at["pi"].is_("completed")

        # Assert
        (run,) = at["pi"].runs()
        report = at["pi"].home.notebook.read(run["report"], 0, 1000)
    assert result.status is ActionStatus.EXECUTED
    assert "“mac”" in result.output
    assert run["device"] == "mac-data"
    assert report["body"].strip() == "Report on prices"


async def test_the_device_in_use_does_it_when_it_can(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "pi", "mac") as (at, space):
        # Act
        await at["pi"].start(space)
        await at["pi"].is_("completed")

        # Assert
        (run,) = at["pi"].runs()
    assert run["device"] == "pi-data"


async def test_files_are_read_where_the_run_was_proposed(tmp_path: Path) -> None:
    # Arrange
    program = "import sys,json; print(json.load(sys.stdin)['untrusted_files']['a.md'])"
    async with desks(tmp_path, "mac", program=program) as (at, space):
        (at["pi"].home.settings.data_dir / "a.md").write_text("on the pi")

        # Act
        await at["pi"].start(space, files=["a.md"])
        await at["pi"].is_("completed")

        # Assert
        (run,) = at["pi"].runs()
        report = at["pi"].home.notebook.read(run["report"], 0, 1000)
    assert report["body"].strip() == "on the pi"


async def test_a_run_waits_for_its_device_and_is_done_once(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac") as (at, space):
        await at["mac"].home.go_away()
        at["pi"].home.network.later(seconds=60)

        # Act
        result = await at["pi"].start(space)
        waited = at["pi"].state()
        at["pi"].home.network.away.clear()
        for _ in range(3):
            await at["mac"].home.meet()
            await at["pi"].home.meet()
        await at["pi"].is_("completed")
        await at["pi"].home.meet()

        # Assert
        reports = at["pi"].home.notebook.find("document")["entries"]
    assert waited == "waiting"
    assert "“mac”" in result.output
    assert len(reports) == 1


async def test_a_run_nobody_can_do_yet_says_so(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, space):
        # Act
        result = await at["pi"].start(space)

    # Assert
    assert result.status is ActionStatus.EXECUTED
    assert "none of your devices has Claude Code" in result.output
    assert at["pi"].state() == "waiting"


async def test_a_run_starts_here_once_the_agent_is_installed(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, space):
        await at["pi"].start(space)
        at["pi"].installed.add("claude")

        # Act
        await at["mac"].home.meet()
        await at["pi"].is_("completed")

        # Assert
        (run,) = at["pi"].runs()
    assert run["device"] == "pi-data"


async def test_with_no_answer_no_other_device_is_asked(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac", "office") as (at, space):
        pi = at["pi"]
        pi.home.devices.set_order(["mac-data", "office-data", "pi-data"])
        await at["mac"].home.go_away()

        # Act
        await pi.start(space)
        pi.home.network.later(seconds=60)
        for _ in range(2):
            await at["office"].home.meet()
        waited = pi.state()
        pi.home.network.away.clear()
        await at["mac"].home.meet()
        await pi.is_("completed")

        # Assert
        (run,) = pi.runs()
    assert waited == "waiting"
    assert run["device"] == "mac-data"


async def test_a_run_asked_for_twice_is_begun_once(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac", program=SLOW) as (at, space):
        await at["pi"].start(space)
        await at["pi"].is_("running")
        (run,) = at["pi"].runs()
        asked = {"ask": "run", "id": run["id"], "prompt": json.dumps({"brief": "prices"})}

        # Act
        reply = await at["pi"].home.devices.ask(await at["mac"].home.sync.id(), asked, wait=1)
        active = await at["mac"].hub.call_internal_json("workspace__heed_cancelled", {})

    # Assert
    assert reply == {"taken": True}
    assert active == {"active": 1}


@pytest.mark.parametrize(
    ("given_by", "brief"), [("office-data", "prices"), ("mac-data", "something else")]
)
async def test_only_the_run_that_waits_is_done(tmp_path: Path, given_by: str, brief: str) -> None:
    # Arrange
    async with homes(tmp_path, "mac") as (home,):
        space = str(home.notebook.edit({"kind": "space", "title": "Lab"})["id"])

        asking = agents.Runs(home.notebook, None, "mac-data", waits=lambda: True, how=_missing)
        run = await asking.start("claude", "Prices", space, "prices", False, ".", [])
        doing = agents.Runs(home.notebook, None, "pi-data", how=lambda *_: ["never"])

        # Act & Assert
        with pytest.raises(ToolError, match="isn't the run that waits"):
            doing.take(run["id"], given_by, json.dumps({"brief": brief}))


async def test_a_run_nobody_confirmed_is_refused(tmp_path: Path) -> None:
    # Arrange: it waits in the notebook, but the user said yes to something else.
    async with desks(tmp_path) as (at, space):
        pi, mac = at["pi"], at["mac"]
        await pi.start(space, brief="something else")
        run = await agents.Runs(
            pi.home.notebook, None, "pi-data", waits=lambda: True, how=_missing
        ).start("claude", "Prices", space, "prices", False, ".", [])
        mac.installed.add("claude")
        asked = {"ask": "run", "id": run["id"], "prompt": json.dumps({"brief": "prices"})}

        # Act
        reply = await pi.home.devices.ask(await mac.home.sync.id(), asked, wait=5)

    # Assert
    assert reply == {"refused": "doesn't see that you said yes to that"}


def _missing(agent: Agent, web: bool) -> list[str]:
    raise ToolError("Install it first")


async def test_a_run_that_is_not_in_the_notebook_is_refused(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac") as (at, _):
        asked = {"ask": "run", "id": "0" * 12, "prompt": "{}"}

        # Act
        reply = await at["pi"].home.devices.ask(await at["mac"].home.sync.id(), asked, wait=1)

    # Assert
    assert reply == {"refused": "that run isn't in the notebook"}


async def test_a_device_with_two_runs_leaves_it_to_the_next(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac", "office", program=SLOW) as (at, space):
        at["pi"].home.devices.set_order(["mac-data", "office-data", "pi-data"])
        for title in ("One", "Two"):
            await at["mac"].start(space, title=title)

        # Act
        result = await at["pi"].start(space)

    # Assert
    assert "“office”" in result.output


async def test_a_run_that_waits_is_cancelled_on_any_device(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, space):
        await at["pi"].start(space)
        await at["mac"].is_("waiting")
        (run,) = at["mac"].runs()

        # Act
        await at["mac"].work.drop(run["id"])
        await at["pi"].is_("cancelled")
        at["office"].installed.add("claude")
        await at["office"].home.meet()

    # Assert
    assert at["pi"].state() == "cancelled"
    assert nothing_left(at["pi"])


def nothing_left(desk: Desk) -> bool:
    waiting = agents.Runs(desk.home.notebook, None, desk.home.devices.here).waiting()
    kept = desk.home.notebook.db.execute("SELECT COUNT(*) FROM waiting").fetchone()[0]
    return waiting == [] and kept == 0


async def test_a_run_at_work_is_stopped_from_another_device(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac", program=SLOW) as (at, space):
        await at["pi"].start(space)
        await at["pi"].is_("running")
        (run,) = at["pi"].runs()

        # Act
        await at["pi"].work.drop(run["id"])

        # Assert
        async with asyncio.timeout(5):
            while await at["mac"].work.at_work():
                await until(lambda: True)
        await at["pi"].is_("cancelled")


async def test_a_run_that_waited_a_week_is_dropped_with_a_word(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, space):
        await at["pi"].start(space)
        long_ago = (now() - timedelta(days=8)).isoformat()
        with at["pi"].home.notebook.db as db:
            db.execute("UPDATE runs SET started=?", (long_ago,))

        # Act
        told = await at["pi"].hub.call_internal_json("workspace__untold_runs", {})

    # Assert
    (word,) = told["runs"]
    assert "never started" in word["text"]
    assert "Claude Code" in word["text"]
    assert at["pi"].state() == "dropped"


async def test_a_run_given_to_a_device_that_was_removed_ends(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac") as (at, space):
        await at["mac"].home.go_away()
        await at["pi"].start(space)

        # Act
        await at["pi"].home.devices.remove(await at["mac"].home.sync.id())
        await at["office"].home.meet()
        await at["pi"].is_("interrupted")

    # Assert
    assert nothing_left(at["pi"])


async def test_without_other_devices_a_missing_agent_is_an_error(tmp_path: Path) -> None:
    # Arrange
    async with homes(tmp_path, "mac") as (home,):
        space = str(home.notebook.edit({"kind": "space", "title": "Lab"})["id"])

        def missing(agent: Agent, web: bool) -> list[str]:
            raise ToolError("Install it first")

        workers = agents.Runs(home.notebook, None, how=missing)

        # Act & Assert
        with pytest.raises(ToolError, match="Install"):
            await workers.start("claude", "Prices", space, "prices", False, ".", [])


async def test_a_device_that_takes_no_work_is_given_none(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path, "mac") as (at, space):
        at["mac"].home.devices.takes_work = False
        await at["mac"].home.meet()

        # Act
        result = await at["pi"].start(space)
        device = await at["mac"].home.sync.id()
        reply = await at["pi"].home.devices.ask(
            device, {"ask": "run", "id": "0" * 12, "prompt": "{}"}, wait=1
        )

    # Assert
    assert "none of your devices has Claude Code" in result.output
    assert "refused" in reply


async def test_what_waits_is_listed_with_what_it_needs(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, space):
        await at["pi"].start(space)
        await at["mac"].is_("waiting")

        # Act
        (waiting,) = await at["mac"].work.waiting()

    # Assert
    assert (waiting.title, waiting.needs) == ("Prices", "Claude Code")


async def test_an_unknown_device_asks_for_nothing(tmp_path: Path) -> None:
    # Arrange
    async with desks(tmp_path) as (at, _), homes_alone(tmp_path) as stranger:
        # Act & Assert
        with pytest.raises(DeviceError):
            await stranger.devices.ask(await at["pi"].home.sync.id(), {"ask": "run"}, wait=1)


@asynccontextmanager
async def homes_alone(folder: Path) -> AsyncIterator[Home]:
    apart = folder / "stranger"
    apart.mkdir()
    async with homes(apart, "stranger") as (home,):
        yield home
