"""The real connection between devices, on this machine and with no relay."""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack
from typing import TypeAlias

import iroh
import pytest
from pydantic import SecretStr

from groot.config import Settings
from groot.domain.devices import Admission, Contact, Message
from groot.errors import DeviceError, DeviceRemoved, DeviceUnknown, DeviceUnreachable
from groot.integrations.iroh.line import (
    ALPN,
    LAST_WORDS_SECONDS,
    LIMIT,
    IrohLine,
    Relay,
    _packed,
    _unpacked,
)
from tests.fake_network import until

pytestmark = pytest.mark.anyio

HOME = Relay()


class Echo:
    """Answers with what it was asked, if it lets the other in."""

    def __init__(self, admission: Admission = Admission.YES) -> None:
        self.admission = admission
        self.heard: list[tuple[str, Message]] = []

    def admit(self, device: str) -> Admission:
        return self.admission

    async def answer(self, device: str, message: Message) -> Message:
        self.heard.append((device, message))
        if "fail" in message:
            raise DeviceError("that can't be done")
        if "wait" in message:
            await asyncio.sleep(message["wait"])
        return {"echo": message}


Open: TypeAlias = Callable[[Echo], Awaitable[IrohLine]]


@pytest.fixture
async def line() -> AsyncIterator[Open]:
    async with AsyncExitStack() as stack:

        async def open_one(answers: Echo) -> IrohLine:
            opened = await IrohLine.open(os.urandom(32), answers, HOME)
            stack.push_async_callback(opened.close)
            return opened

        yield open_one


async def test_two_devices_talk_directly(line: Open) -> None:
    # Arrange
    there = Echo()
    one, other = await line(Echo()), await line(there)

    # Act
    reply = await one.ask(other.id, await other.contact(), {"ask": "hello"}, wait=5)

    # Assert
    assert reply == {"echo": {"ask": "hello"}}
    assert there.heard == [(one.id, {"ask": "hello"})]


async def test_same_key_is_the_same_device(line: Open) -> None:
    # Arrange
    key = os.urandom(32)

    # Act
    first = await IrohLine.open(key, Echo(), HOME)
    await first.close()
    second = await IrohLine.open(key, Echo(), HOME)
    await second.close()

    # Assert
    assert first.id == second.id
    assert len(first.id) == 64


@pytest.mark.parametrize(
    ("admission", "error"),
    [(Admission.UNKNOWN, DeviceUnknown), (Admission.REMOVED, DeviceRemoved)],
)
async def test_who_is_not_let_in_is_told_why_and_never_read(
    line: Open, admission: Admission, error: type[DeviceError]
) -> None:
    # Arrange
    closed = Echo(admission)
    one, other = await line(Echo()), await line(closed)

    # Act
    with pytest.raises(error):
        await one.ask(other.id, await other.contact(), {"ask": "hello"}, wait=5)

    # Assert
    assert closed.heard == []


@pytest.fixture
async def caller() -> AsyncIterator[Callable[[IrohLine], Awaitable[iroh.Connection]]]:
    """Something that isn't Groot: it connects, and says nothing."""
    options = iroh.EndpointOptions(
        preset=iroh.preset_minimal(), relay_mode=iroh.RelayMode.disabled()
    )
    endpoint = await iroh.Endpoint.bind(options)

    async def call(line: IrohLine) -> iroh.Connection:
        contact = await line.contact()
        address = iroh.EndpointAddr(
            iroh.EndpointId.from_string(line.id), None, list(contact.addresses)
        )
        return await endpoint.connect(address, ALPN)

    yield call
    await endpoint.close()


async def test_who_is_not_let_in_is_hung_up_on_without_a_word(
    line: Open, caller: Callable[[IrohLine], Awaitable[iroh.Connection]]
) -> None:
    # Arrange
    other = await line(Echo(Admission.UNKNOWN))

    # Act
    connection = await caller(other)
    reason = await asyncio.wait_for(connection.closed(), 5)

    # Assert
    assert "unknown" in reason


async def test_hanging_up_ends_the_connection_at_once(
    line: Open, caller: Callable[[IrohLine], Awaitable[iroh.Connection]]
) -> None:
    # Arrange
    there = Echo()
    other = await line(there)
    connection = await caller(other)
    stream = await connection.open_bi()
    await stream.send().write_all(b"{}")
    await stream.send().finish()
    await stream.recv().read_to_end(LIMIT)

    # Act
    other.hang_up(there.heard[0][0])
    reason = await asyncio.wait_for(connection.closed(), 5)

    # Assert: it calls again to hear why, and then this device knows that it has.
    assert "removed" not in reason


async def test_a_device_that_was_hung_up_on_is_never_called_again(line: Open) -> None:
    # Arrange: a question is on its way to it.
    there = Echo()
    one, other = await line(Echo()), await line(there)
    contact = await other.contact()
    await one.ask(other.id, contact, {"ask": 1}, wait=5)
    asking = asyncio.create_task(one.ask(other.id, contact, {"wait": 30}, wait=5))
    await until(lambda: len(there.heard) == 2)

    # Act
    one.hang_up(other.id)
    with pytest.raises(DeviceUnreachable):
        await asking
    with pytest.raises(DeviceUnreachable):
        await one.ask(other.id, contact, {"ask": 2}, wait=5)

    # Assert
    assert [message for _, message in there.heard] == [{"ask": 1}, {"wait": 30}]


async def test_who_was_removed_during_a_question_hears_why(line: Open) -> None:
    # Arrange
    there = Echo()
    one, other = await line(Echo()), await line(there)
    contact = await other.contact()
    await one.ask(other.id, contact, {"ask": 1}, wait=5)
    asking = asyncio.create_task(one.ask(other.id, contact, {"wait": 30}, wait=5))
    await until(lambda: len(there.heard) == 2)

    # Act
    there.admission = Admission.REMOVED
    other.hang_up(one.id)

    # Assert
    with pytest.raises(DeviceRemoved):
        await asking


async def test_an_earlier_groot_is_not_told_to_erase_itself(
    line: Open, caller: Callable[[IrohLine], Awaitable[iroh.Connection]]
) -> None:
    # Arrange: it looks for the word "removed", and erases all it has when it finds it.
    there = await line(Echo(Admission.REMOVED))

    # Act
    connection = await caller(there)
    await connection.closed()

    # Assert
    reason = connection.close_reason() or ""
    assert "off-the-list" in reason
    assert "removed" not in reason
    assert "unknown" not in reason


async def test_device_removed_during_a_connection_is_no_longer_heard(line: Open) -> None:
    # Arrange
    there = Echo()
    one, other = await line(Echo()), await line(there)
    contact = await other.contact()
    await one.ask(other.id, contact, {"ask": 1}, wait=5)
    there.admission = Admission.REMOVED

    # Act
    with pytest.raises(DeviceRemoved):
        await one.ask(other.id, contact, {"ask": 2}, wait=5)

    # Assert
    assert [message for _, message in there.heard] == [{"ask": 1}]


async def test_answer_comes_back_over_the_connection_the_other_opened(line: Open) -> None:
    # Arrange
    here = Echo()
    one, other = await line(here), await line(Echo())
    await one.ask(other.id, await other.contact(), {"ask": "hello"}, wait=5)

    # Act: the other was never told where this one is.
    reply = await other.ask(one.id, Contact(), {"ask": "back"}, wait=5)

    # Assert
    assert reply == {"echo": {"ask": "back"}}


async def test_a_goodbye_is_answered_by_one_that_hangs_up_for_good_on_it(line: Open) -> None:
    # Arrange
    class Last(Echo):
        """Alone once the other has gone, so it closes its line."""

        async def answer(self, device: str, message: Message) -> Message:
            self.closing = asyncio.create_task(other.close())
            await asyncio.sleep(0.01)
            return await super().answer(device, message)

    one, other = await line(Echo()), await line(Last())

    # Act
    reply = await one.ask(other.id, await other.contact(), {"ask": "leave"}, wait=5)

    # Assert
    assert reply == {"echo": {"ask": "leave"}}


async def test_a_question_nobody_answers_does_not_hold_up_closing(line: Open) -> None:
    # Arrange
    there = Echo()
    one, other = await line(Echo()), await line(there)
    asking = asyncio.create_task(
        one.ask(other.id, await other.contact(), {"ask": "news", "wait": 30}, wait=30)
    )
    await until(lambda: bool(there.heard))

    # Act
    async with asyncio.timeout(LAST_WORDS_SECONDS + 2):
        await other.close()

    # Assert
    with pytest.raises(DeviceUnreachable):
        await asking


async def test_device_that_restarted_is_reached_again(line: Open) -> None:
    # Arrange
    key = os.urandom(32)
    one, other = await line(Echo()), await IrohLine.open(key, Echo(), HOME)
    await one.ask(other.id, await other.contact(), {"ask": 1}, wait=5)
    await other.close()
    again = await IrohLine.open(key, Echo(), HOME)

    # Act
    reply = await one.ask(again.id, await again.contact(), {"ask": 2}, wait=5)
    await again.close()

    # Assert
    assert reply == {"echo": {"ask": 2}}


async def test_what_went_wrong_over_there_is_said_here(line: Open) -> None:
    # Arrange
    one, other = await line(Echo()), await line(Echo())

    # Act & Assert
    with pytest.raises(DeviceError, match="that can't be done"):
        await one.ask(other.id, await other.contact(), {"fail": True}, wait=5)


async def test_device_that_is_off_is_out_of_reach(line: Open) -> None:
    # Arrange
    one, other = await line(Echo()), await line(Echo())
    contact = await other.contact()
    await other.close()

    # Act & Assert
    with pytest.raises(DeviceUnreachable):
        await one.ask(other.id, contact, {"ask": "hello"}, wait=0.5)


async def test_slow_answer_does_not_hold_up_another(line: Open) -> None:
    # Arrange
    one, other = await line(Echo()), await line(Echo())
    contact = await other.contact()
    slow = asyncio.create_task(one.ask(other.id, contact, {"wait": 5}, wait=6))
    await asyncio.sleep(0.05)

    # Act
    reply = await one.ask(other.id, contact, {"ask": "quick"}, wait=1)

    # Assert
    assert reply == {"echo": {"ask": "quick"}}
    assert not slow.done()
    slow.cancel()


async def test_message_too_long_is_refused(line: Open) -> None:
    # Arrange
    there = Echo()
    one, other = await line(Echo()), await line(there)

    # Act & Assert
    with pytest.raises(DeviceError):
        await one.ask(other.id, await other.contact(), {"text": "x" * LIMIT}, wait=5)
    assert there.heard == []


@pytest.mark.parametrize("packed", [b"[" * 200_000, b"\xff\xfe", b"[1]", b"9" * 5000])
def test_what_cannot_be_read_is_refused_in_plain_words(packed: bytes) -> None:
    # Act & Assert
    with pytest.raises(DeviceError, match="unreadable"):
        _unpacked(packed)


def test_text_that_is_no_text_is_not_sent() -> None:
    # Act & Assert: half of a character, as a broken file name has.
    with pytest.raises(DeviceError, match="can't be sent"):
        _packed({"name": "\ud83d"})


async def test_address_that_makes_no_sense_is_out_of_reach(line: Open) -> None:
    # Arrange
    one, other = await line(Echo()), await line(Echo())
    nonsense = Contact(relay="not a url", addresses=("nowhere",))

    # Act & Assert
    with pytest.raises(DeviceUnreachable):
        await one.ask(other.id, nonsense, {"ask": "hello"}, wait=1)


@pytest.mark.parametrize(
    ("chosen", "relay"),
    [
        ({"device_relay": "none"}, Relay()),
        ({"device_relay": "public"}, Relay("public")),
        (
            {
                "device_relay": "own",
                "device_relay_url": "https://relay.example.com",
                "device_relay_token": SecretStr("word"),
            },
            Relay("own", "https://relay.example.com", "word"),
        ),
        # What was typed for one's own relay goes to nobody else.
        (
            {"device_relay": "public", "device_relay_token": SecretStr("word")},
            Relay("public"),
        ),
    ],
)
def test_relay_is_the_one_the_user_chose(
    settings: Settings, chosen: dict[str, object], relay: Relay
) -> None:
    # Act
    found = Relay.from_settings(settings.model_copy(update=chosen))

    # Assert
    assert found == relay


def test_own_relay_needs_its_address(settings: Settings) -> None:
    # Arrange
    chosen = settings.model_copy(update={"device_relay": "own"})

    # Act & Assert
    with pytest.raises(DeviceError, match="Settings → Devices"):
        Relay.from_settings(chosen)
