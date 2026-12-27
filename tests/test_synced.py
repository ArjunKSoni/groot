"""What of Groot's own databases is shared (storage/synced.py), with the real stores."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from groot.config import Settings
from groot.domain.made import ToolPlan
from groot.servers.reminders.store import ReminderStore
from groot.servers.tasks.store import NoteKind, Status, TaskStore
from groot.servers.todos.store import TodoStore
from groot.servers.toolbox.store import ToolboxStore
from groot.servers.whiteboard.store import BoardStore, Face
from groot.servers.workspace.store import Notebook
from groot.storage.actions import ActionStore
from groot.storage.database import connect
from groot.storage.journal import Journal
from groot.storage.sync import Applied, SyncedDatabase
from groot.storage.synced import FOUND_AGAIN, synced_databases
from groot.storage.trace import TraceLog

NOW = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
TZ = ZoneInfo("UTC")


class Home:
    """One device with the databases Groot makes there."""

    def __init__(self, folder: Path, name: str) -> None:
        self.name = name
        self.settings = Settings(_env_file=None, data_dir=folder / name, timezone="UTC")
        self.settings.data_dir.mkdir()
        self.groot = connect(self.settings.db_path)
        self.todos = TodoStore(self.settings.todos_path)
        self.reminders = ReminderStore(self.settings.reminders_path)
        self.tasks = TaskStore(self.settings.tasks_path, device=name)
        self.board = BoardStore(self.settings.board_path)
        self.toolbox = ToolboxStore(self.settings.toolbox_path)
        self.notebook = Notebook(self.settings.workspace_path, TZ, self.settings.workspace_files)
        self.journal = Journal(self.settings.journal_path)
        TraceLog(self.settings.trace_db_path).close()
        self.synced: dict[str, SyncedDatabase] = {
            db.name: db for db in synced_databases(self.settings)
        }
        for db in self.synced.values():
            db.attach(name)

    def pull(self, other: "Home") -> Applied:
        found = Applied()
        for name, db in self.synced.items():
            theirs = other.synced[name]
            page = theirs.changes(*db.cursor(other.name))
            found += db.apply(other.name, page, peer_has=theirs.cursor(self.name))
        return found


@pytest.fixture
def mac(tmp_path: Path) -> Home:
    return Home(tmp_path, "mac")


@pytest.fixture
def pi(tmp_path: Path) -> Home:
    return Home(tmp_path, "pi")


def together(*homes: Home) -> Applied:
    found = Applied()
    for _ in range(3):
        for one in homes:
            for other in homes:
                if one is not other:
                    found += one.pull(other)
    return found


def plan(name: str, count: int = 1) -> ToolPlan:
    script = f"async def main():\n    return {count}"
    return ToolPlan(name=name, purpose="Counts", script=script)


def test_every_table_is_shared_or_said_not_to_be(mac: Home) -> None:
    # Arrange
    own = {"devices", "master", "sqlite_sequence", "begun_for_others", "waiting"}

    # Act
    missing = {
        f"{name}.{table}"
        for name, db in mac.synced.items()
        for (table,) in sqlite3.connect(db.path).execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
        if table not in db.tables and table not in own and not table.startswith(("_sync", "search"))
    }

    # Assert
    assert missing == set()


def test_todos_reminders_tasks_and_cards_are_on_both(mac: Home, pi: Home) -> None:
    # Arrange
    mac.todos.add("Buy milk", None, NOW)
    mac.reminders.add("Call Ariel", NOW, NOW)
    task = mac.tasks.add("Book the train", Status.ACTIVE, NOW)
    mac.tasks.add_note(task.id, NoteKind.PROGRESS, "Looked up times", NOW)
    mac.tasks.set_plan(task.id, ["Pick one", "Pay"], NOW)
    mac.board.add(Face("Trip", "Leaves at 9"), NOW, kept=True)
    mac.toolbox.add(plan("count_things"), NOW)
    mac.journal.add(NOW, "What's on today?", "Nothing.", tainted=False)

    # Act
    pi.pull(mac)

    # Assert
    assert [todo.text for todo in pi.todos.open()] == ["Buy milk"]
    assert [reminder.text for reminder in pi.reminders.upcoming()] == ["Call Ariel"]
    there = pi.tasks.get(task.id)
    assert there is not None
    assert [part.text for part in there.plan] == ["Pick one", "Pay"]
    assert [card.face.title for card in pi.board.up()] == ["Trip"]
    assert [tool.plan.name for tool in pi.toolbox.tools()] == ["count_things"]
    assert [entry.said for entry in pi.journal.since(NOW)] == ["What's on today?"]


def test_deleting_the_journal_deletes_it_on_both_and_from_the_search(mac: Home, pi: Home) -> None:
    # Arrange
    mac.journal.add(NOW, "Is the garden wet?", "Yes.", tainted=False)
    pi.pull(mac)
    found = pi.journal.search("garden")

    # Act
    mac.journal.clear()
    pi.pull(mac)

    # Assert
    assert len(found) == 1
    assert pi.journal.search("garden") == []
    assert pi.journal.since(NOW) == []


def add_space(home: Home, title: str) -> str:
    return str(home.notebook.edit({"kind": "space", "title": title})["id"])


def add_document(home: Home, space: str, title: str, body: str = "") -> str:
    entry = {"kind": "document", "title": title, "container": space, "body": body}
    return str(home.notebook.edit(entry)["id"])


def read(home: Home, ref: str) -> dict[str, Any]:
    return home.notebook.read(ref, 0, 1000)


def test_a_notebook_entry_is_found_by_its_words_on_the_other_device(mac: Home, pi: Home) -> None:
    # Arrange
    space = add_space(mac, "House")
    add_document(mac, space, "Roof", "It leaks near the chimney")

    # Act
    pi.pull(mac)

    # Assert
    assert [e["title"] for e in pi.notebook.find(query="chimney")["entries"]] == ["Roof"]


def test_two_edits_of_one_document_leave_the_older_as_a_revision(mac: Home, pi: Home) -> None:
    # Arrange
    space = add_space(mac, "House")
    roof = add_document(mac, space, "Roof", "It leaks")
    pi.pull(mac)
    mac.notebook.edit({"body": "It leaks badly"}, roof)
    pi.notebook.edit({"body": "It is fixed"}, roof)

    # Act
    found = together(mac, pi)

    # Assert
    assert read(mac, roof) == read(pi, roof)
    assert read(mac, roof)["body"] == "It is fixed"
    snapshots = [row["snapshot"] for row in pi.notebook.db.execute("SELECT snapshot FROM history")]
    assert any("It leaks badly" in snapshot for snapshot in snapshots)
    assert not found.lost
    # Another edit and going back to it still work.
    mac.notebook.edit({"body": "All good"}, roof)


def test_two_spaces_of_one_name_get_different_ones(mac: Home, pi: Home) -> None:
    # Arrange
    add_space(mac, "House")
    add_space(pi, "house")

    # Act
    together(mac, pi)

    # Assert
    titles = [space["title"] for space in mac.notebook.overview()]
    assert titles == [space["title"] for space in pi.notebook.overview()]
    assert len(titles) == 2
    assert sorted(title.casefold() for title in titles) == ["house", "house (2)"]


def test_a_document_put_in_a_space_deleted_elsewhere_isnt_lost(mac: Home, pi: Home) -> None:
    # Arrange
    space = add_space(mac, "House")
    pi.pull(mac)
    mac.notebook.remove(space)
    roof = add_document(pi, space, "Roof", "It leaks")

    # Act
    together(mac, pi)

    # Assert
    for home in (mac, pi):
        assert read(home, roof)["container"] == FOUND_AGAIN
        assert [s["title"] for s in home.notebook.overview()] == ["Kept from a deleted workspace"]


def test_two_tools_of_one_name_get_different_ones(mac: Home, pi: Home) -> None:
    # Arrange
    mac.toolbox.add(plan("count_things"), NOW)
    pi.toolbox.add(plan("count_things", 2), NOW)

    # Act
    together(mac, pi)

    # Assert
    for home in (mac, pi):
        tools = home.toolbox.tools()
        assert [tool.plan.name for tool in tools] == ["count_things", "count_things_2"]
        assert all(home.toolbox.named(tool.plan.name) == tool for tool in tools)


def test_a_todo_changed_on_both_keeps_what_was_overwritten(mac: Home, pi: Home) -> None:
    # Arrange
    todo = mac.todos.add("Buy milk", None, NOW)
    pi.pull(mac)
    with mac.todos._conn as conn:
        conn.execute("UPDATE todos SET text = 'Buy 2 milks'")
    with pi.todos._conn as conn:
        conn.execute("UPDATE todos SET text = 'Buy oat milk'")

    # Act
    found = together(mac, pi)

    # Assert
    assert [t.text for t in mac.todos.open()] == [t.text for t in pi.todos.open()]
    assert len(found.lost) == 1
    assert todo.id in found.lost[0].key


def test_a_proposal_is_known_on_the_other_device(mac: Home, pi: Home) -> None:
    # Arrange
    mac.groot.execute(
        "INSERT INTO pending_actions (id, created_at, request_id, tool, arguments, permission,"
        " tainted, status) VALUES ('a1', ?, 'r', 'x__send', '{}', 'irreversible_write', 0,"
        " 'pending')",
        (NOW.isoformat(),),
    )
    mac.groot.commit()

    # Act
    pi.pull(mac)

    # Assert
    assert ActionStore(pi.groot).get("a1") is not None
