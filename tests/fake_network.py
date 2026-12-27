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
        # Questions on their way.
        self.asking = 0
        # Set, and replaced, whenever time goes on.
        self.moved = asyncio.Event()

    def later(self, **time: float) -> None:
        self.now += timedelta(**time)
        moved, self.moved = self.moved, asyncio.Event()
        moved.set()

    async def open(self, key: bytes, answers: Answers) -> "FakeLine":
        line = FakeLine(self, key.hex(), answers)
        self.lines[line.id] = line
        return line


class FakeLine:
    def __init__(self, network: Network, device: str, answers: Answers) -> None:
        self.id = device
        self.answers = answers
        self.asked: list[tuple[str, Any]] = []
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
                # Over JSON, as between machines.
                try:
                    reply = await other.answers.answer(self.id, json.loads(json.dumps(message)))
                except DeviceError as exc:
                    raise DeviceError(str(exc)) from None
                sent: dict[str, Any] = json.loads(json.dumps(reply))
                return sent

    def hang_up(self, device: str) -> None:
        pass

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
        here=f"{name}-data",
        battery=lambda: battery,
        leads=can_lead,
        shows=shows,
        open_line=network.open,
        clock=lambda: network.now,
        sleep=sleep or tick,
    )
