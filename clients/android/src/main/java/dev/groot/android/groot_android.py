"""Android process entry point. It starts the same FastAPI and MCP service as Groot elsewhere."""

from __future__ import annotations

import asyncio
import os
import shutil
import threading
import urllib.error
import urllib.request
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

_ready = threading.Event()
_failure: str | None = None
_thread: threading.Thread | None = None
_base: Path | None = None
_sign_in: Any | None = None
_sign_in_callback: dict[str, str] | None = None
_sign_in_lock = threading.Lock()


def start(files_dir: str, assets: Any) -> None:
    global _thread, _base, _failure
    if _thread is not None:
        if not _ready.wait(30):
            raise RuntimeError(_failure or "Groot did not start")
        if _failure:
            raise RuntimeError(_failure)
        return
    _base = Path(files_dir)
    data = _base / "groot"
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = data / "config"
    config.mkdir(exist_ok=True)
    _copy_tree(assets, "config", config)
    servers = config / "servers.toml"
    registry = servers.read_text()
    marker = "[servers.computer]"
    if marker in registry:
        servers.write_text(registry[: registry.index(marker)])
    os.environ.update(
        {
            "GROOT_DATA_DIR": str(data),
            "GROOT_SERVERS_FILE": str(servers),
            "GROOT_HOST": "127.0.0.1",
            "GROOT_PORT": "8765",
            "GROOT_CAN_BE_MASTER": "false",
            "GROOT_TAKES_WORK": "false",
            "GROOT_NOTIFY_CHANNEL": "android",
            "GROOT_TRACE_ENABLED": "false",
            "GROOT_CODE_MODE": "false",
            "GROOT_MAKE_TOOLS": "false",
            "GROOT_GOOGLE_SOURCE": "fixture",
            "GROOT_FIXTURES_DIR": str(config / "fixtures"),
            "GROOT_DEVICE_NAME": "Android phone",
            "SSL_CERT_FILE": str(Path(__file__).parent / "certifi/cacert.pem"),
        }
    )
    _thread = threading.Thread(target=_serve, name="groot-service", daemon=True)
    _thread.start()
    if not _ready.wait(45):
        raise RuntimeError(_failure or "Groot did not start")
    if _failure:
        raise RuntimeError(_failure)


def _copy_tree(assets: Any, source: str, target: Path) -> None:
    for name in assets.list(source):
        asset = f"{source}/{name}"
        children = list(assets.list(asset))
        if children:
            child = target / name
            child.mkdir(exist_ok=True)
            _copy_tree(assets, asset, child)
        else:
            _copy_asset(assets, asset, target / name)


def _copy_asset(assets: Any, asset: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with assets.open(asset) as source, target.open("wb") as destination:
        shutil.copyfileobj(source, destination)


def _servers(settings: Any, stack: AsyncExitStack) -> Any:
    from groot.servers import (
        desk,
        memory,
        recall,
        reminders,
        rules,
        tasks,
        todos,
        toolbox,
        whiteboard,
        workspace,
    )

    creators = {
        "rules": rules.create,
        "memory": memory.create,
        "recall": recall.create,
        "reminders": reminders.create,
        "todos": todos.create,
        "tasks": tasks.create,
        "toolbox": toolbox.create,
        "workspace": workspace.create,
        "whiteboard": whiteboard.create,
        "desk": desk.create,
    }

    def create(spec: Any) -> Any:
        if spec.name not in creators:
            raise RuntimeError("No Android server for this built-in capability")
        return creators[spec.name](settings, stack)

    return create


def _serve() -> None:
    global _failure
    try:
        import uvicorn

        from groot.api.app import create_app
        from groot.config import Settings

        settings = Settings()
        stack = AsyncExitStack()
        local = _servers(settings, stack)
        app = create_app(settings, lambda configured: _open(configured, local))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=settings.host,
                port=settings.port,
                log_level="warning",
                access_log=False,
            )
        )

        async def run() -> None:
            await stack.__aenter__()
            task = asyncio.create_task(server.serve())
            ready = asyncio.Event()

            def watch_start() -> None:
                if server.started or task.done():
                    ready.set()
                else:
                    asyncio.get_running_loop().call_later(0.025, watch_start)

            watch_start()
            await ready.wait()
            if task.done() and task.exception() is not None:
                raise task.exception()
            _ready.set()
            await task
            await stack.aclose()

        asyncio.run(run())
    except BaseException as error:
        _failure = f"Groot could not start: {type(error).__name__}: {error}"
        _ready.set()


async def _open(settings: Any, local: Any) -> Any:
    from groot.bootstrap import open_services

    return open_services(settings, servers=local)


def request(method: str, path: str, body: str = "") -> str:
    if _base is None:
        raise RuntimeError("Groot has not started")
    token = (_base / "groot/api-token").read_text().strip()
    data = body.encode() if body else None
    request = urllib.request.Request(
        f"http://127.0.0.1:8765{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.read().decode() or "null"
    except urllib.error.HTTPError as error:
        raise RuntimeError(error.read().decode()[:500]) from error


def mark_delivered(reminder_id: str) -> None:
    request("POST", f"/phone/reminders/{reminder_id}/delivered", "{}")


def begin_chatgpt_sign_in() -> str:
    global _sign_in, _sign_in_callback
    from groot.config import Settings
    from groot.llm import chatgpt_auth

    settings = Settings()
    with _sign_in_lock:
        if _sign_in is None:
            _sign_in = chatgpt_auth.start_sign_in(settings.chatgpt_device_auth_path)
            _sign_in_callback = None

            def receive() -> None:
                global _sign_in_callback
                _sign_in_callback = chatgpt_auth._wait_for_callback(chatgpt_auth.REDIRECT_PORT)

            threading.Thread(target=receive, name="groot-chatgpt-sign-in", daemon=True).start()
        return _sign_in.url


def finish_chatgpt_sign_in() -> bool:
    global _sign_in, _sign_in_callback
    from groot.config import Settings
    from groot.llm import chatgpt_auth

    with _sign_in_lock:
        sign_in, callback = _sign_in, _sign_in_callback
    if sign_in is None or callback is None:
        return False
    client_id = chatgpt_auth.issued_client_id(sign_in, callback)
    response = __import__("httpx2").post(
        chatgpt_auth.TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": callback["code"],
            "code_verifier": sign_in.verifier,
            "redirect_uri": sign_in.redirect_uri,
            "resource": chatgpt_auth.RESOURCE,
        },
    )
    payload = chatgpt_auth._token_payload(response)
    chatgpt_auth.verify_id_token(
        payload.get("id_token", ""), client_id=client_id, nonce=sign_in.nonce
    )
    if chatgpt_auth.PLAN_SCOPE not in str(payload.get("scope", "")).split():
        raise RuntimeError("This ChatGPT account did not allow plan usage.")
    settings = Settings()
    data = chatgpt_auth._read(settings.chatgpt_device_auth_path) | {"client_id": client_id}
    chatgpt_auth._write(settings.chatgpt_device_auth_path, chatgpt_auth._with_tokens(data, payload))
    with _sign_in_lock:
        _sign_in, _sign_in_callback = None, None
    request("POST", "/phone/chatgpt-sign-in/complete", "{}")
    return True
