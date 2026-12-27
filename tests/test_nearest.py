"""When several devices hear Groot's name, one of them answers (core/nearest.py)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from groot.core.nearest import Nearest
from tests.fake_network import Network, device
from tests.test_telling import Spot, spots

pytestmark = pytest.mark.anyio

# Said just now, and heard as it was said.
WITHIN = 3.0


class Ear(Spot):
    """A device that listens for its name, on a clock the test moves."""

    def __init__(
        self, network: Network, folder: Path, name: str, time: list[float], *, listens: bool = True
    ) -> None:
        super().__init__(network, folder, name)
        self.window = asyncio.Event()
        self.nearest = Nearest(
            self.devices,
            listens=lambda: listens,
            clock=lambda: time[0],
            sleep=self._wait,
        )

    async def _wait(self, _: float) -> None:
        await self.window.wait()


@asynccontextmanager
async def ears(
    folder: Path, *names: str, silent: tuple[str, ...] = ()
) -> AsyncIterator[tuple[list[float], list[Ear]]]:
    network, time = Network(), [100.0]
    found = [Ear(network, folder, name, time, listens=name not in silent) for name in names]
    async with spots(network, *found):
        yield time, found


async def settled(*calls: asyncio.Task[bool]) -> None:
    """Until each has asked the others, and waits for who else heard it."""
    for _ in range(20):
        await asyncio.sleep(0)


async def test_the_one_that_heard_it_loudest_answers(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi", "desk") as (_, found):
        # Act
        calls = [
            asyncio.create_task(ear.nearest.called(level, WITHIN))
            for ear, level in zip(found, (0.2, 0.7, 0.4), strict=True)
        ]
        await settled(*calls)
        for ear in found:
            ear.window.set()
        answers = await asyncio.gather(*calls)

    # Assert
    assert answers == [False, True, False]


async def test_one_of_two_that_heard_it_the_same_answers(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (_, found):
        # Act
        calls = [asyncio.create_task(ear.nearest.called(0.5, WITHIN)) for ear in found]
        await settled(*calls)
        for ear in found:
            ear.window.set()
        answers = await asyncio.gather(*calls)

    # Assert
    assert sorted(answers) == [False, True]


async def test_one_that_hears_it_late_leaves_it_to_the_one_that_answers(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        mac.window.set()
        await mac.nearest.called(0.2, WITHIN)
        time[0] += 1.5

        # Act
        answers = await pi.nearest.called(0.9, WITHIN)

    # Assert
    assert not answers


async def test_called_again_later_another_can_answer(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        mac.window.set()
        pi.window.set()
        await mac.nearest.called(0.9, WITHIN)
        time[0] += WITHIN + 1

        # Act
        answers = await pi.nearest.called(0.2, WITHIN)

    # Assert
    assert answers


@pytest.mark.parametrize("others", ["none", "asleep", "not listening"])
async def test_nobody_is_waited_for_who_could_not_have_heard_it(
    tmp_path: Path, others: str
) -> None:
    # Arrange
    names = ("mac",) if others == "none" else ("mac", "pi")
    async with ears(tmp_path, *names, silent=("pi",)) as (_, found):
        if others == "asleep":
            found[0].network.later(minutes=1)

        # Act
        # The window never ends.
        answers = await asyncio.wait_for(found[0].nearest.called(0.1, WITHIN), 1)

    # Assert
    assert answers


@pytest.mark.parametrize(("near", "far", "stays"), [(0.8, 0.2, True), (0.2, 0.8, False)])
async def test_a_conversation_goes_to_the_device_the_user_walked_to(
    tmp_path: Path, near: float, far: float, stays: bool
) -> None:
    """The mac is awake and listens without its name; the pi hears its name."""
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        pi.window.set()

        # Act
        mac.nearest.hears(near)
        time[0] += 1
        called = await pi.nearest.called(far, WITHIN)
        time[0] += 2
        goes_on = mac.nearest.goes_on(near, 5.0)

    # Assert
    assert (goes_on, called) == (stays, not stays)


async def test_a_device_alone_goes_on_with_what_it_hears(tmp_path: Path) -> None:
    # Arrange
    network = Network()
    nearest = Nearest(device(network, tmp_path, "mac"), listens=lambda: True)

    # Act
    nearest.hears(0.5)

    # Assert
    assert nearest.goes_on(0.5, 5.0)


# With Voice ID, a device answers only a voice it knows


async def heard_by(found: list[Ear], *levels: float, checks: bool = True) -> list[bool]:
    """All of them hear the name, as loud as that."""
    calls = [
        asyncio.create_task(ear.nearest.called(level, WITHIN, checks=checks))
        for ear, level in zip(found, levels, strict=True)
    ]
    await settled(*calls)
    for ear in found:
        ear.window.set()
    return await asyncio.gather(*calls)


async def test_one_that_knows_the_voice_answers_when_the_nearer_one_does_not(
    tmp_path: Path,
) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (_, (mac, pi)):
        await heard_by([mac, pi], 0.2, 0.7)

        # Act: the mac is done first, and waits for what the pi makes of it.
        standing_in = asyncio.create_task(mac.nearest.recognized(True))
        await settled()
        waited = not standing_in.done()
        refused = await pi.nearest.recognized(False)

        # Assert
        assert waited
        assert not refused
        # As soon as the other one is done.
        assert await asyncio.wait_for(standing_in, 1)


async def test_the_nearer_one_answers_a_voice_that_both_know(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (_, (mac, pi)):
        await heard_by([mac, pi], 0.2, 0.7)

        # Act
        answers = await asyncio.gather(*(ear.nearest.recognized(True) for ear in (mac, pi)))

    # Assert
    assert answers == [False, True]


async def test_nobody_answers_a_voice_that_nobody_knows(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (_, found):
        await heard_by(found, 0.2, 0.7)

        # Act
        answers = await asyncio.gather(*(ear.nearest.recognized(False) for ear in found))

    # Assert
    assert answers == [False, False]


async def test_of_two_that_know_the_voice_the_nearer_one_stands_in(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi", "desk") as (_, found):
        await heard_by(found, 0.2, 0.7, 0.4)

        # Act
        answers = await asyncio.gather(
            *(
                ear.nearest.recognized(knows)
                for ear, knows in zip(found, (True, False, True), strict=True)
            )
        )

    # Assert
    assert answers == [False, False, True]


async def test_a_nearer_one_that_knows_nobody_answers_everybody(tmp_path: Path) -> None:
    # Arrange: the pi has Voice ID off.
    async with ears(tmp_path, "mac", "pi") as (_, (mac, pi)):
        calls = [
            asyncio.create_task(mac.nearest.called(0.2, WITHIN, checks=True)),
            asyncio.create_task(pi.nearest.called(0.7, WITHIN)),
        ]
        await settled(*calls)
        mac.window.set()
        pi.window.set()
        await asyncio.gather(*calls)

        # Act
        answers = await asyncio.wait_for(mac.nearest.recognized(True), 1)

    # Assert
    assert not answers


async def test_one_that_never_says_what_it_made_of_the_voice_counts_as_answering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setattr("groot.core.nearest.VERDICT_SECONDS", 0.01)
    async with ears(tmp_path, "mac", "pi") as (_, (mac, pi)):
        await heard_by([mac, pi], 0.2, 0.7)

        # Act
        answers = await mac.nearest.recognized(True)

    # Assert
    assert not answers


async def test_one_that_heard_it_late_stands_in_for_the_one_that_answers(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        mac.window.set()
        await mac.nearest.called(0.2, WITHIN, checks=True)
        time[0] += 1.5
        await pi.nearest.called(0.9, WITHIN, checks=True)
        await mac.nearest.recognized(False)

        # Act
        answers = await pi.nearest.recognized(True)

    # Assert
    assert answers


async def test_one_that_answers_goes_on_though_another_heard_it_louder_but_late(
    tmp_path: Path,
) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        mac.window.set()
        await mac.nearest.called(0.2, WITHIN, checks=True)
        time[0] += 1.5
        await pi.nearest.called(0.9, WITHIN, checks=True)

        # Act
        answers = await asyncio.gather(*(ear.nearest.recognized(True) for ear in (mac, pi)))

    # Assert
    assert answers == [True, False]


async def test_one_that_refused_a_voice_does_not_hold_up_the_next_call(tmp_path: Path) -> None:
    # Arrange
    async with ears(tmp_path, "mac", "pi") as (time, (mac, pi)):
        mac.window.set()
        pi.window.set()
        await mac.nearest.called(0.9, WITHIN, checks=True)
        await mac.nearest.recognized(False)
        time[0] += 1

        # Act: the user has gone to the pi and calls again.
        answers = await pi.nearest.called(0.95, WITHIN, checks=True)

    # Assert
    assert answers
