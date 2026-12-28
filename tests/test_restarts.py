"""Starting again when what was read at the start changed elsewhere (core/restarts.py)."""

import asyncio

import pytest

from groot.core.restarts import Restarts

pytestmark = pytest.mark.anyio


async def no_wait(_: float) -> None:
    await asyncio.sleep(0)


async def test_it_waits_until_nothing_goes_on() -> None:
    # Arrange
    busy, done = [True, True, False], asyncio.Event()
    restarts = Restarts(sleep=no_wait)
    restarts.idle = lambda: not busy.pop(0)
    restarts.how = done.set

    # Act
    restarts.soon()
    await asyncio.wait_for(done.wait(), 1)

    # Assert
    assert busy == []


async def test_several_changes_are_one_restart() -> None:
    # Arrange
    times: list[int] = []
    restarts = Restarts(sleep=no_wait)
    restarts.how = lambda: times.append(1)

    # Act
    for _ in range(3):
        restarts.soon()
    for _ in range(10):
        await asyncio.sleep(0)

    # Assert
    assert times == [1]


async def test_it_waits_for_an_agent_that_is_at_work() -> None:
    # Arrange
    working, done = [True, True, False], asyncio.Event()
    restarts = Restarts(sleep=no_wait)
    restarts.how = done.set

    async def at_work() -> bool:
        return working.pop(0)

    restarts.at_work = at_work

    # Act
    restarts.soon()
    await asyncio.wait_for(done.wait(), 1)

    # Assert
    assert working == []
