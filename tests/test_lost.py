"""Ending the sign-ins of a device the user lost (core/lost.py)."""

import json
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest
from pydantic import SecretStr

from groot.bootstrap import end_shared_sign_ins
from groot.config import Settings
from groot.core.lost import SignInHeld, end_sign_ins
from groot.errors import AuthError
from groot.integrations.google import oauth as google
from groot.llm import chatgpt_auth
from groot.storage.files import write_private
from groot.tools import oauth
from groot.tools.registry import ServerSpec, save_added

pytestmark = pytest.mark.anyio

URL = "https://mcp.example.test/mcp"
JIRA = ServerSpec(
    name="jira",
    url=URL,
    headers={"Authorization": "Bearer hunter2"},
    permission="irreversible_write",
    untrusted_content=True,
    added=True,
)
TRACKER = JIRA.model_copy(update={"name": "tracker", "headers": {}, "auth": "oauth"})


class Services:
    """Answers whoever asks to end a sign-in."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, status: int = 200) -> None:
        self.asked: list[tuple[str, dict[str, str]]] = []
        self._status = status
        monkeypatch.setattr(httpx2, "post", self._post)
        monkeypatch.setattr(
            chatgpt_auth, "_discovery", lambda: {"revocation_endpoint": "https://openai.test/end"}
        )

    def _post(self, url: str, *, data: dict[str, str]) -> httpx2.Response:
        self.asked.append((url, data))
        return httpx2.Response(self._status)


def token_file(auth_dir: Path, **service: str) -> Path:
    path = oauth.token_path(auth_dir, "tracker")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "url": URL,
        "tokens": {"access_token": "a", "refresh_token": "r", "token_type": "Bearer"},
        "client_info": {"client_id": "groot"},
        "service": service,
    }
    write_private(path, json.dumps(data))
    return path


def signed_in(settings: Settings) -> None:
    write_private(
        settings.chatgpt_auth_path,
        json.dumps({"host_id": "h", "client_id": "c", "refresh_token": "r", "access_token": "a"}),
    )
    write_private(settings.google_token_path, json.dumps({"refresh_token": "g"}))


async def test_a_lost_devices_sign_ins_end_where_they_were_made(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    services = Services(monkeypatch)
    signed_in(settings)
    path = token_file(settings.mcp_auth_dir, revocation_endpoint="https://auth.example.test/end")
    save_added([JIRA, TRACKER], (), settings.added_servers_path)
    settings.discord_bot_token = SecretStr("hunter2")

    # Act
    left = await end_shared_sign_ins(settings)

    # Assert
    assert left.sign_in_again == ["ChatGPT", "Google", "tracker"]
    assert left.change == ["Discord bot token", "jira: Authorization"]
    assert {url: data["token"] for url, data in services.asked} == {
        "https://openai.test/end": "r",
        google.REVOKE_URL: "g",
        "https://auth.example.test/end": "r",
    }
    assert not settings.google_token_path.exists()
    assert not path.exists()
    assert json.loads(settings.chatgpt_auth_path.read_text()) == {"host_id": "h", "client_id": "c"}


async def test_a_sign_in_that_cannot_be_ended_stays_and_is_the_users_to_end(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    Services(monkeypatch, status=503)
    signed_in(settings)
    path = token_file(settings.mcp_auth_dir)
    save_added([TRACKER], (), settings.added_servers_path)

    # Act
    left = await end_shared_sign_ins(settings)

    # Assert
    assert left.sign_in_again == []
    assert left.change == ["ChatGPT sign-in", "Google sign-in", "tracker sign-in"]
    assert chatgpt_auth.is_signed_in(settings.chatgpt_auth_path)
    assert settings.google_token_path.exists()
    assert path.exists()


async def test_one_that_is_over_already_counts_as_ended(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    Services(monkeypatch, status=400)
    write_private(settings.google_token_path, json.dumps({"refresh_token": "g"}))

    # Act
    left = await end_shared_sign_ins(settings)

    # Assert
    assert left.sign_in_again == ["Google"]


def _refuses() -> None:
    raise AuthError("no")


def _offline() -> None:
    raise httpx2.ConnectError("offline")


@pytest.mark.parametrize("end", [_refuses, _offline])
async def test_one_failure_does_not_stop_the_others(
    settings: Settings, end: Callable[[], None]
) -> None:
    # Arrange
    held = [SignInHeld("One", end), SignInHeld("Two", lambda: None)]

    # Act
    left = await end_sign_ins(settings, held, [])

    # Assert
    assert left.sign_in_again == ["Two"]
    assert left.change == ["One sign-in"]
