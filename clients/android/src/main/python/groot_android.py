"""Android process entry point. It starts the same FastAPI and MCP service as Groot elsewhere."""

from __future__ import annotations

import asyncio
import os
import threading
import traceback
import urllib.error
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from groot.errors import ConfigError, GrootError

_ready = threading.Event()
_failure: str | None = None
_thread: threading.Thread | None = None
_base: Path | None = None
_sign_in: Any | None = None
_sign_in_callback: dict[str, str] | None = None
_sign_in_lock = threading.Lock()


def start(files_dir: str, timezone: str) -> None:
    global _thread, _base, _failure
    if _thread is not None and _thread.is_alive():
        if not _ready.wait(30):
            raise GrootError(_failure or "Groot did not start")
        if _failure:
            raise GrootError(_failure)
        return
    _ready.clear()
    _failure = None
    _base = Path(files_dir)
    data = _base / "groot"
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = data / "config"
    config.mkdir(exist_ok=True)
    servers = config / "servers.toml"
    registry = servers.read_text()
    marker = "[servers.computer]"
    if marker in registry:
        servers.write_text(registry[: registry.index(marker)])
    os.environ.update(
        {
            "GROOT_DATA_DIR": str(data),
            "GROOT_TIMEZONE": timezone,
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
        raise GrootError(_failure or "Groot did not start")
    if _failure:
        raise GrootError(_failure)


def _servers(settings: Any, stack: ExitStack) -> Any:
    from groot.servers.desk.__main__ import create as desk
    from groot.servers.memory.__main__ import create as memory
    from groot.servers.recall.__main__ import create as recall
    from groot.servers.reminders.__main__ import create as reminders
    from groot.servers.rules.__main__ import create as rules
    from groot.servers.tasks.__main__ import create as tasks
    from groot.servers.todos.__main__ import create as todos
    from groot.servers.toolbox.__main__ import create as toolbox
    from groot.servers.whiteboard.__main__ import create as whiteboard
    from groot.servers.workspace.__main__ import create as workspace

    creators = {
        "rules": rules,
        "memory": memory,
        "recall": recall,
        "reminders": reminders,
        "todos": todos,
        "tasks": tasks,
        "toolbox": toolbox,
        "workspace": workspace,
        "whiteboard": whiteboard,
        "desk": desk,
    }

    def create(spec: Any) -> Any:
        if spec.name not in creators:
            raise ConfigError("No Android server for this built-in capability")
        return creators[spec.name](settings, stack)

    return create


def _serve() -> None:
    global _failure
    try:
        import uvicorn

        from groot.api.app import create_app
        from groot.api.auth import create_token
        from groot.bootstrap import open_services
        from groot.config import Settings

        settings = Settings()
        if not settings.api_token_path.exists():
            create_token(settings.api_token_path)

        with ExitStack() as stack:
            local = _servers(settings, stack)
            app = create_app(settings, lambda configured: open_services(configured, servers=local))
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host=settings.host,
                    port=settings.port,
                    log_level="warning",
                    access_log=False,
                    ws="none",
                    lifespan="on",
                )
            )

            async def run() -> None:
                task = asyncio.create_task(server.serve())
                while not server.started and not task.done():
                    await asyncio.sleep(0.025)
                if server.started:
                    _ready.set()
                await task
                raise ConfigError("Groot service stopped")

            asyncio.run(run())
    except BaseException as error:
        frames = traceback.extract_tb(error.__traceback__)
        location = " ".join(f"{Path(f.filename).name}:{f.lineno}" for f in frames[-6:])
        name = error.name if isinstance(error, ImportError) else ""
        print(f"Groot startup failed {type(error).__name__} {name} {location}")
        _failure = "Groot could not start"
        _ready.set()


def request(method: str, path: str, body: str = "") -> str:
    if _base is None or _failure or not _ready.is_set():
        raise GrootError("Groot has not started")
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
        raise GrootError(error.read().decode()[:500]) from error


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
        raise GrootError("This ChatGPT account did not allow plan usage.")
    settings = Settings()
    data = chatgpt_auth._read(settings.chatgpt_device_auth_path) | {"client_id": client_id}
    chatgpt_auth._write(settings.chatgpt_device_auth_path, chatgpt_auth._with_tokens(data, payload))
    with _sign_in_lock:
        _sign_in, _sign_in_callback = None, None
    request("POST", "/phone/chatgpt-sign-in/complete", "{}")
    return True
