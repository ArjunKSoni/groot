"""Several devices in a room hear Groot's name: the one that heard it loudest answers.

They agree while the user is still speaking, so the answer isn't later for it. What goes
between them is a number, how loud it was, and never what was said. One that hears the name
late, when another has said it answers, leaves it to that one.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from groot.core.devices import Devices
from groot.domain.devices import Device, Message
from groot.errors import DeviceError

HEARD = "heard"
# How long others have to hear it too, and to answer.
WINDOW_SECONDS = 0.6
ASK_SECONDS = 0.5
# Something heard longer ago than this was said before.
LONGEST_SECONDS = 30.0


@dataclass
class _Heard:
    level: float
    at: float
    # This device answers: it is too late for the others.
    answers: bool = False


class Nearest:
    def __init__(
        self,
        devices: Devices,
        *,
        listens: Callable[[], bool],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """`listens`: whether something on this device listens for the name at all."""
        self._devices = devices
        self._listens = listens
        self._clock = clock
        self._sleep = sleep
        self._here: _Heard | None = None
        # By the name a device's data goes by.
        self._there: dict[str, _Heard] = {}
        devices.answers[HEARD] = self._answer

    async def called(self, level: float, within: float) -> bool:
        """Groot's name was heard here, at most `within` seconds ago. Whether this device
        is the one to answer."""
        others = self._devices.live()
        if not others:
            return True
        here = self._here = _Heard(level, self._clock())
        told = await asyncio.gather(*(self._ask(device, here, within) for device in others))
        if "answers" in told:
            self._here = None
            return False
        if "listens" in told:
            await self._sleep(WINDOW_SECONDS)
        if self._louder_elsewhere(level, within):
            self._here = None
            return False
        here.answers = True
        return True

    def hears(self, level: float) -> None:
        """The user goes on speaking to this device, which needs no name for that."""
        self._here = _Heard(level, self._clock())

    def goes_on(self, level: float, within: float) -> bool:
        """They have finished speaking: whether it was to this device, and not to one they
        called by name in the last `within` seconds and are nearer to."""
        return not self._louder_elsewhere(level, within)

    # Below

    def _louder_elsewhere(self, level: float, within: float) -> bool:
        since = self._clock() - within
        return any(
            heard.at >= since and (heard.level, name) > (level, self._devices.here)
            for name, heard in self._there.items()
        )

    async def _ask(self, device: Device, here: _Heard, within: float) -> str:
        asked = {"ask": HEARD, "level": here.level, "within": within}
        try:
            reply = await self._devices.ask(device.id, asked, wait=ASK_SECONDS)
        except DeviceError:
            return ""
        if reply.get("answers") is True:
            return "answers"
        if (level := _number(reply.get("level"))) is not None:
            self._there[device.here] = _Heard(level, self._clock())
        return "listens" if reply.get("listens") is True else ""

    async def _answer(self, device: str, message: Message) -> Message:
        now = self._clock()
        within = min(_number(message.get("within")) or 0.0, LONGEST_SECONDS)
        here = self._here
        if here is not None and now - here.at > within:
            here = None
        if here is not None and here.answers:
            return {"answers": True}
        level = _number(message.get("level"))
        name = next((d.here for d in self._devices.others() if d.id == device), "")
        if level is not None:
            self._there[name] = _Heard(level, now)
        return {"listens": self._listens(), "level": here.level if here else None}


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None
