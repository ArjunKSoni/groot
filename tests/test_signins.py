"""Sign-ins that several devices share (core/signins.py)."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from groot.config import Settings
from groot.core.signins import SignIns
from groot.domain.signins import LeftToTheService
from groot.errors import AuthError
from groot.llm.chatgpt import ChatGPTProvider
from groot.llm.chatgpt_auth import ChatGPTTokens
from groot.storage.files import write_private
from tests.fake_network import until
from tests.homes import Home, homes

pytestmark = pytest.mark.anyio


# How a sign-in is renewed, whichever it is.
CHATGPT = "chatgpt"


class OpenAI:
    """Renews a sign-in once with each refresh token, as the real one does."""

    def __init__(self) -> None:
        self.good = "refresh-0"
        self.asked = 0
        self.renewed = 0
        self.ended = False

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        self.asked += 1
        sent = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if self.ended or sent["refresh_token"] != self.good:
            self.ended = True
            return httpx2.Response(400, json={"error": "refresh_token_reused"})
        self.renewed += 1
        self.good = f"refresh-{self.renewed}"
        return httpx2.Response(
            200,
            json={
                "access_token": f"access-{self.renewed}",
                "refresh_token": self.good,
                "expires_in": 3600,
            },
        )


def sign_in(home: Home, *, expires_in: float) -> None:
    write_private(
        home.settings.chatgpt_auth_path,
        json.dumps(
            {
                "host_id": f"host-{home.name}",
                "client_id": "app",
                "access_token": "access-0",
                "refresh_token": "refresh-0",
                "expires_at": time.time() + expires_in,
            }
        ),
    )


def stored(home: Home) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(home.settings.chatgpt_auth_path.read_text())
    return data


def tokens(home: Home, openai: OpenAI) -> ChatGPTTokens:
    signins = SignIns(home.devices, home.master, share=home.sync.take_in, fetch=home.sync.fetch)
    held = ChatGPTTokens(
        home.settings.chatgpt_auth_path,
        transport=httpx2.MockTransport(openai.answer),
        renewals=signins,
    )
    signins.renews(CHATGPT, held.access_token)
    return held


async def goes_on(home: Home, seconds: float) -> None:
    """Time passes while the devices are up."""
    for _ in range(round(seconds / 5)):
        home.network.later(seconds=5)
        await asyncio.sleep(0.01)


@asynccontextmanager
async def signed_in(folder: Path, *, expires_in: float) -> AsyncIterator[list[Home]]:
    async with homes(folder, "mac", "pi", joined=False) as (mac, pi):
        sign_in(mac, expires_in=expires_in)
        await pi.join(mac)
        await until(lambda: mac.master.may_renew(CHATGPT) and pi.master.holder == "mac-data")
        yield [mac, pi]


async def test_each_device_uses_the_one_sign_in(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=3600) as (mac, pi):
        # Arrange
        openai = OpenAI()

        # Act
        got = [await tokens(home, openai).access_token() for home in (mac, pi)]

        # Assert
        assert got == ["access-0", "access-0"]
        assert stored(pi).get("host_id") != "host-mac"


async def test_the_master_renews_it_for_the_others(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Arrange
        openai = OpenAI()
        here, there = tokens(mac, openai), tokens(pi, openai)

        # Act
        got = [await there.access_token(), await here.access_token(), await there.access_token()]

        # Assert
        assert got == ["access-1"] * 3
        assert (openai.renewed, openai.ended) == (1, False)


async def test_a_device_that_came_back_alone_leaves_the_sign_in_alone(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Arrange
        openai = OpenAI()
        there = tokens(pi, openai)
        pi.network.away.add(await mac.devices.id())

        # Act & Assert
        with pytest.raises(AuthError, match="mac"):
            await there.access_token()
        assert openai.renewed == 0
        assert stored(pi)["refresh_token"] == "refresh-0"


async def test_a_command_beside_the_service_renews_nothing_that_is_shared(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, _):
        # Arrange
        openai = OpenAI()
        beside = ChatGPTTokens(
            mac.settings.chatgpt_auth_path,
            transport=httpx2.MockTransport(openai.answer),
            renewals=LeftToTheService(),
        )

        # Act & Assert
        with pytest.raises(AuthError, match="service"):
            await beside.access_token()
        assert openai.renewed == 0


async def test_a_provider_knows_when_its_sign_in_is_shared(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, _):
        # Act & Assert
        with pytest.raises(AuthError, match="service"):
            await ChatGPTProvider(mac.settings).tokens.access_token()


def test_with_one_device_a_command_may_renew(tmp_path: Path) -> None:
    # Act
    provider = ChatGPTProvider(Settings(_env_file=None, timezone="UTC", data_dir=tmp_path))

    # Assert
    assert provider.tokens.renewals is None


async def test_signing_in_again_on_any_device_reaches_all(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Act
        write_private(
            pi.settings.chatgpt_auth_path,
            json.dumps(stored(pi) | {"refresh_token": "new", "access_token": "new"}),
        )

        # Assert
        await until(lambda: stored(mac)["refresh_token"] == "new")
        assert stored(mac)["host_id"] == "host-mac"


async def test_a_sign_in_refused_here_is_not_taken_from_a_device_that_is_away(
    tmp_path: Path,
) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Arrange: the two were cut off from each other, and the pi renewed it on its own.
        openai = OpenAI()
        here = tokens(mac, openai)
        await pi.go_away()
        await goes_on(mac, 60)
        openai.good = "refresh-of-the-pi"
        write_private(
            pi.settings.chatgpt_auth_path,
            json.dumps(stored(pi) | {"refresh_token": openai.good, "access_token": "of-the-pi"}),
        )

        # Act
        with pytest.raises(AuthError, match="ended"):
            await here.access_token()
        with pytest.raises(AuthError, match="ended"):
            await here.access_token()
        asked = openai.asked
        pi.network.away.clear()
        await pi.meet()

        # Assert
        assert asked == 1
        await until(lambda: stored(mac).get("refresh_token") == "refresh-of-the-pi")
        assert stored(pi)["refresh_token"] == "refresh-of-the-pi"


async def test_a_sign_in_that_has_ended_has_ended_on_every_device(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Arrange
        openai = OpenAI()
        openai.ended = True

        # Act
        with pytest.raises(AuthError, match="ended"):
            await tokens(mac, openai).access_token()

        # Assert
        assert "refresh_token" not in stored(mac)
        await until(lambda: "refresh_token" not in stored(pi))


async def test_signing_in_to_one_thing_says_nothing_about_another(tmp_path: Path) -> None:
    async with signed_in(tmp_path, expires_in=10) as (mac, pi):
        # Arrange: the mac can't know whether the pi has renewed something meanwhile.
        folder = mac.settings.mcp_auth_dir
        folder.mkdir(exist_ok=True)
        await pi.go_away()
        mac.network.later(hours=8)
        await goes_on(mac, 60)
        await until(mac.master.leads)

        # Act
        write_private(folder / "jira.json", json.dumps({"tokens": {"access_token": "new"}}))

        # Assert
        await until(lambda: mac.master.may_renew("mcp jira"))
        assert not mac.master.may_renew(CHATGPT)
