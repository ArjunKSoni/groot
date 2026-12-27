"""Which of Groot's databases are the same on every device, and what is particular to each.

A table that isn't here stays on its device. A new one, or a new column, that should be
everywhere needs nothing more than its line below.
"""

import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from groot.config import Settings
from groot.storage.sync import SyncedDatabase, Table

# Where documents go whose workspace was deleted on another device meanwhile.
FOUND_AGAIN = "found-again"
FOUND_AGAIN_TITLE = "Kept from a deleted workspace"
TITLE_LIMIT = 120
NAME_LIMIT = 40
# What of a notebook entry its revisions keep, and which of it are lists.
SNAPSHOT = (
    "kind",
    "title",
    "container",
    "summary",
    "body",
    "type",
    "status",
    "tags",
    "due",
    "links",
    "parent",
    "dependencies",
)
LISTS = ("tags", "links", "dependencies")


def _numbered(text: str, ending: str, limit: int) -> str:
    return text[: limit - len(ending)] + ending


def _another_title(row: Mapping[str, Any], number: int) -> dict[str, Any]:
    return {"title": _numbered(row["title"], f" ({number})", TITLE_LIMIT)}


def _another_tool(row: Mapping[str, Any], number: int) -> dict[str, Any]:
    name = _numbered(row["name"], f"_{number}", NAME_LIMIT)
    return {"name": name, "plan": json.dumps(json.loads(row["plan"]) | {"name": name})}


def _as_revision(db: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """Keeps a text that lost as a revision of its entry, like any earlier one."""
    entry = {name: json.loads(row[name]) if name in LISTS else row[name] for name in SNAPSHOT}
    db.execute(
        "INSERT OR REPLACE INTO history SELECT id, revision, ? FROM entries WHERE id = ?",
        (json.dumps(entry), row["id"]),
    )
    db.execute("UPDATE entries SET revision = revision + 1 WHERE id = ?", (row["id"],))


def _find_place(db: sqlite3.Connection, row: Mapping[str, Any], column: str) -> bool:
    """A document whose workspace is gone gets one; what was inside a document goes with it."""
    if column != "container":
        return False
    if row["kind"] != "document":
        db.execute("DELETE FROM entries WHERE id = ?", (row["id"],))
        return True
    db.execute(
        """INSERT OR IGNORE INTO entries
               (id, kind, title, summary, body, type, status, tags, links, dependencies,
                created, updated, revision)
           VALUES (?, 'space', ?, '', '', 'note', 'open', '[]', '[]', '[]', ?, ?, 1)""",
        (FOUND_AGAIN, FOUND_AGAIN_TITLE, row["updated"], row["updated"]),
    )
    db.execute("UPDATE entries SET container = ? WHERE id = ?", (FOUND_AGAIN, row["id"]))
    return True


TABLES: dict[str, tuple[Table, ...]] = {
    "todos": (Table("todos", ("id",), cells=True, keep=("text",)),),
    "reminders": (Table("reminders", ("id",), cells=True, keep=("text",)),),
    "tasks": (
        Table("tasks", ("id",), cells=True),
        Table("notes", ("id",)),
        Table("parts", ("task_id", "position")),
    ),
    "notebook": (
        Table(
            "entries",
            ("id",),
            cells=True,
            # Its number in the search index.
            local=("rowid",),
            keep=tuple(name for name in SNAPSHOT if name not in ("kind", "container")),
            same=(
                "kind = :kind AND kind IN ('space', 'section') AND container IS :container"
                " AND title = :title COLLATE NOCASE"
            ),
            another=_another_title,
            set_aside=_as_revision,
            adopt=_find_place,
        ),
        Table("history", ("id", "revision")),
        Table("runs", ("id",)),
        Table("files", ("entry",)),
    ),
    "board": (Table("cards", ("id",), cells=True, keep=("face",)),),
    "toolbox": (
        Table(
            "tools",
            ("id",),
            cells=True,
            keep=("plan",),
            same="name = :name AND deleted_at IS NULL AND :deleted_at IS NULL",
            another=_another_tool,
        ),
        Table("timers", ("id",), cells=True),
    ),
    "groot": (
        Table("request_log", ("id",)),
        Table("request_timing", ("request_id", "stage")),
        Table("pending_actions", ("id",)),
        Table("alerted_messages", ("message_id",)),
        Table("briefings", ("id",)),
        Table("write_log", ("id",)),
        Table("told", ("key",)),
        Table("preparation", ("id",)),
        Table("device_places", ("here",)),
    ),
    "journal": (Table("entries", ("id",)),),
    "trace": (Table("requests", ("id",)), Table("steps", ("id",))),
}


def synced_databases(settings: Settings) -> list[SyncedDatabase]:
    """In the order a new device gets them: what a question needs first."""
    paths = {
        "todos": settings.todos_path,
        "reminders": settings.reminders_path,
        "tasks": settings.tasks_path,
        "notebook": settings.workspace_path,
        "board": settings.board_path,
        "toolbox": settings.toolbox_path,
        "groot": settings.db_path,
        "journal": settings.journal_path,
        "trace": settings.trace_db_path,
    }
    return [SyncedDatabase(name, paths[name], tables) for name, tables in TABLES.items()]
