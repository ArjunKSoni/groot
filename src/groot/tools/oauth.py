"""Browser sign-in (OAuth) for a web address server you added.

`groot mcp login NAME`, which Settings → MCP Servers runs from its Sign in
button, opens the browser at the server's own sign-in page, catches the answer
on a loopback port and keeps the tokens owner-only in `mcp-auth/NAME.json`
under the data folder. Every later connection uses them, refreshing them when
they expire; a server not signed in is skipped with a note saying so, without
being contacted. The MCP SDK does the protocol (discovery, registering Groot as
a client, PKCE, refresh); this module only stores, opens and listens. Tokens
are never listed or logged.
"""

import asyncio
import json
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import parse_qs, urlsplit

from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from pydantic import AnyUrl

from groot.errors import AuthError, ConfigError
from groot.tools.connect import open_client
from groot.tools.registry import ServerSpec

CALLBACK_HOST = "127.0.0.1"
REDIRECT_PORT = 8767
CALLBACK_PATH = "/callback"
# How long the browser sign-in may take before it is given up.
SIGN_IN_SECONDS = 300.0


def token_path(auth_dir: Path, name: str) -> Path:
    return auth_dir / f"{name}.json"


def signed_in(auth_dir: Path, name: str) -> bool:
    return "tokens" in _read(token_path(auth_dir, name))


def sign_out(auth_dir: Path, name: str) -> bool:
    """Forgets the server's tokens and registration. Whether there were any."""
    path = token_path(auth_dir, name)
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


class TokenFile:
    """The SDK's token storage, in one owner-only file per server."""

    def __init__(self, path: Path) -> None:
        self._path = path

    async def get_tokens(self) -> OAuthToken | None:
        tokens = _read(self._path).get("tokens")
        return OAuthToken.model_validate(tokens) if tokens else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self._update("tokens", tokens.model_dump(mode="json", exclude_none=True))

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        info = _read(self._path).get("client_info")
        return OAuthClientInformationFull.model_validate(info) if info else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._update("client_info", client_info.model_dump(mode="json", exclude_none=True))

    def forget_tokens(self) -> None:
        """Keeps the registration, so signing in again needs no new one."""
        data = _read(self._path)
        if data.pop("tokens", None) is not None:
            _write(self._path, data)

    def _update(self, key: str, value: dict[str, Any]) -> None:
        _write(self._path, _read(self._path) | {key: value})


def provider(spec: ServerSpec, auth_dir: Path, *, interactive: bool = False) -> OAuthClientProvider:
    """Signs every request to the server with its tokens, refreshed when due.

    Only `interactive` (the sign-in itself) may open the browser: anywhere
    else, a server that needs a new sign-in fails with a note saying where.
    """
    if spec.url is None or spec.auth != "oauth":
        raise ConfigError(f"{spec.name!r} doesn't sign in through the browser")
    redirect: Callable[[str], Awaitable[None]]
    callback: Callable[[], Awaitable[AuthorizationCodeResult]]
    if interactive:
        redirect, callback = _open_browser, _wait_for_code
    else:
        redirect, callback = _needs_sign_in(spec.name), _never
    return OAuthClientProvider(
        server_url=spec.url,
        client_metadata=OAuthClientMetadata(
            client_name="Groot",
            redirect_uris=[AnyUrl(f"http://{CALLBACK_HOST}:{REDIRECT_PORT}{CALLBACK_PATH}")],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
        ),
        storage=TokenFile(token_path(auth_dir, spec.name)),
        redirect_handler=redirect,
        callback_handler=callback,
    )


async def sign_in(spec: ServerSpec, auth_dir: Path) -> int:
    """Signs in through the browser, then lists the server's tools as a check.
    Signing in again always asks the browser. Returns how many tools it offers."""
    if spec.url is None or spec.auth != "oauth":
        raise ConfigError(f"{spec.name!r} doesn't sign in through the browser")
    TokenFile(token_path(auth_dir, spec.name)).forget_tokens()
    auth = provider(spec, auth_dir, interactive=True)
    try:
        async with asyncio.timeout(SIGN_IN_SECONDS):
            async with open_client(spec.url, headers=spec.headers, auth=auth) as client:
                listed = await client.list_tools()
    except TimeoutError:
        raise AuthError(f"the sign-in to {spec.name} took too long; try again") from None
    if not signed_in(auth_dir, spec.name):
        raise AuthError(f"{spec.name} answered without asking you to sign in")
    return len(listed.tools)


async def _open_browser(url: str) -> None:
    print(f"Opening your browser to sign in. If it doesn't open, visit:\n{url}\n", flush=True)
    webbrowser.open(url)


async def _wait_for_code(port: int = REDIRECT_PORT) -> AuthorizationCodeResult:
    """The browser's answer, caught on the loopback port. Other requests (a
    favicon) are turned away and waited past."""
    answer: asyncio.Future[dict[str, str]] = asyncio.get_running_loop().create_future()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = (await reader.readline()).decode(errors="replace").split()
            while (await reader.readline()).strip():
                pass
            target = urlsplit(line[1]) if len(line) > 1 and line[0] == "GET" else None
            ours = target is not None and target.path == CALLBACK_PATH
            body = b"Groot: you can close this tab." if ours else b"Not found."
            status = b"200 OK" if ours else b"404 Not Found"
            writer.write(
                b"HTTP/1.1 " + status + b"\r\nContent-Type: text/plain; charset=utf-8\r\n"
                b"Content-Length: "
                + str(len(body)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + body
            )
            await writer.drain()
            if ours and target is not None and not answer.done():
                answer.set_result({k: v[0] for k, v in parse_qs(target.query).items()})
        finally:
            writer.close()

    try:
        server = await asyncio.start_server(handle, CALLBACK_HOST, port)
    except OSError:
        raise AuthError(
            f"port {port} is in use, so the sign-in can't finish; free it and try again"
        ) from None
    async with server:
        received = await answer
    if "error" in received:
        raise AuthError(f"the sign-in was refused ({received['error']})")
    if "code" not in received:
        raise AuthError("the sign-in came back without a code")
    return AuthorizationCodeResult(
        code=received["code"], state=received.get("state"), iss=received.get("iss")
    )


def _needs_sign_in(name: str) -> Callable[[str], Awaitable[None]]:
    async def refuse(_: str) -> None:
        raise AuthError(f"not signed in to {name}: sign in from Settings → MCP Servers")

    return refuse


async def _never() -> AuthorizationCodeResult:
    raise AuthError("a browser sign-in happens only from Settings → MCP Servers")


def _read(path: Path) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    """Owner-only from the first byte, replacing the file in one step."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete_on_close=False) as file:
        json.dump(data, file)
        file.close()
        Path(file.name).replace(path)
