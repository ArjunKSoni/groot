"""The tasks server: what the user asked Groot to do, and how far it got.

Groot's own bookkeeping opens a task for each request, queues one said while
another runs, records the user's corrections, closes it with its outcome and
drops it when the words were not meant for Groot (the internal tools
`track_task`, `update_task`, `add_correction`, `drop_task` and `cut_off_tasks`). The model sees
the list and keeps it useful: a better title, progress notes on a long task so
it can be resumed, and context notes later tasks can reuse.

All of it is Groot's own local data, so changes run without a confirmation
step. Notes may repeat what was on the screen, so the registry marks the
server's results untrusted: reading them taints a run like the screen does.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from groot.domain.text import strip_links, truncate
from groot.servers.local import LocalServer
from groot.servers.tasks.store import NoteKind, Status, Task, TaskStore

TITLE_LIMIT = 100
NOTE_LIMIT = 500
# Finished tasks shown with the open ones.
RECENT = 10

TaskId = Annotated[str, Field(pattern=r"^t[0-9a-f]{6}$")]
NoteId = Annotated[str, Field(pattern=r"^n[0-9a-f]{6}$")]


def build_server(store: TaskStore, *, tz: ZoneInfo, retention: timedelta) -> MCPServer:
    server = LocalServer(
        "tasks", instructions="What the user asked Groot to do, and how far it got."
    )
    # The user was to be told how these end: now they are told that they were cut off.
    cut_off = [
        task.title
        for task in store.close_open(datetime.now(tz))
        if task.status is Status.BACKGROUND
    ]

    def shown(task: Task) -> dict[str, Any]:
        return {
            "id": task.id,
            "title": task.title,
            "status": task.status.value,
            "updated": f"{task.updated_at.astimezone(tz):%a %d %b %H:%M}",
            "notes": [
                {"kind": n.kind.value, "text": n.text}
                for n in task.notes
                if n.kind is not NoteKind.CONTEXT
            ],
        }

    def clean(text: str, limit: int) -> str:
        cleaned = truncate(strip_links(" ".join(text.split())), limit)
        if not cleaned:
            raise ToolError("text must not be empty")
        return cleaned

    @server.tool()
    def list_tasks() -> dict[str, Any]:
        """Tasks that are queued, running or paused, the latest finished ones with
        their progress notes and corrections, and the saved context notes."""
        return {
            "tasks": [shown(t) for t in store.recent(finished=RECENT)],
            "context": [{"id": n.id, "text": n.text} for n in store.contexts()],
        }

    @server.tool()
    def note_progress(task_id: TaskId, note: str) -> dict[str, Any]:
        """Note how far a long task got ("Filled 3 of 5 rows"), so it can be resumed
        if it is stopped or paused. One short line. Runs straight away."""
        try:
            saved = store.add_note(
                task_id, NoteKind.PROGRESS, clean(note, NOTE_LIMIT), datetime.now(tz)
            )
        except KeyError:
            raise ToolError(f"no task {task_id!r}") from None
        return {"noted": saved.id}

    @server.tool()
    def set_title(task_id: TaskId, title: str) -> dict[str, Any]:
        """Give a task a short title saying what it does. Runs straight away."""
        if not store.set_title(task_id, clean(title, TITLE_LIMIT), datetime.now(tz)):
            raise ToolError(f"no task {task_id!r}")
        return {"titled": task_id}

    @server.tool()
    def save_context(text: str) -> dict[str, Any]:
        """Keep a fact about the work for later tasks ("the budget sheet is the
        Q3 tab"). Never personal facts (memory is for those) or anything secret."""
        saved = store.add_note(None, NoteKind.CONTEXT, clean(text, NOTE_LIMIT), datetime.now(tz))
        return {"saved": saved.id}

    @server.tool()
    def forget_context(context_id: NoteId) -> dict[str, Any]:
        """Remove a saved context note by id. Runs straight away."""
        if not store.remove_context(context_id):
            raise ToolError(f"no context note {context_id!r}")
        return {"forgot": context_id}

    @server.tool()
    def track_task(title: str, status: Status) -> dict[str, Any]:
        """Internal: open a task for a request."""
        now = datetime.now(tz)
        store.purge(now - retention)
        return {"task_id": store.add(clean(title, TITLE_LIMIT), status, now).id}

    @server.tool()
    def update_task(task_id: TaskId, status: Status) -> dict[str, Any]:
        """Internal: a task started, paused, resumed or ended."""
        if not store.set_status(task_id, status, datetime.now(tz)):
            raise ToolError(f"no task {task_id!r}")
        return {"task_id": task_id, "status": status.value}

    @server.tool()
    def drop_task(task_id: TaskId) -> dict[str, Any]:
        """Internal: the words were not meant for Groot, so there is no task."""
        if not store.remove(task_id):
            raise ToolError(f"no task {task_id!r}")
        return {"dropped": task_id}

    @server.tool()
    def cut_off_tasks() -> dict[str, Any]:
        """Internal: what went on in the background when Groot went away. Told once."""
        titles, cut_off[:] = list(cut_off), []
        return {"titles": titles}

    @server.tool()
    def add_correction(task_id: TaskId, text: str) -> dict[str, Any]:
        """Internal: what the user said to change a task while it ran."""
        try:
            store.add_note(task_id, NoteKind.CORRECTION, clean(text, NOTE_LIMIT), datetime.now(tz))
        except KeyError:
            raise ToolError(f"no task {task_id!r}") from None
        return {"task_id": task_id}

    return server
