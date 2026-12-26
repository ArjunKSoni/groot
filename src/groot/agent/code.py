"""Code mode: tools the model finds and calls from code it writes, in a sandbox.

Listing every tool of a big server (GitHub, Jira) in each request makes every
answer slower, a click on the Mac included, and what a tool returns goes
through the model even when it only counts it. So the tools of the servers the
user added are named in the instructions with one line each instead, and
the model calls them from Python with `run_code`: several in one turn, keeping
only what answers the question. This is Cloudflare's Code Mode
(https://blog.cloudflare.com/code-mode/) over the same registry and hub.

It adds no power. Every call the code makes is handed to the agent loop
(`Call`), which puts it through what the model's own calls go through: the
permission level, the user's yes, untrusted content, the trace. Steps on the
Mac and typing for the user can't be called from code: each of those is a turn
of its own, or a `do_steps`, with the helper watching.

Groot's own tools stay listed as they were. Taking them out was measured: it
gains little or nothing (docs/code-mode.md), and a tool that must be looked up
first costs a turn.
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field

from groot.agent.signatures import arguments_in_order, fields_of, shape, signature
from groot.agent.values import encodable, from_json, to_json, to_text
from groot.domain.permissions import Decision, PermissionLevel, RunState, decide
from groot.domain.text import truncate
from groot.errors import ToolError
from groot.llm.base import ToolOutcome, ToolSpec
from groot.tools.hub import ADDED_RESULT_LIMIT, SEPARATOR, RegisteredTool, ToolHub
from groot.tools.sandbox import Sandbox

RUN_CODE = "run_code"
FIND_TOOLS = "find_tools"
CODE_LIMIT = 12_000
# Tool calls one run may make: enough to page through a long list.
CALLS = 60
# What one of them may be given, in characters.
ARGUMENT_CHARS = 100_000
# How much of a traceback comes back: a message can hold a whole result.
ERROR_CHARS = 4_000
# Definitions of added servers smaller than this, in characters, are listed like
# any other: too few to slow anything, and quicker to call.
LISTED_CHARS = 8_000
# How much of the instructions the signatures may take, then the bare names.
SIGNATURE_CHARS = 16_000
NAME_CHARS = 8_000
SUMMARY_CHARS = 100
FOUND = 6

# Done one at a time with the helper watching, never from code.
_HANDS_ON = frozenset({PermissionLevel.LOCAL_CONTROL, PermissionLevel.LOCAL_INPUT})

RUN_CODE_SPEC = ToolSpec(
    name=RUN_CODE,
    description=(
        "Run Python that calls tools, and get back the value of its last expression "
        "(and anything printed). The only way to call the tools listed under "
        "<code_tools>; the other tools, except computer and desk, can be called in it "
        "too. Every tool is an async function taking keyword arguments: "
        'rows = await tool_name(state="open"). Do the whole job in one run: loop over '
        "pages, filter, count and join in the code, and end with only what answers the "
        "question. No files, network or packages; asyncio, json, re, math, datetime, "
        "collections and statistics can be imported."
    ),
    input_schema={
        "type": "object",
        "properties": {"code": {"type": "string", "maxLength": CODE_LIMIT}},
        "required": ["code"],
        "additionalProperties": False,
    },
)

# Runs one call for the code, through every check: its tool and its arguments.
type Call = Callable[[RegisteredTool, dict[str, object]], Awaitable[ToolOutcome]]


def kept_for_code(hub: ToolHub) -> dict[str, RegisteredTool]:
    """The tools called from code rather than listed: those of the servers the
    user added, once there are enough of them to slow every answer."""
    added = {
        tool.spec.name: tool
        for tool in hub.registered()
        if tool.server.added and not tool.internal and tool.permission not in _HANDS_ON
    }
    size = sum(
        len(t.spec.name) + len(t.spec.description) + len(json.dumps(t.spec.input_schema))
        for t in added.values()
    )
    return added if size > LISTED_CHARS else {}


class CodeMode:
    def __init__(self, hub: ToolHub, sandbox: Sandbox) -> None:
        self._sandbox = sandbox
        kept = kept_for_code(hub)
        self._servers = sorted({tool.server.name for tool in kept.values()})
        self._callable = _as_functions(
            tool
            for tool in hub.registered()
            if not tool.internal and tool.permission not in _HANDS_ON
        )
        # Fixed for the life of the service, so what the model is given caches.
        listed = [spec for spec in hub.specs() if spec.name not in kept]
        self.specs: list[ToolSpec] = sorted([*listed, RUN_CODE_SPEC], key=lambda spec: spec.name)
        self.index = _index({n: t for n, t in self._callable.items() if t.spec.name in kept})

    async def run(self, call_id: str, code: str, call: Call) -> ToolOutcome:
        """Run the model's code. Its tool calls go to `call`."""
        if len(code) > CODE_LIMIT:
            return ToolOutcome(call_id, f"Not run: over {CODE_LIMIT} characters.", is_error=True)
        run = _Run(call)
        functions: dict[str, Callable[..., Awaitable[object]]] = {
            name: run.function(tool) for name, tool in self._callable.items()
        }
        functions[FIND_TOOLS] = self._find
        try:
            finished = await self._sandbox.run(code, functions)
            await run.settled()
        finally:
            await run.dropped()
        # What was printed goes last: it is what may be cut off.
        printed = [f"Printed:\n{text}"] if (text := finished.printed.strip()) else []
        error, shown = finished.error, ""
        if error is None and finished.value is not None:
            try:
                shown = to_text(finished.value, ADDED_RESULT_LIMIT)
            except ToolError as exc:
                error = str(exc)
        if error is not None:
            parts = [*run.notes(), error[:ERROR_CHARS], *run.shapes(), *printed]
            return ToolOutcome(call_id, _short(parts), is_error=True)
        if finished.value is None and not printed:
            shown = "Nothing came back: end with the value you want to see."
        return ToolOutcome(call_id, _short([*run.notes(), shown, *printed]))

    async def _find(self, query: str = "", **_: object) -> str:
        """Full descriptions of the tools that match, best first."""
        words = set(re.findall(r"[a-z0-9]+", str(query).lower()))
        scored = [(_score(tool, words), name) for name, tool in self._callable.items()]
        best = sorted((-score, name) for score, name in scored if score)[:FOUND]
        if not best:
            return f"No tool matches. Servers: {', '.join(self._servers)}."
        return "\n\n".join(_described(name, self._callable[name]) for _, name in best)


@dataclass
class _Run:
    """The tool calls of one run: reads side by side, anything else alone and in order."""

    call: Call
    count: int = 0
    # What each tool last returned, for the model to see its shape if the code fails.
    returned: dict[str, object] = field(default_factory=dict)
    # What was changed or proposed, said back whatever the code does with it.
    changed: list[str] = field(default_factory=list)
    # Asked for and not begun.
    waiting: list[str] = field(default_factory=list)
    _reading: set[asyncio.Future[ToolOutcome]] = field(default_factory=set)
    _changing: set[asyncio.Future[ToolOutcome]] = field(default_factory=set)
    _turn: asyncio.Lock = field(default_factory=asyncio.Lock)

    def function(self, tool: RegisteredTool) -> Callable[..., Awaitable[object]]:
        order = arguments_in_order(tool.spec.input_schema)

        async def answer(*args: object, **kwargs: object) -> object:
            if len(args) > len(order):
                raise ToolError(f"{tool.spec.name} takes {len(order)} arguments")
            return await self._answer(tool, dict(zip(order, args, strict=False)) | kwargs)

        return answer

    async def _answer(self, tool: RegisteredTool, arguments: dict[str, object]) -> object:
        self.count += 1
        if self.count > CALLS:
            raise ToolError(f"Not run: at most {CALLS} tool calls in one run.")
        # As plain JSON: what is checked, shown to the user and kept is what is sent.
        given = to_json(arguments, ARGUMENT_CHARS)
        if len(given) > ARGUMENT_CHARS:
            raise ToolError(f"Not run: over {ARGUMENT_CHARS} characters of arguments.")
        arguments = json.loads(given)
        self.waiting.append(tool.spec.name)
        async with self._turn:
            if tool.permission is PermissionLevel.READ:
                self.waiting.remove(tool.spec.name)
                reading = asyncio.ensure_future(self.call(tool, arguments))
                self._reading.add(reading)
                reading.add_done_callback(self._reading.discard)
            else:
                # After what was asked for before it, as the model's own calls are.
                if self._reading:
                    await asyncio.wait(self._reading)
                self.waiting.remove(tool.spec.name)
                changing = asyncio.ensure_future(self._change(tool, arguments))
                self._changing.add(changing)
                changing.add_done_callback(self._changing.discard)
                outcome = await asyncio.shield(changing)
        if tool.permission is PermissionLevel.READ:
            outcome = await reading
        if outcome.is_error:
            raise ToolError(outcome.content)
        value = from_json(outcome.content)
        if tool.permission is PermissionLevel.READ:
            self.returned[tool.spec.name] = value
        return value

    async def _change(self, tool: RegisteredTool, arguments: dict[str, object]) -> ToolOutcome:
        outcome = await self.call(tool, arguments)
        if not outcome.is_error:
            self.changed.append(f"{tool.spec.name}: {outcome.content}")
        return outcome

    async def settled(self) -> None:
        """Once a change has begun it may have happened: it is seen through, and
        said back, even when the code ended without waiting for it."""
        await asyncio.gather(*self._changing, return_exceptions=True)

    async def dropped(self) -> None:
        """Gives up on what is still going on, as when the user says stop."""
        for changing in tuple(self._changing):
            changing.cancel()
        await self.settled()

    def notes(self) -> list[str]:
        lines = ["Changes asked for by the code:", *self.changed] if self.changed else []
        if self.waiting:
            lines.append(f"Not run, the code didn't wait for: {', '.join(self.waiting)}.")
        return lines

    def shapes(self) -> list[str]:
        lines = [f"- {name}: {shape(value)}" for name, value in self.returned.items()]
        return ["What the tools returned:", *lines] if lines else []


def _as_functions(tools: Iterable[RegisteredTool]) -> dict[str, RegisteredTool]:
    """Each tool by the name code calls it: MCP allows a `-`, Python doesn't."""
    named: dict[str, RegisteredTool] = {}
    for tool in sorted(tools, key=lambda t: t.spec.name):
        name = plain = tool.spec.name.replace("-", "_")
        number = 2
        while name in named:
            name, number = f"{plain}_{number}", number + 1
        named[name] = tool
    return named


def _short(parts: Iterable[str]) -> str:
    text = encodable("\n".join(part for part in parts if part))
    if len(text) <= ADDED_RESULT_LIMIT:
        return text
    return text[:ADDED_RESULT_LIMIT] + "\n[cut short: return less, such as a count or fewer fields]"


def _asks_first(tool: RegisteredTool) -> bool:
    return decide(tool.permission, RunState()) is Decision.CONFIRM


def _line(name: str, tool: RegisteredTool) -> str:
    return signature(name, tool.spec.input_schema, tool.output_schema)


def _summary(tool: RegisteredTool) -> str:
    """The first sentence of what the server says a tool does. Without it a model
    takes the name at its word, and searches where it should have listed."""
    text = re.sub(r"[<>\s]+", " ", tool.spec.description).strip()
    return truncate(re.split(r"(?<=[.!?]) ", text, maxsplit=1)[0], SUMMARY_CHARS)


def _index(tools: Mapping[str, RegisteredTool]) -> str:
    """The tools as signatures, or by name alone when there are too many."""
    groups: dict[str, list[str]] = {}
    for name, tool in tools.items():
        wait = "each call waits for the user's yes" if _asks_first(tool) else "run at once"
        groups.setdefault(f"{tool.server.name} ({wait}):", []).append(name)
    signatures = [
        line
        for heading, names in groups.items()
        for line in (heading, *(f"{_line(n, tools[n])}  # {_summary(tools[n])}" for n in names))
    ]
    names_only = [f"{heading} {', '.join(names)}" for heading, names in groups.items()]
    counts = [f"{heading} {len(names)} tools" for heading, names in groups.items()]
    for lines, limit in ((signatures, SIGNATURE_CHARS), (names_only, NAME_CHARS)):
        if len(text := "\n".join(lines)) <= limit:
            return text
    return "\n".join(counts)


def _score(tool: RegisteredTool, words: set[str]) -> int:
    """How well a tool fits what was searched for; its name says the most."""
    name = tool.spec.name.replace(SEPARATOR, "_").lower().split("_")
    about = tool.spec.description.lower()
    return sum(
        3 * any(part.startswith(word) or word.startswith(part) for part in name if part)
        + (word in about)
        for word in words
        if len(word) > 1
    )


def _described(name: str, tool: RegisteredTool) -> str:
    lines = [_line(name, tool), tool.spec.description.strip()]
    if _asks_first(tool):
        lines.append("Each call waits for the user's yes.")
    lines += [
        f"- {field}: {about['description']}"
        for field, about in fields_of(tool.spec.input_schema).items()
        if isinstance(about, dict) and about.get("description")
    ]
    return "\n".join(line for line in lines if line)
