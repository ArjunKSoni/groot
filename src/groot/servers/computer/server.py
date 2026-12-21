"""The computer server: doing what the user asked on their Mac, step by step.

Each tool is one step (a click, a drag, some typing, a key, opening an app or a
site, moving a window to another display) that the macOS helper performs while
the user watches. The helper waits until the screen has answered the step (it
changed, then held still), says so when nothing changed, and answers with a
fresh screenshot of the display the task's app is on, with that app brought to
the front. The helper is the guard, in code the model cannot talk past: it
acts only during a question it sent, refuses
terminals, password managers and password fields, asks the user before a
Send/Buy/Delete-style click or a Return that sends a message, and stops at Esc.

The registry gives these tools the `local_control` level; the loop offers them
only when the client says it can act. Screens are other people's text, so the
server is marked `untrusted_content`.
"""

import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ImageContent, TextContent
from pydantic import Field

from groot.servers.computer.helper import Helper, HelperReply

TYPE_LIMIT = 2000
# A drag is one stroke: enough points for a detailed curve, held to one step.
DRAG_POINTS = 500
KEY_NAMES = (
    "return",
    "tab",
    "escape",
    "space",
    "delete",
    "forward_delete",
    "up",
    "down",
    "left",
    "right",
    "home",
    "end",
    "page_up",
    "page_down",
)
KEY_PATTERN = rf"^({'|'.join(KEY_NAMES)}|f([1-9]|1[0-2])|[a-z0-9\[\]])$"
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

type Step = list[TextContent | ImageContent]
Coordinate = Annotated[int, Field(ge=0, le=20_000)]
DisplayNumber = Annotated[int, Field(ge=1, le=16)]
# A control's visible label, as the model reads it in the screenshot.
Name = Annotated[str, Field(min_length=1, max_length=200)]
Point = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
Modifier = Literal["command", "shift", "option", "control"]


def build_server(helper: Helper) -> MCPServer:
    server = MCPServer(
        "computer",
        instructions=(
            "Doing what the user asked on their Mac. Every step returns the screen "
            "afterwards; coordinates are pixels in the latest screenshot."
        ),
    )

    async def step(command: dict[str, Any]) -> Step:
        return as_content(await helper.send(command))

    @server.tool()
    async def screenshot(display: DisplayNumber | None = None) -> Step:
        """See the display the app you work in is on. Start a task with this unless
        opening an app or a site is enough to begin. With several displays, `display`
        (1 is the main one) sees another; clicking there works in that display's pixels."""
        command: dict[str, Any] = {"action": "screenshot"}
        if display is not None:
            command["display"] = display
        return await step(command)

    @server.tool()
    async def click(
        x: Coordinate,
        y: Coordinate,
        button: Literal["left", "right"] = "left",
        clicks: Annotated[int, Field(ge=1, le=3)] = 1,
        element: Name | None = None,
    ) -> Step:
        """Click at (x, y), in pixels of the latest screenshot. `clicks` 2 double-clicks.
        For a labelled button, link, tab or field, also give its visible label as
        `element` (such as "Reply"): the click lands exactly on the control so named
        nearest (x, y). Leave it out for an unlabelled icon or a spot in a picture.

        A click on a button such as Send, Buy, Pay, Delete or Post first asks the
        user; if they say no, the click does not happen.
        """
        command: dict[str, Any] = {
            "action": "click",
            "x": x,
            "y": y,
            "button": button,
            "clicks": clicks,
        }
        if element is not None:
            command["element"] = clean_typed(element)
        return await step(command)

    @server.tool()
    async def type_text(
        text: Annotated[str, Field(min_length=1, max_length=TYPE_LIMIT)],
        field: Name | None = None,
    ) -> Step:
        """Type `text` in the target app as one line. Click the field first, or name it
        in `field` (its label or placeholder, such as "To" or "Search") and Groot
        clicks into it. It never presses Return: use press_key for that."""
        command: dict[str, Any] = {"action": "type", "text": clean_typed(text)}
        if field is not None:
            command["field"] = clean_typed(field)
        return await step(command)

    @server.tool()
    async def press_key(
        key: Annotated[str, Field(pattern=KEY_PATTERN)],
        modifiers: Annotated[list[Modifier], Field(max_length=4)] | None = None,
    ) -> Step:
        """Press one key in the task app, with modifiers held: "return", "tab", "escape", "space",
        "delete", arrows ("up"...), "home", "end", "page_up", "page_down", "f1"-"f12",
        or a letter, digit, "[" or "]" (with "command" for shortcuts like command+l).

        Return in a messaging or mail app, which sends, first asks the user.
        """
        return await step({"action": "key", "key": key, "modifiers": sorted(set(modifiers or []))})

    @server.tool()
    async def scroll(
        direction: Literal["up", "down", "left", "right"],
        amount: Annotated[int, Field(ge=1, le=25)] = 5,
        x: Coordinate | None = None,
        y: Coordinate | None = None,
    ) -> Step:
        """Scroll the content under (x, y) by `amount` lines. Without x and y, scroll
        the middle of the task app's front window: no screenshot needed first."""
        if (x is None) != (y is None):
            raise ToolError("give both x and y, or neither")
        command: dict[str, Any] = {"action": "scroll", "direction": direction, "amount": amount}
        if x is not None:
            command |= {"x": x, "y": y}
        return await step(command)

    @server.tool()
    async def drag(
        points: Annotated[list[Point], Field(min_length=2, max_length=DRAG_POINTS)],
        button: Literal["left", "right"] = "left",
        duration: Annotated[float, Field(ge=0.1, le=10)] = 0.5,
        modifiers: Annotated[list[Modifier], Field(max_length=4)] | None = None,
    ) -> Step:
        """Press at the first point, move through the others, release at the last:
        within one window, draw a stroke, move or resize an object, or select
        an area. `points` are [x, y] pixels in the latest screenshot; for a curve,
        give a point every few pixels along it. Hold "shift" for straight lines or
        to keep proportions. The button is always released by the end of the step.

        A drag that starts or ends on a button such as Delete or Trash first asks
        the user.
        """
        return await step(
            {
                "action": "drag",
                "points": points,
                "button": button,
                "duration": duration,
                "modifiers": sorted(set(modifiers or [])),
            }
        )

    @server.tool()
    async def open_app(name: Annotated[str, Field(min_length=1, max_length=100)]) -> Step:
        """Open an app by name and bring it to the front, such as "Google Chrome" or "Notes"."""
        return await step({"action": "open_app", "name": name.strip()})

    @server.tool()
    async def open_url(
        url: Annotated[str, Field(min_length=1, max_length=2000)],
        app: Annotated[str, Field(max_length=100)] | None = None,
    ) -> Step:
        """Open an http or https address, in `app` (such as "Google Chrome") or the
        default browser. Faster than typing it: for a search, open the site's own
        search address, such as https://www.youtube.com/results?search_query=..."""
        return await step({"action": "open_url", "url": checked_url(url), "app": app})

    @server.tool()
    async def move_window(display: DisplayNumber | Literal["next"]) -> Step:
        """Move the task app's front window to another display: its number (1 is the
        main one) or "next". It is centred there and shrunk to fit."""
        return await step({"action": "move_window", "display": display})

    @server.tool()
    async def wait(seconds: Annotated[float, Field(ge=0.5, le=10)] = 2) -> Step:
        """Wait for a page or app to finish loading, then see the screen."""
        return await step({"action": "wait", "seconds": seconds})

    @server.tool()
    async def confirm(action: Annotated[str, Field(min_length=1, max_length=300)]) -> str:
        """Ask the user before anything that sends, posts, submits, buys, books,
        deletes or shares. `action` says exactly what will happen, such as
        "Send the message 'On my way' to Ariel in WhatsApp". Stop if they say no."""
        reply = await helper.send({"action": "confirm", "text": " ".join(action.split())})
        return reply.note

    return server


def as_content(reply: HelperReply) -> Step:
    if reply.screen is None:
        return [TextContent(type="text", text=reply.note or "Done.")]
    screen = reply.screen
    where = (
        f", display {screen.display} of {screen.displays} ({screen.display_name})"
        if screen.displays > 1
        else ""
    )
    about = (
        f"Screen: {screen.width}x{screen.height} pixels{where}. "
        f"Front app: {screen.app or 'unknown'}."
    )
    return [
        TextContent(type="text", text=f"{reply.note} {about}".strip()),
        ImageContent(type="image", data=screen.image_base64, mime_type="image/jpeg"),
    ]


def clean_typed(text: str) -> str:
    """One line of text: line breaks become spaces, other control characters go."""
    clean = _CONTROL.sub("", re.sub(r"[\r\n\t]+", " ", text)).strip()
    if not clean:
        raise ToolError("text must not be empty")
    return clean


def checked_url(url: str) -> str:
    """Only web addresses: no files, scripts or other apps' schemes."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ToolError("only http and https addresses can be opened")
    return parts.geturl()
