"""Which of Groot's databases are the same on every device, and what is particular to each.

A table that isn't here stays on its device. A new one, or a new column, that should be
everywhere needs nothing more than its line below.
"""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from groot.config import Settings
from groot.storage.sync import SyncedDatabase, Table

# Where documents go whose workspace was deleted on another device meanwhile.
FOUND_AGAIN = "found-again"
FOUND_AGAIN_TITLE = "Kept from a deleted workspace"
# What a file is called that lost to another version of it.
OTHER = " (other version)"
OTHER_SUMMARY = "Two of your devices replaced this file; this is the earlier one."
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


def keep_revision(db: sqlite3.Connection, ref: str, snapshot: str) -> int | None:
    """Keeps an earlier text of an entry under a number of its own, after all there are: two
    devices count by themselves while they are apart. The number, unless the entry is gone."""
    row = db.execute(
        """SELECT max(revision, (SELECT coalesce(max(revision), 0) + 1 FROM history WHERE id = ?1))
           FROM entries WHERE id = ?1""",
        (ref,),
    ).fetchone()
    if row is None:
        return None
    db.execute("INSERT INTO history VALUES (?, ?, ?)", (ref, row[0], snapshot))
    return int(row[0])


def _set_aside(db: sqlite3.Connection, ref: str, snapshot: str) -> None:
    if (kept := keep_revision(db, ref, snapshot)) is not None:
        db.execute("UPDATE entries SET revision = ? WHERE id = ?", (kept + 1, ref))


def _as_revision(db: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """Keeps a text that lost as a revision of its entry, like any earlier one."""
    entry = {name: json.loads(row[name]) if name in LISTS else row[name] for name in SNAPSHOT}
    _set_aside(db, row["id"], json.dumps(entry, ensure_ascii=False))


def _renumbered(db: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """Two devices gave one number to two earlier texts: both are kept."""
    _set_aside(db, row["id"], row["snapshot"])


def _as_document(db: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """Two devices replaced one file: the copy that lost becomes a document of its own. Its id
    is the same on both, which find that out by themselves."""
    ref = hashlib.sha256(row["folder"].encode()).hexdigest()[:12]
    db.execute(
        """INSERT OR IGNORE INTO entries
               (id, kind, container, title, summary, body, type, status, tags, links,
                dependencies, created, updated, revision)
           SELECT ?, kind, container, substr(title, 1, ?) || ?, ?, '', type, status, tags, '[]',
                  '[]', created, updated, 1
           FROM entries WHERE id = ?""",
        (ref, TITLE_LIMIT - len(OTHER), OTHER, OTHER_SUMMARY, row["entry"]),
    )
    db.execute(
        """INSERT OR IGNORE INTO files
           SELECT id, ?, ?, ? FROM entries WHERE id = ?""",
        (row["folder"], row["name"], row["size"], ref),
    )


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
            lists={"links": "entries", "dependencies": "entries"},
        ),
        Table(
            "history",
            ("id", "revision"),
            keep=("snapshot",),
            set_aside=_renumbered,
            of=("id", "entries"),
        ),
        Table("runs", ("id",)),
        Table("files", ("entry",), keep=("folder",), set_aside=_as_document),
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
    "trace": (Table("requests", ("id",)), Table("steps", ("id",), of=("request_id", "requests"))),
}
# Those with an index of their words, which keeps deleted ones until its parts are merged.
INDEXED = ("notebook", "journal")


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
    return [
        SyncedDatabase(
            name,
            paths[name],
            tables,
            tidy="INSERT INTO search(search) VALUES ('optimize')" if name in INDEXED else "",
        )
        for name, tables in TABLES.items()
    ]
