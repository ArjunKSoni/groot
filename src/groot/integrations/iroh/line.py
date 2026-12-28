"""The connection between the user's devices: iroh (https://github.com/n0-computer/iroh).

The only code that imports it. A device's address is its public key. Two devices connect
straight to each other and encrypt from one to the other, so nobody in between can read
along; on different networks a relay introduces them, and passes the encrypted traffic on
when no direct way is found.

This is the one door into Groot that isn't on loopback. iroh proves which key is on the other
side before a connection stands, and only then is `Answers.admit` asked: a device that isn't let
in is told why and nothing it sends is read. Every question is asked for again, so one
that is removed is no longer heard on a connection it already had.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self, TypeVar

import iroh

from groot.config import Settings
from groot.domain.devices import Admission, Answers, Contact, Message
from groot.errors import DeviceError, DeviceRemoved, DeviceUnknown, DeviceUnreachable
from groot.integrations.android import lend_network
from groot.machine import on_android

log = logging.getLogger(__name__)
_T = TypeVar("_T")

ALPN = b"groot/devices/1"
# The longest question or answer, in bytes: the longest document there can be fits.
LIMIT = 16 * 1024 * 1024
# Seconds a device that connects has to show its key, and to finish a question.
GREETING_SECONDS = 10.0
READING_SECONDS = 60.0
# How long closing waits for the answers under way, such as to a device that says goodbye.
LAST_WORDS_SECONDS = 1.0
# Seconds to wait for the relay when Groot has just come up, before going without it.
RELAY_SECONDS = 5.0
# Connections that haven't shown their key yet: more are turned away.
GREETINGS_AT_ONCE = 32
# The ports a device picks from, so that it is still found where it last was.
FIRST_PORT, PORTS = 49152, 16384

_BYE = 0
# What a device that isn't let in is told, as a number and a word. Code 2, "removed", is what
# an earlier Groot said, and what makes one erase all it has: it is understood, never said. One
# that doesn't know the word takes the device for out of reach, and keeps everything.
_TURNED_AWAY: dict[Admission, tuple[int, str]] = {
    Admission.UNKNOWN: (1, "unknown"),
    Admission.REMOVED: (3, "off-the-list"),
}
_REFUSALS: dict[str, type[DeviceError]] = {
    "unknown": DeviceUnknown,
    "off-the-list": DeviceRemoved,
    "removed": DeviceRemoved,
}


@dataclass(frozen=True)
class Relay:
    """What helps devices on different networks find each other. `none`: only the same network."""

    kind: Literal["none", "public", "own"] = "none"
    url: str = ""
    token: str = ""

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        if settings.device_relay != "own":
            return cls(settings.device_relay)
        if not settings.device_relay_url:
            raise DeviceError("give the address of your relay in Settings → Devices")
        token = settings.device_relay_token.get_secret_value()
        return cls("own", settings.device_relay_url, token)


class IrohLine:
    def __init__(self, endpoint: iroh.Endpoint, answers: Answers, *, relayed: bool) -> None:
        self._endpoint = endpoint
        self._answers = answers
        self._id = str(endpoint.id())
        self._connections: dict[str, iroh.Connection] = {}
        self._dialing: dict[str, asyncio.Lock] = {}
        # Devices that were removed: what was on its way to one isn't sent again.
        self._gone: set[str] = set()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._replies: set[asyncio.Task[None]] = set()
        self._greeting = asyncio.Semaphore(GREETINGS_AT_ONCE)
        self._relay_up = self._spawn(self._endpoint.online()) if relayed else None
        self._spawn(self._take_calls())

    @classmethod
    async def open(cls, key: bytes, answers: Answers, relay: Relay) -> "IrohLine":
        if on_android():
            lend_network(Path(iroh.__file__).parent / "libiroh_ffi.so")
        try:
            public = iroh.SecretKey.from_bytes(key).public().to_bytes()
            port = FIRST_PORT + int.from_bytes(public[:2]) % PORTS
            try:
                endpoint = await iroh.Endpoint.bind(_options(key, relay, f"0.0.0.0:{port}"))
            except iroh.IrohError as exc:
                if not exc.is_kind(iroh.IrohErrorKind.BIND):
                    raise
                # Something else has it: any other will do, though others must look for it anew.
                endpoint = await iroh.Endpoint.bind(_options(key, relay, None))
        except iroh.IrohError as exc:
            raise DeviceError(f"the connection could not be set up: {exc.message()}") from None
        return cls(endpoint, answers, relayed=relay.kind != "none")

    @property
    def id(self) -> str:
        return self._id

    async def contact(self) -> Contact:
        if self._relay_up is not None:
            # Once: a device that is offline doesn't wait for it each time.
            coming, self._relay_up = self._relay_up, None
            await asyncio.wait({coming}, timeout=RELAY_SECONDS)
        address = self._endpoint.addr()
        return Contact(relay=address.relay_url() or "", addresses=tuple(address.direct_addresses()))

    async def ask(self, device: str, contact: Contact, message: Message, *, wait: float) -> Message:
        packed = _packed(message)
        try:
            async with asyncio.timeout(wait):
                for attempt in range(2):
                    if device in self._gone:
                        break
                    connection, fresh = await self._connection(device, contact)
                    try:
                        return await self._exchange(connection, packed)
                    except iroh.IrohError:
                        self._forget(device, connection)
                        if refused := _refusal(connection):
                            raise refused from None
                        # It may have restarted since the last question: called once more.
                        if fresh or attempt:
                            raise
        except (iroh.IrohError, TimeoutError):
            raise DeviceUnreachable("the device is out of reach") from None
        raise DeviceUnreachable("the device is out of reach")

    def hang_up(self, device: str) -> None:
        """For good. It isn't told why here: it hears that when it calls again, and only
        then is it known that it has."""
        self._gone.add(device)
        if (connection := self._connections.pop(device, None)) is not None:
            connection.close(_BYE, b"")

    async def close(self) -> None:
        if replies := self._replies - {asyncio.current_task()}:
            await asyncio.wait(replies, timeout=LAST_WORDS_SECONDS)
        for connection in self._connections.values():
            connection.close(_BYE, b"")
        self._connections.clear()
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._endpoint.close()

    # Asking

    async def _connection(self, device: str, contact: Contact) -> tuple[iroh.Connection, bool]:
        """The connection there is, whoever opened it, or a new one (True)."""
        async with self._dialing.setdefault(device, asyncio.Lock()):
            open_one = self._connections.get(device)
            if open_one is not None and open_one.close_reason() is None:
                return open_one, False
            address = iroh.EndpointAddr(
                iroh.EndpointId.from_string(device), contact.relay or None, list(contact.addresses)
            )
            connection = await self._endpoint.connect(address, ALPN)
            if device in self._gone:
                connection.close(_BYE, b"")
                raise DeviceUnreachable("the device was removed")
            self._keep(device, connection)
            return connection, True

    async def _exchange(self, connection: iroh.Connection, packed: bytes) -> Message:
        stream = await connection.open_bi()
        await stream.send().write_all(packed)
        await stream.send().finish()
        reply = _unpacked(await stream.recv().read_to_end(LIMIT))
        if isinstance(wrong := reply.get("error"), str):
            raise DeviceError(wrong)
        answer = reply.get("answer")
        if not isinstance(answer, dict):
            raise DeviceError("the device's answer couldn't be read; one may need an update")
        return answer

    # Being asked

    async def _take_calls(self) -> None:
        while (incoming := await self._endpoint.accept_next()) is not None:
            if self._greeting.locked():
                await incoming.refuse()
                continue
            self._spawn(self._greet(incoming))

    async def _greet(self, incoming: iroh.Incoming) -> None:
        async with self._greeting:
            try:
                async with asyncio.timeout(GREETING_SECONDS):
                    connection = await (await incoming.accept()).connect()
            except (iroh.IrohError, TimeoutError):
                return
        device = str(connection.remote_id())
        if self._turned_away(device, connection):
            return
        self._keep(device, connection)

    def _keep(self, device: str, connection: iroh.Connection) -> None:
        """Questions go both ways over a connection, whoever opened it."""
        self._connections[device] = connection
        self._spawn(self._hear(device, connection))

    async def _hear(self, device: str, connection: iroh.Connection) -> None:
        with contextlib.suppress(iroh.IrohError):
            while True:
                stream = await connection.accept_bi()
                if self._turned_away(device, connection):
                    break
                reply = self._spawn(self._reply(device, stream))
                self._replies.add(reply)
                reply.add_done_callback(self._replies.discard)
        self._forget(device, connection)

    async def _reply(self, device: str, stream: iroh.BiStream) -> None:
        try:
            async with asyncio.timeout(READING_SECONDS):
                asked = await stream.recv().read_to_end(LIMIT)
            try:
                reply = _packed({"answer": await self._answers.answer(device, _unpacked(asked))})
            except DeviceError as exc:
                reply = _packed({"error": str(exc)})
            except Exception:
                log.exception("a question from device %s failed", device[:8])
                reply = _packed({"error": "something went wrong in Groot over there"})
            await stream.send().write_all(reply)
            await stream.send().finish()
            # Until the other side has all of it: what is still on its way when a connection
            # closes is lost.
            await stream.send().stopped()
        except (iroh.IrohError, TimeoutError):
            # The other side has gone, or sent too much: nobody waits for the answer.
            with contextlib.suppress(iroh.IrohError):
                await stream.send().reset(_BYE)

    def _turned_away(self, device: str, connection: iroh.Connection) -> bool:
        admission = self._answers.admit(device)
        if admission is Admission.YES:
            return False
        code, word = _TURNED_AWAY[admission]
        connection.close(code, word.encode())
        return True

    # Bookkeeping

    def _forget(self, device: str, connection: iroh.Connection) -> None:
        if self._connections.get(device) is connection:
            del self._connections[device]

    def _spawn(self, work: Coroutine[Any, Any, _T]) -> asyncio.Task[_T]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task


def _options(key: bytes, relay: Relay, address: str | None) -> iroh.EndpointOptions:
    match relay.kind:
        case "none":
            # Nothing outside the network is asked, or told that this device exists.
            preset, mode = iroh.preset_minimal(), iroh.RelayMode.disabled()
        case "own":
            preset = iroh.preset_minimal()
            relays = iroh.RelayMode.custom_from_urls([relay.url])
            mode = (
                iroh.RelayMode.custom(relays.relay_map().with_auth_token(relay.token))
                if relay.token
                else relays
            )
        case "public":
            preset, mode = iroh.preset_n0(), iroh.RelayMode.default_mode()
    return iroh.EndpointOptions(
        preset=preset, secret_key=key, alpns=[ALPN], relay_mode=mode, bind_addr=address
    )


def _refusal(connection: iroh.Connection) -> DeviceError | None:
    """Why the other device closed the connection, if it doesn't let this one in."""
    reason = connection.close_reason() or ""
    refused = next((error for word, error in _REFUSALS.items() if word in reason), None)
    return refused("this device isn't let in over there") if refused else None


def _packed(message: Message) -> bytes:
    try:
        packed = json.dumps(message, ensure_ascii=False).encode()
    except UnicodeEncodeError:
        raise DeviceError("there is something in that text that can't be sent") from None
    if len(packed) > LIMIT:
        raise DeviceError("that is too much to send to another device at once")
    return packed


def _unpacked(packed: bytes) -> Message:
    try:
        message = json.loads(packed)
    except (ValueError, RecursionError):
        message = None
    if not isinstance(message, dict):
        raise DeviceError("a device said something unreadable; one may need an update")
    return message
