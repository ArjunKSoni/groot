"""Several devices in a room hear Groot's name: the one that heard it loudest answers.

They agree while the user is still speaking, so the answer isn't later for it. What goes
between them is a number, how loud it was, and never what was said. One that hears the name
late, when another has said it answers, leaves it to that one.

A device with Voice ID on answers only a voice it knows, and may know the user's less well
than another in the room does. So each says what it made of the voice, yes or no, and when
all that were nearer refused it, the next one that knows it answers.
"""

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from groot.core.devices import Devices
from groot.domain.devices import Device, Message
from groot.errors import DeviceError

HEARD, VERDICT = "heard", "verdict"
# How long others have to hear it too, and to answer.
WINDOW_SECONDS = 0.6
ASK_SECONDS = 0.5
# How long another may take to say what it made of the voice: it may still be listening.
VERDICT_SECONDS = 3.0
# Something heard longer ago than this was said before.
LONGEST_SECONDS = 30.0


@dataclass
class _Heard:
    level: float
    at: float
    # This device answers: it is too late for the others.
    answers: bool = False


class _Voice:
    """What this device makes of the voice that called, once it knows."""

    def __init__(self, level: float, at: float, *, checks: bool) -> None:
        self.level = level
        self.at = at
        self.checks = checks
        # Who had said that they answer.
        self.answering: set[str] = set()
        self.known: bool | None = None
        self.decided = asyncio.Event()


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
        self._voice: _Voice | None = None
        devices.answers |= {HEARD: self._answer, VERDICT: self._answer_verdict}

    async def called(self, level: float, within: float, *, checks: bool = False) -> bool:
        """Groot's name was heard here, at most `within` seconds ago. Whether this device
        is the one to answer. `checks`: it answers only voices it knows, and says what it
        made of this one (`recognized`)."""
        others = self._devices.live()
        voice = self._voice = _Voice(level, self._clock(), checks=checks)
        if not others:
            return True
        here = self._here = _Heard(level, self._clock())
        told = await asyncio.gather(*(self._ask(device, here, within) for device in others))
        voice.answering = {d.here for d, how in zip(others, told, strict=True) if how == "answers"}
        if voice.answering:
            self._here = None
            return False
        if "listens" in told:
            await self._sleep(WINDOW_SECONDS)
        if self._louder_elsewhere(level, within):
            self._here = None
            return False
        here.answers = True
        return True

    async def recognized(self, known: bool) -> bool:
        """Whether the voice that called is one this device knows. Whether it is the one to
        answer it: also when it isn't the nearest, if all that are nearer refused it."""
        voice, here = self._voice, self._here
        if voice is None:
            return known
        voice.known = known
        voice.decided.set()
        if not known:
            self._here = None
            return False
        if here is not None and here.answers:
            return True
        louder = self._louder(voice.level, self._clock() - voice.at + WINDOW_SECONDS)
        nearer = [d for d in self._devices.live() if d.here in voice.answering | louder]
        if not all(await asyncio.gather(*(self._refused(device) for device in nearer))):
            return False
        self._here = _Heard(voice.level, self._clock(), answers=True)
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
        return bool(self._louder(level, within))

    def _louder(self, level: float, within: float) -> set[str]:
        """The devices that heard it better."""
        since = self._clock() - within
        return {
            name
            for name, heard in self._there.items()
            if heard.at >= since and (heard.level, name) > (level, self._devices.here)
        }

    async def _refused(self, device: Device) -> bool:
        try:
            wait = VERDICT_SECONDS + ASK_SECONDS
            reply = await self._devices.ask(device.id, {"ask": VERDICT}, wait=wait)
        except DeviceError:
            # As if it had answered: better no answer than two.
            return False
        return reply.get("refused") is True

    async def _answer_verdict(self, device: str, message: Message) -> Message:
        voice = self._voice
        if voice is None or not voice.checks or self._clock() - voice.at > LONGEST_SECONDS:
            return {"refused": False}
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(voice.decided.wait(), VERDICT_SECONDS)
        return {"refused": voice.known is False}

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
