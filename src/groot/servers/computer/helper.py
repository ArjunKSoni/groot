"""The link to the macOS helper, which does every step on the user's Mac.

The helper listens on loopback only and writes its port and a fresh token to
`helper.json` in the data directory (readable only by the user) each time it
starts. It acts only while it is waiting for an answer to a question it sent,
and refuses everything after the user presses Esc.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx2
from mcp.server.mcpserver.exceptions import ToolError

NOT_RUNNING = "The Groot helper isn't running on this Mac, so Groot can't control it."
# Long enough for the user to answer a confirmation the helper is showing.
TIMEOUT_SECONDS = 120.0


@dataclass(frozen=True)
class Screenshot:
    """The display the task's app is on, as a JPEG, in the pixels the model clicks in."""

    image_base64: str
    width: int
    height: int
    app: str
    # Which display this is, of how many: 1 is the main display.
    display: int = 1
    displays: int = 1
    display_name: str = ""


@dataclass(frozen=True)
class HelperReply:
    note: str
    screen: Screenshot | None = None


class Helper(Protocol):
    async def send(self, command: dict[str, Any]) -> HelperReply:
        """Run one step on the Mac. Raises ToolError with the helper's reason if refused."""
        ...


class HttpHelper:
    def __init__(self, link_path: Path, *, transport: httpx2.AsyncBaseTransport | None = None):
        self._link_path = link_path
        self._transport = transport

    async def send(self, command: dict[str, Any]) -> HelperReply:
        # Read per call: the helper writes a new port and token each launch.
        try:
            link = json.loads(self._link_path.read_text())
            url = f"http://127.0.0.1:{int(link['port'])}/control"
            token = str(link["token"])
        except (OSError, ValueError, KeyError, TypeError):
            raise ToolError(NOT_RUNNING) from None
        try:
            async with httpx2.AsyncClient(
                timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as http:
                response = await http.post(
                    url, json=command, headers={"Authorization": f"Bearer {token}"}
                )
            body: dict[str, Any] = response.json()
        except httpx2.ConnectError:
            raise ToolError(NOT_RUNNING) from None
        except (httpx2.HTTPError, ValueError) as exc:
            raise ToolError(f"The Groot helper did not answer: {type(exc).__name__}") from None
        if not body.get("ok"):
            raise ToolError(str(body.get("error") or "The Groot helper refused that step."))
        return parse_reply(body)


def parse_reply(body: dict[str, Any]) -> HelperReply:
    screen = body.get("screen")
    if not isinstance(screen, dict):
        return HelperReply(note=str(body.get("note", "")))
    return HelperReply(
        note=str(body.get("note", "")),
        screen=Screenshot(
            image_base64=str(screen["image_base64"]),
            width=int(screen["width"]),
            height=int(screen["height"]),
            app=str(screen.get("app", "")),
            display=int(screen.get("display", 1)),
            displays=int(screen.get("displays", 1)),
            display_name=str(screen.get("display_name", "")),
        ),
    )
