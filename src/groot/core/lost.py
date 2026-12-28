"""When the user has lost a device: ending the sign-ins it holds, and naming the rest.

Its key counts no longer from the moment it is removed (`devices.py`), but it still has a
copy of what opens the user's accounts. Groot ends what it can, so the user signs in once
more on any device. A key it can't end itself is named, never shown.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import httpx2
from pydantic import BaseModel, SecretStr

from groot.config import Settings, is_everywhere
from groot.errors import GrootError
from groot.tools.registry import ServerSpec

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SignInHeld:
    """A sign-in every device has. `end` asks the service to end it, then forgets it here;
    it raises when the service couldn't be asked, and then changes nothing."""

    name: str
    end: Callable[[], None]


class Lost(BaseModel):
    # What the user has to sign in to again, once, on any device.
    sign_in_again: list[str] = []
    # What only the user can end, where it was made.
    change: list[str] = []


async def end_sign_ins(
    settings: Settings, held: Sequence[SignInHeld], servers: Sequence[ServerSpec]
) -> Lost:
    outcomes = await asyncio.gather(*(asyncio.to_thread(_ended, sign_in) for sign_in in held))
    ended = [one.name for one, done in zip(held, outcomes, strict=True) if done]
    left = [f"{one.name} sign-in" for one in held if one.name not in ended]
    return Lost(sign_in_again=ended, change=[*left, *_keys(settings), *_server_keys(servers)])


def _ended(held: SignInHeld) -> bool:
    try:
        held.end()
    except (GrootError, httpx2.HTTPError) as exc:
        log.warning("the %s sign-in couldn't be ended: %s", held.name, type(exc).__name__)
        return False
    return True


def _keys(settings: Settings) -> list[str]:
    """The secrets among the settings all devices have, in words."""
    found = []
    for name in Settings.model_fields:
        value = getattr(settings, name)
        if isinstance(value, SecretStr) and value.get_secret_value() and is_everywhere(name):
            found.append(name.replace("_", " ").replace("api", "API").capitalize())
    return found


def _server_keys(servers: Sequence[ServerSpec]) -> list[str]:
    return [f"{server.name}: {key}" for server in servers for key in (*server.env, *server.headers)]
