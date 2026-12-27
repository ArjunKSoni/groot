"""Renewing the sign-ins the user's devices share: the master does it, the others ask it."""

from collections.abc import Awaitable, Callable

from groot.core.devices import Devices
from groot.core.master import Master
from groot.domain.devices import Message
from groot.domain.signins import Renew
from groot.errors import AuthError, DeviceError, GrootError

RENEW = "renew"
# Seconds the master may take, which asks a service elsewhere.
RENEW_SECONDS = 40.0


class SignIns:
    def __init__(
        self,
        devices: Devices,
        master: Master,
        *,
        share: Callable[[], Awaitable[None]],
        fetch: Callable[[str], Awaitable[None]],
    ) -> None:
        """`share` takes in what was just written to a file here, and `fetch` brings all that
        another device has (core/sync.py)."""
        self._devices = devices
        self._master = master
        self._share = share
        self._fetch = fetch
        self._how: dict[str, Renew] = {}
        devices.answers[RENEW] = self._answer

    def renews(self, kind: str, how: Renew) -> None:
        self._how[kind] = how

    async def renewed_elsewhere(self, kind: str) -> bool:
        if self._master.may_renew(kind):
            return False
        renews = next((d for d in self._devices.others() if d.here == self._master.holder), None)
        if renews is None:
            missing = " or ".join(self._master.waits_for())
            raise AuthError(
                f"the sign-in may have been renewed on {missing}, which can't be reached now. "
                "Turn it on, or sign in here"
            )
        try:
            await self._devices.ask(renews.id, {"ask": RENEW, "kind": kind}, wait=RENEW_SECONDS)
        except DeviceError as exc:
            raise AuthError(f"{renews.name} renews the sign-in: {exc}") from None
        await self._fetch(renews.id)
        return True

    def certain(self) -> bool:
        return len(self._devices.live()) == len(self._devices.others())

    async def _answer(self, device: str, message: Message) -> Message:
        kind = str(message.get("kind"))
        how = self._how.get(kind)
        if how is None:
            raise DeviceError("it isn't used there")
        if not self._master.may_renew(kind):
            raise DeviceError("it doesn't for now; try again in a minute")
        try:
            await how()
        except GrootError as exc:
            raise DeviceError(str(exc)) from None
        await self._share()
        return {}
