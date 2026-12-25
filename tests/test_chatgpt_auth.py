import asyncio
import json
import stat
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from groot.errors import AuthError
from groot.llm import chatgpt_auth
from groot.llm.chatgpt_auth import (
    ChatGPTTokens,
    SignIn,
    issued_client_id,
    start_sign_in,
    verify_id_token,
)

pytestmark = pytest.mark.anyio

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def query(sign_in: SignIn) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(sign_in.url).query).items()}


def saved(path: Path, **values: Any) -> Path:
    path.write_text(json.dumps(values))
    return path


def stored(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def signed_in(path: Path, *, expires_at: float) -> Path:
    return saved(
        path,
        host_id="urn:uuid:host",
        client_id="oaiapp_test",
        access_token="old-access",
        refresh_token="old-refresh",
        scope="chatgpt.tokens.use.direct",
        expires_at=expires_at,
    )


def token_server(
    replies: list[httpx2.Response], sent: list[dict[str, str]]
) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return replies.pop(0)

    return httpx2.MockTransport(handler)


def id_token(**claims: Any) -> str:
    base = {
        "iss": "https://auth.openai.com",
        "aud": "oaiapp_test",
        "exp": int(time.time()) + 300,
        "nonce": "n-1",
        "email": "me@example.com",
    }
    return jwt.encode(base | claims, KEY, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def openai_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """OpenAI's published signing keys, served locally: our test key."""

    class Keys:
        def __init__(self, uri: str) -> None:
            pass

        def get_signing_key_from_jwt(self, token: str) -> jwt.PyJWK:
            return jwt.PyJWK.from_dict(
                json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1"}
            )

    monkeypatch.setattr(chatgpt_auth, "_discovery", lambda: {"jwks_uri": "https://keys"})
    monkeypatch.setattr(jwt, "PyJWKClient", Keys)


def test_first_sign_in_asks_openai_to_register_groot(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "chatgpt-auth.json"

    # Act
    sign_in = start_sign_in(path)

    # Assert
    params = query(sign_in)
    assert params["client_id"] == "dynamic_agent_client"
    assert params["agent_name_hint"] == "Groot"
    assert params["ext_agent_host_id"] == stored(path)["host_id"]
    assert params["ext_agent_host_id"].startswith("urn:uuid:")
    assert "chatgpt.tokens.use.direct" in params["scope"].split()
    assert params["resource"] == "https://api.openai.com/v1"
    assert params["redirect_uri"] == "http://127.0.0.1:1455/auth/callback"
    assert params["code_challenge_method"] == "S256"
    assert sign_in.client_id is None


def test_a_later_sign_in_reuses_the_issued_app_and_host(tmp_path: Path) -> None:
    # Arrange
    path = saved(tmp_path / "a.json", host_id="urn:uuid:host", client_id="oaiapp_test")

    # Act
    sign_in = start_sign_in(path)

    # Assert
    params = query(sign_in)
    assert params["client_id"] == "oaiapp_test"
    assert params["ext_agent_host_id"] == "urn:uuid:host"
    assert "agent_name_hint" not in params
    assert sign_in.client_id == "oaiapp_test"


def test_the_callback_gives_the_issued_client_id(tmp_path: Path) -> None:
    # Arrange
    sign_in = start_sign_in(tmp_path / "a.json")
    callback = {"state": sign_in.state, "code": "c", "client_id": "oaiapp_new"}

    # Act
    client_id = issued_client_id(sign_in, callback)

    # Assert
    assert client_id == "oaiapp_new"


@pytest.mark.parametrize(
    ("callback", "message"),
    [
        ({"state": "forged", "code": "c", "client_id": "oaiapp_new"}, "unexpected state"),
        ({"error": "access_denied"}, "not completed"),
        ({"code": "c", "client_id": "dynamic_agent_client"}, "did not register"),
        ({"code": "c"}, "did not register"),
    ],
)
def test_a_bad_callback_is_refused(tmp_path: Path, callback: dict[str, str], message: str) -> None:
    # Arrange
    sign_in = start_sign_in(tmp_path / "a.json")
    callback = {"state": sign_in.state} | callback

    # Act & Assert
    with pytest.raises(AuthError, match=message):
        issued_client_id(sign_in, callback)


def test_a_different_app_than_the_saved_one_is_refused(tmp_path: Path) -> None:
    # Arrange
    sign_in = start_sign_in(saved(tmp_path / "a.json", host_id="h", client_id="oaiapp_test"))
    callback = {"state": sign_in.state, "code": "c", "client_id": "oaiapp_other"}

    # Act & Assert
    with pytest.raises(AuthError, match="different app"):
        issued_client_id(sign_in, callback)


@pytest.mark.usefixtures("openai_keys")
def test_a_valid_id_token_is_accepted() -> None:
    # Act
    claims = verify_id_token(id_token(), client_id="oaiapp_test", nonce="n-1")

    # Assert
    assert claims["email"] == "me@example.com"


@pytest.mark.usefixtures("openai_keys")
@pytest.mark.parametrize(
    ("claims", "message"),
    [
        ({"nonce": "n-other"}, "another request"),
        ({"aud": "oaiapp_other"}, "failed checks"),
        ({"iss": "https://evil.example"}, "failed checks"),
        ({"exp": int(time.time()) - 60}, "failed checks"),
    ],
)
def test_a_wrong_id_token_is_refused(claims: dict[str, Any], message: str) -> None:
    # Act & Assert
    with pytest.raises(AuthError, match=message):
        verify_id_token(id_token(**claims), client_id="oaiapp_test", nonce="n-1")


async def test_a_valid_access_token_is_used_as_is(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, str]] = []
    path = signed_in(tmp_path / "a.json", expires_at=time.time() + 3600)
    tokens = ChatGPTTokens(path, transport=token_server([], sent))

    # Act
    token = await tokens.access_token()

    # Assert
    assert token == "old-access"
    assert sent == []


async def test_an_expiring_token_is_refreshed_and_the_refresh_token_rotated(
    tmp_path: Path,
) -> None:
    # Arrange
    sent: list[dict[str, str]] = []
    path = signed_in(tmp_path / "a.json", expires_at=time.time() + 30)
    reply = {
        "access_token": "new-access",
        "refresh_token": "new-refresh",
        "expires_in": 3600,
        "scope": "chatgpt.tokens.use.direct",
    }
    tokens = ChatGPTTokens(path, transport=token_server([httpx2.Response(200, json=reply)], sent))

    # Act
    token = await tokens.access_token()

    # Assert
    assert token == "new-access"
    assert sent == [
        {
            "grant_type": "refresh_token",
            "client_id": "oaiapp_test",
            "refresh_token": "old-refresh",
            "resource": "https://api.openai.com/v1",
        }
    ]
    data = stored(path)
    assert (data["access_token"], data["refresh_token"]) == ("new-access", "new-refresh")
    assert data["expires_at"] > time.time() + 3000
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


async def test_a_renewal_nobody_waits_for_any_more_is_still_saved(tmp_path: Path) -> None:
    # Arrange
    path = signed_in(tmp_path / "a.json", expires_at=0)
    asked, answer = asyncio.Event(), asyncio.Event()
    spent: list[str] = []

    async def renew(request: httpx2.Request) -> httpx2.Response:
        spent.append(parse_qs(request.content.decode())["refresh_token"][0])
        asked.set()
        await answer.wait()
        reply = {"access_token": "new-access", "refresh_token": "new-refresh"}
        return httpx2.Response(200, json=reply)

    tokens = ChatGPTTokens(path, transport=httpx2.MockTransport(renew))
    stopped = asyncio.create_task(tokens.access_token())
    await asked.wait()

    # Act
    stopped.cancel()
    await asyncio.wait({stopped})
    answer.set()
    token = await tokens.access_token()

    # Assert
    assert token == "new-access"
    assert spent == ["old-refresh"]
    assert stored(path)["refresh_token"] == "new-refresh"


async def test_a_renewal_without_a_network_says_so_and_keeps_the_sign_in(tmp_path: Path) -> None:
    # Arrange
    path = signed_in(tmp_path / "a.json", expires_at=0)

    def offline(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route to host")

    tokens = ChatGPTTokens(path, transport=httpx2.MockTransport(offline))

    # Act & Assert
    with pytest.raises(AuthError, match="could not reach ChatGPT"):
        await tokens.access_token()
    assert stored(path)["refresh_token"] == "old-refresh"


async def test_an_ended_sign_in_clears_the_tokens(tmp_path: Path) -> None:
    # Arrange
    path = signed_in(tmp_path / "a.json", expires_at=0)
    reply = httpx2.Response(400, json={"error": "invalid_grant"})
    tokens = ChatGPTTokens(path, transport=token_server([reply], []))

    # Act & Assert
    with pytest.raises(AuthError, match="groot chatgpt-login"):
        await tokens.access_token()
    assert stored(path) == {"host_id": "urn:uuid:host", "client_id": "oaiapp_test"}


async def test_not_signed_in_names_the_login_command(tmp_path: Path) -> None:
    # Arrange
    tokens = ChatGPTTokens(tmp_path / "missing.json")

    # Act & Assert
    with pytest.raises(AuthError, match="groot chatgpt-login"):
        await tokens.access_token()
