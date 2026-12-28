"""Files that are the same on every device: what Groot remembers, the rulebook, the servers
the user added, settings and sign-ins.

Each file is read into rows of what can change by itself (one memory, one server, one
setting), and those rows are shared like any other (`sync.py`). What the file and the rows
last agreed on is kept beside them: so an edit of the file, by the user or by any part of
Groot, is told from a change that came from another device, also after a crash in between.
"""

import hashlib
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeAlias

from groot.domain.sync import Cursor
from groot.errors import GrootError
from groot.storage.database import upgrade
from groot.storage.files import exclusively, write_private
from groot.storage.sync import Lost, SyncedDatabase, Table

log = logging.getLogger(__name__)

STORE = "shared"
# Seconds before a file that couldn't be written is tried again, when nothing else changed.
TRY_AGAIN_AFTER = 60.0
MIGRATIONS = (
    """
    CREATE TABLE shared (
        kind  TEXT NOT NULL,
        key   TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (kind, key)
    );
    -- What a later change on another device replaced, unseen.
    CREATE TABLE kept (
        id     TEXT PRIMARY KEY,
        at     TEXT NOT NULL,          -- UTC, so text order is time order
        store  TEXT NOT NULL,
        tbl    TEXT NOT NULL,
        pk     TEXT NOT NULL,
        col    TEXT NOT NULL,
        value  TEXT NOT NULL,          -- as JSON
        site   TEXT NOT NULL
    );
    -- Up to where each other device has read each database here; under this one's own name,
    -- up to where the user deleted all of it. Not shared.
    CREATE TABLE read_by (
        device TEXT NOT NULL,
        store  TEXT NOT NULL,
        epoch  TEXT NOT NULL,
        upto   INTEGER NOT NULL,
        PRIMARY KEY (device, store)
    );
    -- What each file and `shared` last agreed on. Not shared.
    CREATE TABLE agreed (
        kind  TEXT NOT NULL,
        key   TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (kind, key)
    );
    """,
)
TABLES = (
    Table("shared", ("kind", "key"), ("kind", "key", "value"), keep=("value",)),
    Table("kept", ("id",), ("id", "at", "store", "tbl", "pk", "col", "value", "site")),
)


class SharedFile(Protocol):
    """One file, as rows that can each change by themselves."""

    kind: str
    # Whether Groot never deletes the file itself. One that isn't there any more is lost then,
    # and written again: only what is taken out of a file is a deletion.
    stays: bool

    def paths(self) -> Sequence[Path]:
        """What to watch; the first one is locked while the file is changed."""
        ...

    def read(self) -> dict[str, str]:
        """What the file holds. Raises when it can't be read as it is."""
        ...

    def write(self, values: Mapping[str, str]) -> None:
        """Makes the file hold exactly these, given in the order they were added."""
        ...

    def keeps(self, key: str) -> bool:
        """Whether an overwritten value is kept for the user. Never a secret."""
        ...


class WholeFile:
    """A file that is one thing. Without a value there is no file."""

    def __init__(self, kind: str, path: Path, *, keeps: bool = False, stays: bool = False) -> None:
        self.kind = kind
        self.stays = stays
        self._path = path
        self._keeps = keeps

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        try:
            return {"": self._path.read_text()}
        except FileNotFoundError:
            return {}

    def write(self, values: Mapping[str, str]) -> None:
        if "" in values:
            write_private(self._path, values[""])
        else:
            self._path.unlink(missing_ok=True)

    def keeps(self, key: str) -> bool:
        return self._keeps


class JsonFile:
    """An object in a file, such as a sign-in. Its `own` fields are this device's; so are the
    `passing` ones, which only hold for what is shared as it is now."""

    stays = False

    def __init__(
        self, kind: str, path: Path, *, own: Sequence[str] = (), passing: Sequence[str] = ()
    ) -> None:
        self.kind = kind
        self._path = path
        self._own = own
        self._here = (*own, *passing)

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        shared = {k: v for k, v in self._data().items() if k not in self._here}
        return {"": json.dumps(shared, sort_keys=True)} if shared else {}

    def write(self, values: Mapping[str, str]) -> None:
        data = {k: v for k, v in self._data().items() if k in self._own}
        if "" in values:
            data |= json.loads(values[""])
        if data:
            write_private(self._path, json.dumps(data))
        else:
            self._path.unlink(missing_ok=True)

    def keeps(self, key: str) -> bool:
        return False

    def _data(self) -> dict[str, object]:
        try:
            data = json.loads(self._path.read_text())
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise ValueError(f"{self._path.name} holds no object")
        return data


class Folder:
    """A folder of small files of one kind, each a value of its own."""

    stays = False

    def __init__(self, kind: str, path: Path, suffix: str) -> None:
        self.kind = kind
        self._path = path
        self._suffix = suffix

    def paths(self) -> Sequence[Path]:
        return [self._path, *sorted(self._path.glob(f"*{self._suffix}"))]

    def read(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in self.paths()[1:]}

    def write(self, values: Mapping[str, str]) -> None:
        there = self.read()
        for name in there.keys() - values.keys():
            (self._path / name).unlink(missing_ok=True)
        for name, text in values.items():
            # Names come from another device: only a plain one is ever a file here.
            if Path(name).name != name or not name.endswith(self._suffix):
                raise ValueError(f"{name!r} is no name for a file in {self._path.name}")
            if there.get(name) != text:
                write_private(self._path / name, text)

    def keeps(self, key: str) -> bool:
        return False


@dataclass(frozen=True)
class Kept:
    id: str
    at: str
    store: str
    table: str
    key: str
    column: str
    value: str
    site: str


_Signature: TypeAlias = tuple[tuple[str, int, int], ...]


def open_shared(path: Path) -> SyncedDatabase:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    conn = sqlite3.connect(path)
    try:
        upgrade(conn, MIGRATIONS)
    finally:
        conn.close()
    return SyncedDatabase(STORE, path, TABLES)


class SharedStore:
    def __init__(self, db: SyncedDatabase, files: Sequence[SharedFile]) -> None:
        self.db = db
        self._files = {file.kind: file for file in files}
        self._read: dict[str, _Signature] = {}
        self._seen: dict[str, _Signature] = {}
        self._unreadable: set[str] = set()
        # Files that couldn't be written, and when each is tried again.
        self._unwritten: dict[str, float] = {}
        # What was edited here, by the kind of its file, since somebody last asked.
        self._edited: set[tuple[str, str]] = set()
        self._turn = threading.Lock()

    def start(self, site: str, *, newcomer: bool = False, replace: bool = False) -> None:
        """Shares the files from now on. To `replace` them is to say nothing of what they
        hold, and to leave them until the others' have come."""
        if replace:
            self.db.empty()
            with self.db.writing() as conn:
                for file in self._files.values():
                    self._set_agreed(conn, file.kind, self._readable(file) or {})
            self.db.attach(site, newcomer=True)
            return
        if newcomer or not self.db.attached():
            self.start_over()
        self.db.attach(site, newcomer=newcomer)
        for file in self._files.values():
            self._agree(file)
        if newcomer:
            # From before it belonged with the others.
            self._edited.clear()

    def start_over(self) -> None:
        """Takes the files as they are. Alone, they are all there is: what is noted of them
        is from an earlier time, and says nothing about what was edited or deleted."""
        with self.db.writing() as conn:
            for table in ("agreed", "shared"):
                conn.execute(f"DELETE FROM {table}")
        for file in self._files.values():
            self._agree(file)

    def look(self, *, now: bool = False) -> None:
        """Takes in the files that were edited, once they have stopped changing or right
        `now`."""
        with self._turn:
            for kind, file in self._files.items():
                found = _signature(file)
                again = self._unwritten.get(kind)
                if found == self._read.get(kind) and (again is None or time.monotonic() < again):
                    continue
                if now or self._seen.get(kind) == found:
                    self._agree(file)
                self._seen[kind] = found

    def edited(self) -> set[tuple[str, str]]:
        """What was edited here since this was last asked: kinds of files, and what in them."""
        with self._turn:
            edited, self._edited = self._edited, set()
            return edited

    def write_files(self) -> set[str]:
        """Brings the files up to what came from other devices. Which kinds changed."""
        with self._turn:
            return {file.kind for file in self._files.values() if self._agree(file)}

    def holds(self, kind: str) -> bool:
        """Whether there is anything in a file."""
        return bool(self._readable(self._files[kind]))

    def forget_files(self, kinds: Sequence[str]) -> None:
        """Deletes what the files of some kinds hold here, and only here."""
        with self.db.writing() as conn:
            for table in ("agreed", "shared"):
                conn.executemany(f"DELETE FROM {table} WHERE kind = ?", [(kind,) for kind in kinds])
        for file in (self._files[kind] for kind in kinds):
            with exclusively(file.paths()[0]):
                file.write({})

    def _agree(self, file: SharedFile) -> bool:
        """Makes a file and its rows the same: first what was edited here, then what came
        from elsewhere. Whether the file changed."""
        with exclusively(file.paths()[0]):
            # Before it is read: an edit right after that is noticed at the next look.
            found = _signature(file)
            here = self._readable(file)
            if here is None:
                return False
            with self.db.writing() as conn:
                agreed = _values(conn, "agreed", file.kind)
                lost = file.stays and bool(agreed) and not file.paths()[0].exists()
                if lost:
                    log.warning("the %s here was gone, and is written again", file.kind)
                    here = agreed
                new = {k: v for k, v in here.items() if agreed.get(k) != v}
                self._edited |= {(file.kind, key) for key in new}
                conn.executemany(
                    "INSERT INTO shared VALUES (?1, ?2, ?3)"
                    " ON CONFLICT (kind, key) DO UPDATE SET value = ?3",
                    [(file.kind, k, v) for k, v in new.items()],
                )
                conn.executemany(
                    "DELETE FROM shared WHERE kind = ? AND key = ?",
                    [(file.kind, key) for key in agreed.keys() - here.keys()],
                )
                wanted = _values(conn, "shared", file.kind)
                self._set_agreed(conn, file.kind, here)
            if wanted != here or lost:
                try:
                    file.write(self._in_order(file.kind, wanted))
                except (OSError, ValueError, GrootError) as exc:
                    if file.kind not in self._unwritten:
                        log.warning("the shared %s can't be written: %s", file.kind, exc)
                    self._unwritten[file.kind] = time.monotonic() + TRY_AGAIN_AFTER
                    self._read[file.kind] = self._seen[file.kind] = _signature(file)
                    return False
                with self.db.writing() as conn:
                    self._set_agreed(conn, file.kind, wanted)
                found = _signature(file)
            self._unwritten.pop(file.kind, None)
            self._read[file.kind] = self._seen[file.kind] = found
            if wanted and not found:
                # Gone again at once: looked at anew.
                del self._read[file.kind]
        return wanted != here or lost

    def _readable(self, file: SharedFile) -> dict[str, str] | None:
        try:
            here = file.read()
        except (OSError, ValueError, GrootError) as exc:
            if file.kind not in self._unreadable:
                self._unreadable.add(file.kind)
                log.warning("the %s here isn't shared until it can be read: %s", file.kind, exc)
            self._read[file.kind] = _signature(file)
            return None
        self._unreadable.discard(file.kind)
        return here

    def _set_agreed(self, conn: sqlite3.Connection, kind: str, values: Mapping[str, str]) -> None:
        conn.execute("DELETE FROM agreed WHERE kind = ?", (kind,))
        conn.executemany(
            "INSERT INTO agreed VALUES (?, ?, ?)", [(kind, k, v) for k, v in values.items()]
        )

    def _in_order(self, kind: str, values: Mapping[str, str]) -> dict[str, str]:
        added = self.db.stamps("shared") if self.db.attached() else {}

        def place(key: str) -> tuple[tuple[int, str], str]:
            return added.get(_key(kind, key), (0, "")), key

        return {key: values[key] for key in sorted(values, key=place)}

    def bring_back(self, earlier: Sequence[SharedFile]) -> set[str]:
        """Adds what earlier copies of the files hold and these don't. Which kinds changed."""
        changed = set()
        for before in earlier:
            file = self._files[before.kind]
            had = self._readable(before)
            with self._turn, exclusively(file.paths()[0]):
                here = self._readable(file)
                if not had or here is None or had.keys() <= here.keys():
                    continue
                file.write({**here, **{k: v for k, v in had.items() if k not in here}})
            changed.add(file.kind)
        return changed

    # How far the others are

    def note_read(self, device: str, has: Mapping[str, Cursor]) -> None:
        if has == self.read_by(device):
            return
        with self.db.writing() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO read_by VALUES (?, ?, ?, ?)",
                [(device, store, epoch, upto) for store, (epoch, upto) in has.items()],
            )

    def read_by(self, device: str) -> dict[str, Cursor]:
        with self.db.reading() as conn:
            rows = conn.execute("SELECT * FROM read_by WHERE device = ?", (device,)).fetchall()
        return {row["store"]: (row["epoch"], row["upto"]) for row in rows}

    # What was overwritten unseen

    def keep(self, lost: Sequence[Lost], *, at: str) -> None:
        """Keeps what the user may want back."""
        rows = [
            Kept(
                id=hashlib.sha256(
                    json.dumps(
                        [one.store, one.table, one.key, one.column, one.stamp, one.site]
                    ).encode()
                ).hexdigest()[:16],
                at=at,
                store=one.store,
                table=one.table,
                key=one.key,
                column=one.column,
                value=json.dumps(one.value, ensure_ascii=False),
                site=one.site,
            )
            for one in lost
            if one.value and (one.store != STORE or self._worth_keeping(one.key))
        ]
        if not rows:
            return
        with self.db.writing() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO kept VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(k.id, k.at, k.store, k.table, k.key, k.column, k.value, k.site) for k in rows],
            )

    def _worth_keeping(self, key: str) -> bool:
        kind, name = json.loads(key)
        file = self._files.get(kind)
        return file is not None and file.keeps(name)

    def kept(self) -> list[Kept]:
        with self.db.reading() as conn:
            rows = conn.execute("SELECT * FROM kept ORDER BY at DESC, id").fetchall()
        return [Kept(*row) for row in rows]

    def let_go(self, kept_id: str) -> None:
        with self.db.writing() as conn:
            conn.execute("DELETE FROM kept WHERE id = ?", (kept_id,))

    def erase(self, store: str, rows: Sequence[tuple[str, str]]) -> None:
        """What is deleted goes with everything that was kept of it."""
        if not rows:
            return
        with self.db.writing() as conn:
            conn.executemany(
                "DELETE FROM kept WHERE store = ? AND tbl = ? AND pk = ?",
                [(store, table, key) for table, key in rows],
            )

    def purge_kept(self, before: str) -> None:
        with self.db.writing() as conn:
            conn.execute("DELETE FROM kept WHERE at < ?", (before,))


def _key(kind: str, key: str) -> str:
    """The key of a row of `shared`, as SQLite writes it."""
    return json.dumps([kind, key], ensure_ascii=False, separators=(",", ":"))


def _values(conn: sqlite3.Connection, table: str, kind: str) -> dict[str, str]:
    rows = conn.execute(f"SELECT key, value FROM {table} WHERE kind = ?", (kind,))
    return {row["key"]: row["value"] for row in rows}


def _signature(file: SharedFile) -> _Signature:
    found = []
    for path in file.paths():
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        found.append((path.name, stat.st_mtime_ns, stat.st_size))
    return tuple(found)
