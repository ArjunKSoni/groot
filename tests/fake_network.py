"""Devices connected in memory: what iroh does between machines, without a network."""

import asyncio
import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from groot.core.devices import Devices
from groot.domain.devices import Admission, Answers, Contact
from groot.errors import DeviceError, DeviceRemoved, DeviceUnknown, DeviceUnreachable
from groot.storage.database import connect
from groot.storage.devices import DeviceStore
from tests.conftest import IST

START = datetime(2027, 1, 4, 9, 0, tzinfo=IST)


async def until(so: Callable[[], bool]) -> None:
    """Waits for the devices to get somewhere, however slow the machine."""
    for _ in range(5000):
        if so():
            return
        await asyncio.sleep(0.001)
    raise AssertionError("it never came to that")


class Network:
    """Every line that is open, by the id of its device."""

    def __init__(self) -> None:
        self.lines: dict[str, FakeLine] = {}
        # Devices nobody can reach, and that reach nobody: asleep, or off the network.
        self.away: set[str] = set()
        # Pairs that can't reach each other, though others reach both.
        self.apart: list[set[str]] = []
        self.now = START
        # Seconds that went by, whatever the clock says.
        self.passed = 0.0
        # Questions on their way.
        self.asking = 0
        # Who asked whom, and a future that is done once one of the two hangs up on the other.
        self.open_asks: list[tuple[str, str, asyncio.Future[None]]] = []
        self.answering: set[asyncio.Future[Any]] = set()
        # Set, and replaced, whenever time goes on.
        self.moved = asyncio.Event()

    def set_clock(self, **by: float) -> None:
        self.now += timedelta(**by)

    def later(self, **time: float) -> None:
        self.now += timedelta(**time)
        self.passed += timedelta(**time).total_seconds()
        moved, self.moved = self.moved, asyncio.Event()
        moved.set()

    def answered(self, answering: "asyncio.Future[Any]") -> None:
        self.answering.discard(answering)
        if not answering.cancelled():
            # Read, so that one whose asker has gone isn't complained about.
            answering.exception()

    async def open(self, key: bytes, answers: Answers) -> "FakeLine":
        line = FakeLine(self, key.hex(), answers)
        self.lines[line.id] = line
        return line


class FakeLine:
    def __init__(self, network: Network, device: str, answers: Answers) -> None:
        self.id = device
        self.answers = answers
        self.asked: list[tuple[str, Any]] = []
        self.hung_up: set[str] = set()
        # Whom it has a connection to.
        self._called: set[str] = set()
        self._network = network

    async def contact(self) -> Contact:
        return Contact(addresses=(f"{self.id[:4]}.test:1",))

    async def ask(
        self, device: str, contact: Contact, message: dict[str, Any], *, wait: float
    ) -> dict[str, Any]:
        self.asked.append((device, message))
        self._network.asking += 1
        try:
            return await self._ask(device, message)
        finally:
            self._network.asking -= 1

    async def _ask(self, device: str, message: dict[str, Any]) -> dict[str, Any]:
        other = self._network.lines.get(device)
        pair = {device, self.id}
        if other is None or pair & self._network.away or pair in self._network.apart:
            raise DeviceUnreachable("out of reach")
        match other.answers.admit(self.id):
            case Admission.REMOVED:
                raise DeviceRemoved("removed")
            case Admission.UNKNOWN:
                raise DeviceUnknown("unknown")
            case Admission.YES:
                return await self._exchange(other, device, message)

    async def _exchange(
        self, other: "FakeLine", device: str, message: dict[str, Any]
    ) -> dict[str, Any]:
        fresh = device not in self._called
        self._called.add(device)
        cut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        entry = (self.id, device, cut)
        self._network.open_asks.append(entry)
        # Over JSON, as between machines. What is asked goes on over there if the line is cut.
        answering = asyncio.ensure_future(
            other.answers.answer(self.id, json.loads(json.dumps(message)))
        )
        self._network.answering.add(answering)
        answering.add_done_callback(self._network.answered)
        either: set[asyncio.Future[Any]] = {answering, cut}
        try:
            await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self._network.open_asks.remove(entry)
        if cut.done():
            if fresh or device in self.hung_up:
                raise DeviceUnreachable("out of reach")
            # The other one may have restarted: called once more.
            self._called.discard(device)
            return await self._ask(device, message)
        try:
            sent: dict[str, Any] = json.loads(json.dumps(answering.result()))
        except DeviceError as exc:
            raise DeviceError(str(exc)) from None
        return sent

    def hang_up(self, device: str) -> None:
        self.hung_up.add(device)
        for asker, asked, cut in self._network.open_asks:
            if {asker, asked} == {device, self.id} and not cut.done():
                cut.set_result(None)

    async def close(self) -> None:
        self._network.lines.pop(self.id, None)


class OneThreadStore(DeviceStore):
    """The devices are read all over the service, so on its event loop only: two threads
    would get in each other's way on the one connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._thread = threading.get_ident()
        super().__init__(conn)

    def __getattribute__(self, name: str) -> Any:
        if name == "_conn" and threading.get_ident() != super().__getattribute__("_thread"):
            raise AssertionError("the devices were read from another thread")
        return super().__getattribute__(name)


def device(
    network: Network,
    folder: Path,
    name: str,
    *,
    system: str = "Linux",
    sleep: Callable[[float], Any] | None = None,
    battery: bool = False,
    can_lead: bool = True,
    shows: bool = False,
    here: str | None = None,
) -> Devices:
    """A device with a data folder of its own. It only asks around when told to."""
    data = folder / name
    data.mkdir(exist_ok=True)

    async def tick(_: float) -> None:
        network.later(seconds=1)
        await asyncio.sleep(0)

    return Devices(
        OneThreadStore(connect(data / "groot.db")),
        key_path=data / "device-key",
        name=name,
        system=system,
        here=here or f"{name}-data",
        battery=lambda: battery,
        leads=can_lead,
        shows=shows,
        open_line=network.open,
        clock=lambda: network.now,
        sleep=sleep or tick,
    )
