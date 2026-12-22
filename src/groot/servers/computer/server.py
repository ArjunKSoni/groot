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

`do_steps` runs several steps in one call, looking at the screen only after
the last (or the first that fails): one model round instead of one per step.
Annotations are drawn on a click-through overlay that is never in a
screenshot and never sends input to an app.

The registry gives these tools the `local_control` level; the loop offers them
only when the client says it can act. Screens are other people's text, so the
server is marked `untrusted_content`.
"""

import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ImageContent, TextContent
from pydantic import BaseModel, ConfigDict, Field

from groot.domain.timing import HELPER, HELPER_STAGES
from groot.servers.computer.helper import Helper, HelperReply

TYPE_LIMIT = 2000
# A drag is one stroke: enough points for a detailed curve, held to one step.
DRAG_POINTS = 500
# Steps in one do_steps call: enough for "click, type, press return" and the
# like, few enough that the model looks again before going far.
BATCH_STEPS = 12
ANNOTATION_POINTS = 500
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
_PUNCTUATION = r"\[\],./;'\-=`\\"
KEY_PATTERN = rf"^({'|'.join(KEY_NAMES)}|f([1-9]|1[0-2])|[a-z0-9{_PUNCTUATION}])$"
# hold_key also takes a modifier on its own (hold shift while clicking).
HOLD_PATTERN = KEY_PATTERN.replace("^(", "^(command|shift|option|control|", 1)
COLOR_PATTERN = r"^(red|green|blue|yellow|orange|purple|white|black|#[0-9a-fA-F]{6})$"
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

Coordinate = Annotated[int, Field(ge=0, le=20_000)]
Size = Annotated[int, Field(ge=1, le=20_000)]
DisplayNumber = Annotated[int, Field(ge=1, le=16)]
# A control's visible label, as the model reads it in the screenshot.
Name = Annotated[str, Field(min_length=1, max_length=200)]
Point = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
Modifier = Literal["command", "shift", "option", "control"]
Modifiers = Annotated[list[Modifier], Field(max_length=4)]
Button = Literal["left", "right", "middle"]
Key = Annotated[str, Field(pattern=KEY_PATTERN)]
HeldKey = Annotated[str, Field(pattern=HOLD_PATTERN)]
Color = Annotated[str, Field(pattern=COLOR_PATTERN)]
AnnotationId = Annotated[str, Field(pattern=r"^a\d{1,4}$")]
TypedText = Annotated[str, Field(min_length=1, max_length=TYPE_LIMIT)]


class _Step(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClickStep(_Step):
    action: Literal["click"]
    x: Coordinate
    y: Coordinate
    button: Button = "left"
    clicks: Annotated[int, Field(ge=1, le=3)] = 1
    element: Name | None = None
    modifiers: Modifiers | None = None


class MoveStep(_Step):
    action: Literal["move_pointer"]
    x: Coordinate
    y: Coordinate


class TypeStep(_Step):
    action: Literal["type_text"]
    text: TypedText
    field: Name | None = None


class KeyStep(_Step):
    action: Literal["press_key"]
    key: Key
    modifiers: Modifiers | None = None


class ScrollStep(_Step):
    action: Literal["scroll"]
    direction: Literal["up", "down", "left", "right"]
    amount: Annotated[int, Field(ge=1, le=25)] = 5
    x: Coordinate | None = None
    y: Coordinate | None = None


class HoldKeyStep(_Step):
    action: Literal["hold_key"]
    key: HeldKey


class ReleaseKeyStep(_Step):
    action: Literal["release_key"]
    key: HeldKey


class MouseDownStep(_Step):
    action: Literal["mouse_down"]
    x: Coordinate
    y: Coordinate
    button: Button = "left"


class MouseUpStep(_Step):
    action: Literal["mouse_up"]
    x: Coordinate | None = None
    y: Coordinate | None = None
    button: Button = "left"


class WaitStep(_Step):
    action: Literal["wait"]
    seconds: Annotated[float, Field(ge=0.1, le=10)] = 1


type BatchStep = Annotated[
    ClickStep
    | MoveStep
    | TypeStep
    | KeyStep
    | ScrollStep
    | HoldKeyStep
    | ReleaseKeyStep
    | MouseDownStep
    | MouseUpStep
    | WaitStep,
    Field(discriminator="action"),
]


def build_server(helper: Helper) -> MCPServer:
    server = MCPServer(
        "computer",
        instructions=(
            "Doing what the user asked on their Mac. Every step returns the screen "
            "afterwards; coordinates are pixels in the latest screenshot."
        ),
    )

    async def step(command: dict[str, Any]) -> CallToolResult:
        return as_result(await helper.send(command))

    async def note(command: dict[str, Any]) -> CallToolResult:
        """A step that needs no screenshot back: the overlay, focus, the window list."""
        return as_result(await helper.send(command | {"observe": False}))

    @server.tool()
    async def screenshot(display: DisplayNumber | None = None) -> CallToolResult:
        """See the display the app you work in is on. Start a task with this unless
        opening an app or a site is enough to begin. With several displays, `display`
        (1 is the main one) sees another; clicking there works in that display's pixels."""
        command: dict[str, Any] = {"action": "screenshot"}
        if display is not None:
            command["display"] = display
        return await step(command)

    @server.tool()
    async def zoom(x: Coordinate, y: Coordinate, width: Size, height: Size) -> CallToolResult:
        """See the region at (x, y), `width` by `height` pixels of the latest
        screenshot, at the screen's full resolution: for small text, icons or a
        precise spot. Until the next screenshot, coordinates are pixels of this
        zoomed image."""
        return await step({"action": "zoom", "x": x, "y": y, "width": width, "height": height})

    @server.tool()
    async def click(
        x: Coordinate,
        y: Coordinate,
        button: Button = "left",
        clicks: Annotated[int, Field(ge=1, le=3)] = 1,
        element: Name | None = None,
        modifiers: Modifiers | None = None,
    ) -> CallToolResult:
        """Click at (x, y), in pixels of the latest screenshot. `clicks` 2 double-clicks,
        3 triple-clicks. `modifiers` are held during the click (command-click to open
        in a new tab, shift-click to extend a selection).
        For a labelled button, link, tab or field, also give its visible label as
        `element` (such as "Reply"): the click lands exactly on the control so named
        nearest (x, y). Leave it out for an unlabelled icon or a spot in a picture.

        A click on a button such as Send, Buy, Pay, Delete or Post first asks the
        user; if they say no, the click does not happen.
        """
        return await step(
            click_command(
                ClickStep(
                    action="click",
                    x=x,
                    y=y,
                    button=button,
                    clicks=clicks,
                    element=element,
                    modifiers=modifiers,
                )
            )
        )

    @server.tool()
    async def move_pointer(x: Coordinate, y: Coordinate) -> CallToolResult:
        """Hover Groot's pointer at (x, y) to show a tooltip or open a hover menu.
        While a button is held (mouse_down), this drags. The user's own pointer
        never moves."""
        return await step({"action": "move", "x": x, "y": y})

    @server.tool()
    async def mouse_down(
        x: Coordinate, y: Coordinate, button: Button = "left", modifiers: Modifiers | None = None
    ) -> CallToolResult:
        """Press and hold a mouse button at (x, y). Move with move_pointer, then let
        go with mouse_up. Prefer drag for one continuous stroke."""
        return await step(
            {
                "action": "mouse_down",
                "x": x,
                "y": y,
                "button": button,
                "modifiers": sorted(set(modifiers or [])),
            }
        )

    @server.tool()
    async def mouse_up(
        x: Coordinate | None = None, y: Coordinate | None = None, button: Button = "left"
    ) -> CallToolResult:
        """Release the held mouse button, at (x, y) or where it is now."""
        command: dict[str, Any] = {"action": "mouse_up", "button": button}
        if (x is None) != (y is None):
            raise ToolError("give both x and y, or neither")
        if x is not None:
            command |= {"x": x, "y": y}
        return await step(command)

    @server.tool()
    async def type_text(text: TypedText, field: Name | None = None) -> CallToolResult:
        """Type `text` exactly, in the target app, as one line. Click the field first,
        or name it in `field` (its label or placeholder, such as "To" or "Search") and
        Groot clicks into it. It never presses Return: use press_key for that. The
        note says what the field holds afterwards: check it before submitting."""
        return await step(type_command(TypeStep(action="type_text", text=text, field=field)))

    @server.tool()
    async def press_key(key: Key, modifiers: Modifiers | None = None) -> CallToolResult:
        """Press one key in the task app, with modifiers held: "return", "tab", "escape", "space",
        "delete", arrows ("up"...), "home", "end", "page_up", "page_down", "f1"-"f12",
        or a letter, digit or one of [ ] , . / ; ' - = ` \\ (with "command" for
        shortcuts like command+l).

        Return in a messaging or mail app, which sends, first asks the user, as
        does quitting an app or deleting files in Finder.
        """
        return await step({"action": "key", "key": key, "modifiers": sorted(set(modifiers or []))})

    @server.tool()
    async def hold_key(key: HeldKey) -> CallToolResult:
        """Press and hold a key or a modifier ("shift", "command", "option",
        "control") until release_key. Held modifiers apply to later clicks and keys."""
        return await step({"action": "key_down", "key": key})

    @server.tool()
    async def release_key(key: HeldKey) -> CallToolResult:
        """Let go of a key hold_key is holding."""
        return await step({"action": "key_up", "key": key})

    @server.tool()
    async def interrupt() -> dict[str, bool]:
        """Internal: the user stopped the task. The helper ends the step it is
        doing (a wait, a batch, a countdown), lets go of anything held and takes
        no further step for this question."""
        await helper.send({"action": "interrupt", "observe": False})
        return {"interrupted": True}

    @server.tool()
    async def release_all() -> CallToolResult:
        """Let go of every key and mouse button Groot is holding. Use it whenever
        something went wrong while holding, before trying again."""
        return await note({"action": "release_all"})

    @server.tool()
    async def scroll(
        direction: Literal["up", "down", "left", "right"],
        amount: Annotated[int, Field(ge=1, le=25)] = 5,
        x: Coordinate | None = None,
        y: Coordinate | None = None,
    ) -> CallToolResult:
        """Scroll the content under (x, y) by `amount` lines. Without x and y, scroll
        the middle of the task app's front window: no screenshot needed first."""
        return await step(
            scroll_command(
                ScrollStep(action="scroll", direction=direction, amount=amount, x=x, y=y)
            )
        )

    @server.tool()
    async def drag(
        points: Annotated[list[Point], Field(min_length=2, max_length=DRAG_POINTS)],
        button: Button = "left",
        duration: Annotated[float, Field(ge=0.1, le=10)] = 0.5,
        modifiers: Modifiers | None = None,
    ) -> CallToolResult:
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
    async def do_steps(
        steps: Annotated[list[BatchStep], Field(min_length=1, max_length=BATCH_STEPS)],
    ) -> CallToolResult:
        """Several steps in a row, seeing the screen only once, after the last: for
        steps that don't need a look in between, such as clicking a field, typing
        and pressing return. Each step is an object with "action" (click,
        move_pointer, type_text, press_key, scroll, hold_key, release_key,
        mouse_down, mouse_up, wait) and that tool's arguments. It stops at the
        first step that fails and shows the screen then. Every step goes through
        the same checks as on its own."""
        notes: list[str] = []
        timings: dict[str, int] = {}
        reply: HelperReply | None = None
        for number, batch_step in enumerate(steps, start=1):
            last = number == len(steps)
            command = batch_command(batch_step) | ({} if last else {"observe": False})
            try:
                reply = await helper.send(command)
            except ToolError as exc:
                seen = await helper.send({"action": "screenshot"})
                _add(timings, seen.timings)
                done = f"Steps 1-{number - 1} worked. " if number > 1 else ""
                return as_result(
                    HelperReply(
                        note=f"{done}Step {number} ({batch_step.action}) failed: {exc}",
                        screen=seen.screen,
                        timings=timings,
                    ),
                    is_error=True,
                )
            _add(timings, reply.timings)
            notes.append(f"{number}. {reply.note or 'Done.'}")
        if reply is None:
            raise ToolError("give at least one step")
        return as_result(HelperReply(" ".join(notes), reply.screen, timings))

    @server.tool()
    async def open_app(name: Annotated[str, Field(min_length=1, max_length=100)]) -> CallToolResult:
        """Open an app by name and bring it to the front, such as "Google Chrome" or "Notes"."""
        return await step({"action": "open_app", "name": name.strip()})

    @server.tool()
    async def open_url(
        url: Annotated[str, Field(min_length=1, max_length=2000)],
        app: Annotated[str, Field(max_length=100)] | None = None,
    ) -> CallToolResult:
        """Open an http or https address, in `app` (such as "Google Chrome") or the
        default browser. Faster than typing it: for a search, open the site's own
        search address, such as https://www.youtube.com/results?search_query=..."""
        return await step({"action": "open_url", "url": checked_url(url), "app": app})

    @server.tool()
    async def move_window(display: DisplayNumber | Literal["next"]) -> CallToolResult:
        """Move the task app's front window to another display: its number (1 is the
        main one) or "next". It is centred there and shrunk to fit."""
        return await step({"action": "move_window", "display": display})

    @server.tool()
    async def list_windows() -> CallToolResult:
        """The windows open on every display and desktop (Spaces), numbered, with
        their app, title and where they are. No screenshot."""
        return await note({"action": "windows"})

    @server.tool()
    async def focus_window(
        app: Annotated[str, Field(min_length=1, max_length=100)],
        title: Annotated[str, Field(min_length=1, max_length=200)] | None = None,
    ) -> CallToolResult:
        """Bring an app's window to the front, switching desktop if it is on another
        one: the window whose title contains `title`, or its main window. It then
        becomes the app you work in."""
        command: dict[str, Any] = {"action": "focus_window", "app": app.strip()}
        if title is not None:
            command["title"] = clean_typed(title)
        return await step(command)

    @server.tool()
    async def read_focus() -> CallToolResult:
        """Which app, window and field has the keyboard, with the field's label, its
        contents and the selected text (never a password field's). No screenshot:
        use it to check focus and selection before typing or a shortcut."""
        return await note({"action": "focus"})

    @server.tool()
    async def wait(seconds: Annotated[float, Field(ge=0.5, le=60)] = 2) -> CallToolResult:
        """Wait this long, then see the screen: for a timed step the user asked for,
        or a page that is visibly still loading. Esc or "stop" ends it at once."""
        return await step({"action": "wait", "seconds": seconds})

    @server.tool()
    async def wait_for(
        element: Name, seconds: Annotated[float, Field(ge=0.5, le=30)] = 10
    ) -> CallToolResult:
        """Wait until a control labelled `element` appears in the task app's window
        (up to `seconds`), then see the screen. Quicker and surer than a fixed wait."""
        return await step(
            {"action": "wait_for", "element": clean_typed(element), "seconds": seconds}
        )

    @server.tool()
    async def annotate(
        shape: Literal["arrow", "line", "rect", "ellipse", "pen", "marker", "text", "label"],
        points: Annotated[list[Point], Field(min_length=1, max_length=ANNOTATION_POINTS)],
        text: Annotated[str, Field(min_length=1, max_length=200)] | None = None,
        color: Color = "red",
        background: Color | None = None,
        width: Annotated[int, Field(ge=1, le=20)] | None = None,
        keep: bool = False,
        seconds: Annotated[int, Field(ge=1, le=600)] | None = None,
    ) -> CallToolResult:
        """Draw on the screen for the user, over everything, in pixels of the latest
        screenshot: "arrow" and "line" from the first point to the second, "rect"
        and "ellipse" between two corners, "pen" and "marker" (a translucent
        highlighter) through all the points, "text" at a point, "label" (text on a
        `background` with a pointer) at a point. Returns its id. It is gone when
        the answer ends unless `keep`, then after `seconds` (default 120). Never in
        a screenshot, and it sends nothing to any app."""
        if shape in ("text", "label") and not text:
            raise ToolError("text and label need `text`")
        needed = 1 if shape in ("text", "label") else 2
        if len(points) < needed:
            raise ToolError(f"{shape} needs at least {needed} point(s)")
        command: dict[str, Any] = {
            "action": "annotate",
            "op": "draw",
            "shape": shape,
            "points": points,
            "color": color,
            "keep": keep,
        }
        optional = {"background": background, "width": width, "seconds": seconds}
        command |= {k: v for k, v in optional.items() if v is not None}
        if text is not None:
            command["text"] = clean_typed(text)
        return await note(command)

    @server.tool()
    async def edit_annotations(
        op: Literal["select", "move", "resize", "copy", "paste", "erase", "clear", "list"],
        ids: Annotated[list[AnnotationId], Field(max_length=100)] | None = None,
        dx: Annotated[int, Field(ge=-20_000, le=20_000)] | None = None,
        dy: Annotated[int, Field(ge=-20_000, le=20_000)] | None = None,
        scale: Annotated[float, Field(ge=0.1, le=10)] | None = None,
    ) -> CallToolResult:
        """Change what annotate drew: "select" highlights `ids`, "move" shifts them by
        (dx, dy) pixels, "resize" scales them by `scale` about their centres, "copy"
        then "paste" duplicates them (offset by dx, dy), "erase" removes them,
        "clear" removes all, "list" says what is drawn. Erase ones that no longer apply."""
        if op in ("select", "move", "resize", "copy", "erase") and not ids:
            raise ToolError(f"{op} needs `ids`")
        if op == "move" and (dx is None or dy is None):
            raise ToolError("move needs dx and dy")
        if op == "resize" and scale is None:
            raise ToolError("resize needs scale")
        optional = {"ids": ids, "dx": dx, "dy": dy, "scale": scale}
        return await note(
            {"action": "annotate", "op": op} | {k: v for k, v in optional.items() if v is not None}
        )

    @server.tool()
    async def review(
        action: Annotated[str, Field(min_length=1, max_length=300)],
        seconds: Annotated[int, Field(ge=1, le=30)] = 5,
    ) -> str:
        """Show the user what you are about to do with a countdown of `seconds`,
        when they asked to see it first or to have time to stop you. `action` is a
        verb phrase, read as "In 5 seconds I'll <action>" ("rename the file to
        Q3 budget"). If they stop it, don't do it. It never replaces confirm for
        sending, buying or deleting."""
        reply = await helper.send(
            {"action": "review", "text": " ".join(action.split()), "seconds": seconds}
        )
        return reply.note

    @server.tool()
    async def confirm(action: Annotated[str, Field(min_length=1, max_length=300)]) -> str:
        """Ask the user before anything that sends, posts, submits, buys, books,
        deletes or shares. `action` says exactly what will happen, such as
        "Send the message 'On my way' to Ariel in WhatsApp". Stop if they say no."""
        reply = await helper.send({"action": "confirm", "text": " ".join(action.split())})
        return reply.note

    return server


def click_command(step: ClickStep) -> dict[str, Any]:
    command: dict[str, Any] = {
        "action": "click",
        "x": step.x,
        "y": step.y,
        "button": step.button,
        "clicks": step.clicks,
    }
    if step.element is not None:
        command["element"] = clean_typed(step.element)
    if step.modifiers:
        command["modifiers"] = sorted(set(step.modifiers))
    return command


def type_command(step: TypeStep) -> dict[str, Any]:
    command: dict[str, Any] = {"action": "type", "text": clean_typed(step.text)}
    if step.field is not None:
        command["field"] = clean_typed(step.field)
    return command


def scroll_command(step: ScrollStep) -> dict[str, Any]:
    if (step.x is None) != (step.y is None):
        raise ToolError("give both x and y, or neither")
    command: dict[str, Any] = {
        "action": "scroll",
        "direction": step.direction,
        "amount": step.amount,
    }
    if step.x is not None:
        command |= {"x": step.x, "y": step.y}
    return command


def batch_command(step: BatchStep) -> dict[str, Any]:
    """The helper command for one step of do_steps: the same as the step's own tool sends."""
    match step:
        case ClickStep():
            return click_command(step)
        case TypeStep():
            return type_command(step)
        case ScrollStep():
            return scroll_command(step)
        case MoveStep():
            return {"action": "move", "x": step.x, "y": step.y}
        case KeyStep():
            return {
                "action": "key",
                "key": step.key,
                "modifiers": sorted(set(step.modifiers or [])),
            }
        case HoldKeyStep():
            return {"action": "key_down", "key": step.key}
        case ReleaseKeyStep():
            return {"action": "key_up", "key": step.key}
        case MouseDownStep():
            return {"action": "mouse_down", "x": step.x, "y": step.y, "button": step.button}
        case MouseUpStep():
            command: dict[str, Any] = {"action": "mouse_up", "button": step.button}
            if (step.x is None) != (step.y is None):
                raise ToolError("give both x and y, or neither")
            if step.x is not None:
                command |= {"x": step.x, "y": step.y}
            return command
        case WaitStep():
            return {"action": "wait", "seconds": step.seconds}


def _add(total: dict[str, int], more: dict[str, int]) -> None:
    for name, ms in more.items():
        total[name] = total.get(name, 0) + ms


def as_result(reply: HelperReply, *, is_error: bool = False) -> CallToolResult:
    """The step's note and screen for the model, and the helper's timings for
    `groot perf` in the structured part, which the model never sees."""
    timings = {HELPER + name: ms for name, ms in reply.timings.items() if name in HELPER_STAGES}
    return CallToolResult(
        content=list(as_content(reply)),
        structured_content={"timings": timings},
        is_error=is_error,
    )


def as_content(reply: HelperReply) -> list[TextContent | ImageContent]:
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
    if (region := screen.region) is not None:
        about = (
            f"Zoomed {region.zoom:g}x into ({region.x}, {region.y}) {region.width}x"
            f"{region.height} of the last screenshot: {screen.width}x{screen.height} pixels; "
            "click in these pixels until the next screenshot. "
            f"Front app: {screen.app or 'unknown'}."
        )
    if (pointer := screen.pointer) is not None:
        about += (
            f" The user's pointer is at ({pointer.x}, {pointer.y})."
            if pointer.inside
            else f" The user's pointer is outside this view, beyond ({pointer.x}, {pointer.y})."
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
