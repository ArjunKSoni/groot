"""One conversation on all of the user's devices: it follows them from one to the next.

After each answer a device tells the others how the conversation stands, so the next
question goes on with it wherever it is asked (`core/conversations.py`). One that was away
sees in the first hello that it missed something, and asks. All of it is done beside the
answers, never in their way, and stays in memory: on no disk, and in no log.
"""

import asyncio
import html
import logging
from collections.abc import Callable, Coroutine
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from groot.agent.loop import Conversation
from groot.core.conversations import Conversations, Mark, Talk
from groot.core.devices import Devices
from groot.domain.devices import Follower, Hello, Message
from groot.errors import DeviceError
from groot.memory.profile import apart, load_profile

log = logging.getLogger(__name__)

TALK = "talk"
# How long a device may take to be told: a long conversation, over a slow connection.
TALK_SECONDS = 20.0


class Talks(Follower):
    def __init__(
        self,
        devices: Devices,
        conversations: Conversations,
        *,
        profile_path: Path,
        clock: Callable[[], datetime],
    ) -> None:
        self._devices = devices
        self._conversations = conversations
        self._profile_path = profile_path
        self._clock = clock
        # The conversation each device has, and how all of it stood there when last heard.
        self._has: dict[str, Mark | None] = {}
        self._heard: dict[str, str] = {}
        # Who is being told, and whom to tell again since then.
        self._telling: dict[str, asyncio.Task[None]] = {}
        self._again: set[str] = set()
        self._asking: dict[str, asyncio.Task[None]] = {}
        conversations.device = devices.name
        conversations.changed = self._changed
        devices.answers[TALK] = self._answer
        devices.followers.append(self)

    async def close(self) -> None:
        going = [*self._telling.values(), *self._asking.values()]
        for task in going:
            task.cancel()
        await asyncio.gather(*going, return_exceptions=True)

    def general(self, profile: str) -> str:
        """What every device tells the model from the start. What the user said about one of
        them is told on that one (`place`), so the instructions are the same on all."""
        return apart(profile, self._names())[0]

    def _names(self) -> list[str]:
        others = self._devices.others()
        return [self._devices.name, *(d.name for d in others)] if others else []

    def place(self, conversation: Conversation) -> list[str]:
        """Where the user is, for the model: as a conversation opens, and when it goes on
        on another device. Nothing for somebody with one device."""
        others = self._devices.others()
        here = self._devices.here
        if not others or conversation.on == here:
            return []
        before = next((d.name for d in others if d.here == conversation.on), "")
        conversation.on = here
        this = f"“{html.escape(self._devices.name)}” ({html.escape(self._devices.system)})"
        if before:
            told = f"The user is now on their device {this}, no longer on “{html.escape(before)}”."
        else:
            names = ", ".join(f"“{html.escape(d.name)}” ({html.escape(d.system)})" for d in others)
            told = f"The user is on their device {this}. You are on their others too: {names}."
        _, about = apart(load_profile(self._profile_path), [self._devices.name])
        facts = "; ".join(fact for known in about.values() for fact in known)
        return [f"{told} What you know of this one: {facts}" if facts else told]

    # What the devices tell each other

    def says(self) -> dict[str, Any]:
        return {"talk": self._conversations.version(self._clock())}

    def heard(self, device: str, hello: Hello) -> None:
        there = hello.talk
        if (
            there
            and there != self._heard.get(device)
            and there != self._conversations.version(self._clock())
            and device not in self._asking
        ):
            self._start(self._asking, device, self._ask)

    def dropped(self, device: str) -> None:
        self._has.pop(device, None)
        self._heard.pop(device, None)

    def _changed(self) -> None:
        for device in self._devices.live():
            if device.id in self._telling:
                self._again.add(device.id)
            else:
                self._start(self._telling, device.id, self._tell)

    async def _tell(self, device: str) -> None:
        # Once the answer is on its way.
        await asyncio.sleep(0)
        while True:
            self._again.discard(device)
            talk = self._conversations.talk(self._clock())
            if talk is not None:
                await self._send(device, talk)
            if device not in self._again:
                return

    async def _send(self, device: str, talk: Talk) -> None:
        short = talk
        if self._has.get(device) == talk.mark:
            short = talk.model_copy(update={"conversation": None})
        reply = await self._question(device, short)
        if reply.get("lacks") is True and short is not talk:
            await self._question(device, talk)
        self._has[device] = talk.mark

    async def _question(self, device: str, talk: Talk | None) -> Message:
        told = talk.model_dump(mode="json") if talk else None
        return await self._devices.ask(device, {"ask": TALK, "talk": told}, wait=TALK_SECONDS)

    async def _ask(self, device: str) -> None:
        reply = await self._question(device, None)
        if reply.get("talk") is not None:
            self._take_in(device, reply["talk"])

    async def _answer(self, device: str, message: Message) -> Message:
        if message.get("talk") is not None:
            return {"lacks": not self._take_in(device, message["talk"])}
        talk = self._conversations.talk(self._clock())
        return {"talk": talk.model_dump(mode="json") if talk else None}

    def _take_in(self, device: str, told: object) -> bool:
        try:
            talk = Talk.model_validate(told)
        except ValidationError:
            raise DeviceError("a conversation couldn't be read; one may need an update") from None
        whole = self._conversations.hear(talk)
        if whole:
            self._heard[device] = talk.version
            self._has[device] = talk.mark
        return whole

    def _start(
        self,
        tasks: dict[str, asyncio.Task[None]],
        device: str,
        work: Callable[[str], Coroutine[Any, Any, None]],
    ) -> None:
        async def quietly() -> None:
            try:
                await work(device)
            except DeviceError as exc:
                # It asks when it is back.
                log.debug("device %s: %s", device[:8], exc)
            except Exception:
                log.exception("passing the conversation on failed")
            finally:
                # At once: a change from here on starts another.
                del tasks[device]

        tasks[device] = asyncio.create_task(quietly())
