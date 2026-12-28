"""Starting Groot's service again when what it read at its start changed on another device.

Settings, servers and sign-ins are read once, by many parts and by servers in processes of
their own. So they are taken up as everything else at a start, once Groot has nothing to do:
that takes a second or two, and a question asked meanwhile waits that long.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

# Seconds for what else may be changing, and between two looks at whether Groot is busy.
SETTLES = 1.5
LOOKS = 1.0


class Restarts:
    def __init__(
        self,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._sleep = sleep
        # Whether nothing goes on right now.
        self.idle: Callable[[], bool] = lambda: True
        # Whether something long is at work that a restart would cut off.
        self.at_work: Callable[[], Awaitable[bool]] | None = None
        # How, which only whoever runs the service knows.
        self.how: Callable[[], None] | None = None
        self._waiting: asyncio.Task[None] | None = None

    def soon(self) -> None:
        if self._waiting is None or self._waiting.done():
            self._waiting = asyncio.create_task(self._when_idle())

    async def close(self) -> None:
        if self._waiting is not None:
            self._waiting.cancel()
            await asyncio.gather(self._waiting, return_exceptions=True)

    async def _when_idle(self) -> None:
        await self._sleep(SETTLES)
        while not self.idle() or (self.at_work is not None and await self.at_work()):
            await self._sleep(LOOKS)
        if self.how is None:
            log.warning("restart Groot to use what changed on another device")
            return
        log.info("starting again, to use what changed on another device")
        self.how()
