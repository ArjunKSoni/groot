"""Browser sign-in (OAuth) for web address servers you add."""

import argparse
import json
import socket
import stat
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from anyio import create_task_group, sleep
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthToken
from pydantic import ValidationError

from groot.cli import cmd_mcp
from groot.config import Settings
from groot.errors import AuthError, ConfigError
from groot.tools import manage, oauth
from groot.tools.hub import ToolHub
from groot.tools.registry import ADDED_DEFAULT, Registry, ServerSpec, load_servers, save_registry

pytestmark = pytest.mark.anyio

URL = "https://mcp.example.test/mcp"
AUTH = "https://auth.example.test"


def yours(name: str = "tracker", **fields: object) -> ServerSpec:
    entry: dict[str, object] = {
        "url": URL,
        "auth": "oauth",
        "permission": ADDED_DEFAULT,
        "untrusted_content": True,
        "added": True,
    }
    return ServerSpec(name=name, **(entry | fields))


def signed_in_as(auth_dir: Path, name: str, access: str = "access-1") -> None:
    oauth.token_path(auth_dir, name).parent.mkdir(parents=True, exist_ok=True)
    oauth.token_path(auth_dir, name).write_text(
        json.dumps({"tokens": {"access_token": access, "token_type": "Bearer"}})
    )


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


async def anyio_sleep() -> None:
    await sleep(0.02)


def mcp_args(action: str, name: str) -> argparse.Namespace:
    return argparse.Namespace(action=action, name=name, json=False)


class SignInServer:
    """A web address server that signs in through the browser, and its
    sign-in service, as the MCP authorization spec describes them."""

    def __init__(self) -> None:
        self.registered = 0
        self.signed: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url).split("?")[0]
        if url == URL:
            bearer = request.headers.get("authorization", "")
            if bearer != "Bearer issued-token":
                return httpx2.Response(
                    401,
                    headers={
                        "WWW-Authenticate": 'Bearer resource_metadata="https://mcp.example.test/'
                        '.well-known/oauth-protected-resource"'
                    },
                )
            self.signed.append(bearer)
            return httpx2.Response(200, json={"ok": True})
        if url.endswith("/.well-known/oauth-protected-resource"):
            return httpx2.Response(200, json={"resource": URL, "authorization_servers": [AUTH]})
        if url == f"{AUTH}/.well-known/oauth-authorization-server":
            return httpx2.Response(
                200,
                json={
                    "issuer": AUTH,
                    "authorization_endpoint": f"{AUTH}/authorize",
                    "token_endpoint": f"{AUTH}/token",
                    "registration_endpoint": f"{AUTH}/register",
                    "response_types_supported": ["code"],
                    "code_challenge_methods_supported": ["S256"],
                },
            )
        if url == f"{AUTH}/register":
            self.registered += 1
            sent = json.loads(request.content)
            return httpx2.Response(201, json=sent | {"client_id": "groot-client"})
        if url == f"{AUTH}/token":
            return httpx2.Response(
                200,
                json={
                    "access_token": "issued-token",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "refresh_token": "refresh-1",
                },
            )
        return httpx2.Response(404)


def test_your_web_address_server_may_sign_in_through_the_browser() -> None:
    # Act
    spec = yours()

    # Assert
    assert spec.auth == "oauth"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"url": None, "command": "tracker-mcp"}, "auth only applies to url"),
        ({"auth": "google"}, "only Google's Drive, Docs and Sheets"),
    ],
)
def test_a_browser_sign_in_is_only_for_a_web_address_and_googles_only_for_google(
    fields: dict[str, object], message: str
) -> None:
    # Act & Assert
    with pytest.raises(ValidationError, match=message):
        yours("tracker", **fields)


async def test_tokens_are_kept_owner_only_and_signing_in_again_keeps_the_registration(
    tmp_path: Path,
) -> None:
    # Arrange
    store = oauth.TokenFile(oauth.token_path(tmp_path / "mcp-auth", "tracker"))
    await store.set_client_info(
        OAuthClientInformationFull(client_id="groot-client", redirect_uris=["http://127.0.0.1/cb"])
    )
    await store.set_tokens(OAuthToken(access_token="access-1", token_type="Bearer"))

    # Act
    store.forget_tokens()

    # Assert
    path = oauth.token_path(tmp_path / "mcp-auth", "tracker")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert await store.get_tokens() is None
    info = await store.get_client_info()
    assert info is not None and info.client_id == "groot-client"


async def test_the_whole_sign_in_registers_signs_in_and_signs_each_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    service = SignInServer()
    opened: list[str] = []

    async def browser(url: str) -> None:
        opened.append(url)

    async def answer() -> AuthorizationCodeResult:
        state = parse_qs(urlsplit(opened[-1]).query)["state"][0]
        return AuthorizationCodeResult(code="code-1", state=state)

    monkeypatch.setattr(oauth, "_open_browser", browser)
    monkeypatch.setattr(oauth, "_wait_for_code", answer)
    auth = oauth.provider(yours(), tmp_path, interactive=True)

    # Act
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(service), auth=auth) as http:
        response = await http.get(URL)

    # Assert
    asked = parse_qs(urlsplit(opened[0]).query)
    assert response.status_code == 200
    assert opened[0].startswith(f"{AUTH}/authorize?")
    assert asked["redirect_uri"] == [f"http://127.0.0.1:{oauth.REDIRECT_PORT}/callback"]
    assert asked["code_challenge_method"] == ["S256"]
    assert service.registered == 1
    assert service.signed == ["Bearer issued-token"]
    assert oauth.signed_in(tmp_path, "tracker")


async def test_without_a_sign_in_the_service_never_opens_the_browser(tmp_path: Path) -> None:
    # Arrange
    auth = oauth.provider(yours(), tmp_path)

    # Act & Assert
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(SignInServer()), auth=auth
    ) as http:
        with pytest.raises(AuthError, match="sign in from Settings"):
            await http.get(URL)


async def test_a_server_not_signed_in_is_skipped_before_it_is_contacted(tmp_path: Path) -> None:
    # Arrange
    spec = yours(url="https://unreachable.invalid/mcp")

    # Act
    async with ToolHub.from_specs([spec], auth_dir=tmp_path) as hub:
        problems = dict(hub.problems)

    # Assert
    assert problems == {"tracker": "not signed in to tracker: sign in from Settings → MCP Servers"}


async def test_the_browser_answer_is_caught_on_the_loopback_port() -> None:
    # Arrange
    port = free_port()
    callback = f"http://127.0.0.1:{port}/callback?code=code-1&state=abc"

    async def browser() -> list[int]:
        async with httpx2.AsyncClient() as http:
            for _ in range(50):
                try:
                    favicon = await http.get(f"http://127.0.0.1:{port}/favicon.ico")
                    break
                except httpx2.ConnectError:
                    await anyio_sleep()
            done = await http.get(callback)
        return [favicon.status_code, done.status_code]

    # Act
    async with create_task_group() as group:
        statuses: list[int] = []

        async def visit() -> None:
            statuses.extend(await browser())

        group.start_soon(visit)
        result = await oauth._wait_for_code(port)

    # Assert
    assert (result.code, result.state) == ("code-1", "abc")
    assert statuses == [404, 200]


async def test_a_refused_sign_in_says_so() -> None:
    # Arrange
    port = free_port()

    async def refuse() -> None:
        async with httpx2.AsyncClient() as http:
            for _ in range(50):
                try:
                    await http.get(f"http://127.0.0.1:{port}/callback?error=access_denied")
                    return
                except httpx2.ConnectError:
                    await anyio_sleep()

    # Act & Assert
    async with create_task_group() as group:
        group.start_soon(refuse)
        with pytest.raises(AuthError, match="refused \\(access_denied\\)"):
            await oauth._wait_for_code(port)


def test_a_listing_says_whether_your_server_is_signed_in(tmp_path: Path) -> None:
    # Arrange
    registry = Registry(builtin=(), added=(yours(), yours("other")))
    signed_in_as(tmp_path, "tracker")

    # Act
    rows = manage.listing(registry, auth_dir=tmp_path)

    # Assert
    assert {row["name"]: row["signed_in"] for row in rows} == {"tracker": True, "other": False}
    assert all(row["auth"] == "oauth" for row in rows)


def test_saving_a_draft_keeps_its_browser_sign_in() -> None:
    # Arrange
    draft = manage.Draft(name="tracker", url=URL, auth="oauth")

    # Act
    registry = manage.save(Registry(builtin=(), added=()), draft)

    # Assert
    assert registry.added[0].auth == "oauth"


def test_signing_in_is_only_for_a_server_that_signs_in_through_the_browser(
    settings: Settings,
) -> None:
    # Arrange
    tokened = yours(auth=None, headers={"Authorization": "Bearer x"})
    save_registry(Registry(builtin=(), added=(tokened,)), settings.added_servers_path)

    # Act & Assert
    with pytest.raises(ConfigError, match="doesn't sign in through the browser"):
        cmd_mcp(settings, mcp_args("login", "tracker"))


def test_signing_out_forgets_the_tokens(settings: Settings) -> None:
    # Arrange
    save_registry(Registry(builtin=(), added=(yours(),)), settings.added_servers_path)
    signed_in_as(settings.mcp_auth_dir, "tracker")

    # Act
    cmd_mcp(settings, mcp_args("logout", "tracker"))

    # Assert
    assert not oauth.signed_in(settings.mcp_auth_dir, "tracker")


def test_removing_a_server_forgets_its_sign_in(settings: Settings) -> None:
    # Arrange
    save_registry(Registry(builtin=(), added=(yours(),)), settings.added_servers_path)
    signed_in_as(settings.mcp_auth_dir, "tracker")

    # Act
    cmd_mcp(settings, mcp_args("remove", "tracker"))

    # Assert
    assert not oauth.token_path(settings.mcp_auth_dir, "tracker").exists()


def test_your_file_keeps_that_a_server_signs_in_through_the_browser(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "servers.toml"
    save_registry(Registry(builtin=(), added=(yours(),)), path)

    # Act
    loaded = load_servers(path, added=True)

    # Assert
    assert [spec.auth for spec in loaded] == ["oauth"]
