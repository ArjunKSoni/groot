"""What makes the stores fit to be shared: ids no other device gives, and whose work is whose."""

import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from groot.servers.tasks.store import Status, TaskStore
from groot.storage.database import connect, upgrade
from groot.storage.ids import next_id
from groot.storage.journal import Journal
from groot.storage.sync import SyncedDatabase, Table
from groot.storage.trace import TraceLog, read_requests

NOW = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)


def test_ids_follow_time_and_never_repeat() -> None:
    # Act
    first = next_id()
    ids = [next_id() for _ in range(1000)]
    time.sleep(0.002)
    last = next_id()

    # Assert
    assert [first, *ids, last] == sorted({first, *ids, last})
    # It fits in the whole numbers SQLite and the Mac app know.
    assert last < 2**63


def test_two_devices_give_different_ids_to_what_is_asked_first(tmp_path: Path) -> None:
    # Arrange
    journals = [Journal(tmp_path / f"{name}.db") for name in ("mac", "pi")]

    # Act
    for journal in journals:
        journal.add(NOW, "What's on today?", "Nothing.", tainted=False)

    # Assert
    mac, pi = (journal.since(NOW)[0].id for journal in journals)
    assert mac != pi


def test_a_journal_from_before_is_numbered_anew_and_still_found(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "journal.db"
    Journal(path).close()
    old = sqlite3.connect(path)
    with old:
        for number, said in enumerate(("Is the kitchen warm?", "And the garden?"), start=1):
            old.execute(
                "INSERT INTO entries (id, at, said, answered, tainted, remember)"
                " VALUES (?, ?, ?, 'Yes.', 0, 0)",
                (number, NOW.timestamp() + number, said),
            )
        old.execute("PRAGMA user_version = 0")
    old.close()

    # Act
    journal = Journal(path)

    # Assert
    kept = journal.since(NOW)
    assert [entry.said for entry in kept] == ["Is the kitchen warm?", "And the garden?"]
    assert all(entry.id > 2**40 for entry in kept)
    assert [entry.said for entry in journal.search("garden")] == ["And the garden?"]


def test_the_steps_of_a_trace_from_before_keep_their_order(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "trace.db"
    TraceLog(path).close()
    old = sqlite3.connect(path)
    with old:
        old.execute(
            "INSERT INTO requests (id, started_at, client, kind, text)"
            " VALUES ('r', ?, 'cli', 'question', 'hi')",
            (time.time(),),
        )
        for number, name in enumerate(("one", "two", "three"), start=1):
            old.execute(
                "INSERT INTO steps (id, request_id, at, kind, name, status)"
                " VALUES (?, 'r', ?, 'tool', ?, 'ok')",
                (number, time.time(), name),
            )
        old.execute("PRAGMA user_version = 0")
    old.close()

    # Act
    TraceLog(path).close()

    # Assert
    (request,) = read_requests(path, since=0, limit=5)
    assert [step["name"] for step in request["steps"]] == ["one", "two", "three"]
    assert request["steps"][0]["id"] > 2**40


def test_a_shared_database_can_still_be_upgraded(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "x.db"
    conn = sqlite3.connect(path)
    scripts = ["CREATE TABLE notes (id TEXT PRIMARY KEY, text TEXT, colour TEXT);"]
    upgrade(conn, scripts)
    SyncedDatabase(
        "x", path, (Table("notes", ("id",), ("id", "text", "colour"), cells=True),)
    ).attach("a")

    # Act
    upgrade(conn, [*scripts, "ALTER TABLE notes DROP COLUMN colour;"])

    # Assert
    conn.execute("INSERT INTO notes VALUES ('1', 'milk')")
    assert conn.execute("PRAGMA user_version").fetchone() == (2,)


def test_the_groot_database_of_before_opens(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "groot.db"
    conn = connect(path)
    conn.execute("INSERT INTO preparation (id, created_at, provider, model) VALUES (1,'t','p','m')")
    conn.commit()

    # Act
    again = connect(path)

    # Assert
    assert again.execute("SELECT provider FROM preparation").fetchone()["provider"] == "p"


def test_a_task_open_on_another_device_is_not_cut_off_by_this_one(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "tasks.db"
    gone = 2**22 + 1
    mac = TaskStore(path, owner=gone, device="mac").add("Book the train", Status.ACTIVE, NOW)
    here = TaskStore(path, owner=gone, device="pi").add("Read the news", Status.ACTIVE, NOW)

    # Act
    left = TaskStore(path, device="pi").close_open(NOW + timedelta(minutes=1))

    # Assert
    assert [task.id for task in left] == [here.id]
    assert mac.id != here.id


def test_a_task_nobody_has_touched_for_long_is_closed_whoever_had_it(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "tasks.db"
    task = TaskStore(path, device="mac").add("Book the train", Status.ACTIVE, NOW)

    # Act
    left = TaskStore(path, device="pi").close_open(NOW + timedelta(hours=1))

    # Assert
    assert [t.id for t in left] == [task.id]
