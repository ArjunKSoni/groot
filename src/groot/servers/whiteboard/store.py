"""The cards on the board, on disk: one owner-only SQLite file, owned by the board server.

A live card is kept as the tool it asks and what it asks it with, never what came back.
Migrations are append-only, as in storage/database.py.
"""

import json
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any

from groot.storage.database import upgrade

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE cards (
        id          TEXT PRIMARY KEY,
        face        TEXT NOT NULL,     -- what it shows (Face), as JSON
        previous    TEXT,              -- the face before the last change
        kept        INTEGER NOT NULL DEFAULT 0,
        created_at  TEXT NOT NULL,     -- UTC, so text order is time order
        changed_at  TEXT NOT NULL,
        down_at     TEXT               -- when it was taken down; NULL: it is up
    );
    """,
)


@dataclass(frozen=True)
class Face:
    """What a card shows: its own text, or what a tool returns when asked."""

    title: str
    body: str = ""
    live: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    view: str = "auto"
    fields: list[str] = field(default_factory=list)
    wide: bool = False


@dataclass(frozen=True)
class Card:
    id: str
    face: Face
    previous: Face | None
    # Whether it stays until the user takes it down.
    kept: bool
    created_at: datetime
    changed_at: datetime
    down_at: datetime | None = None

    def display(self, tz: tzinfo) -> dict[str, Any]:
        """Only what can be drawn from storage. A live result never goes on disk."""
        from groot.domain.board.markup import parse

        return {
            "id": self.id,
            "title": self.face.title,
            "kept": self.kept,
            "wide": self.face.wide,
            "changed": self.changed_at.astimezone(tz).isoformat(timespec="milliseconds"),
            "blocks": []
            if self.face.live
            else [block.model_dump(mode="json") for block in parse(self.face.body, strict=False)],
        }


_UP = (
    "WHERE down_at IS NULL ORDER BY kept DESC, CASE WHEN kept THEN created_at END,"
    " changed_at DESC, rowid DESC"
)


class BoardStore:
    def __init__(self, path: Path | None) -> None:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o600)
            path.chmod(0o600)
        self._conn = sqlite3.connect(path or ":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # What is dropped is gone from the disk too.
        self._conn.execute("PRAGMA secure_delete = ON")
        upgrade(self._conn, MIGRATIONS)

    def close(self) -> None:
        self._conn.close()

    def up(self) -> list[Card]:
        """The cards on the board: the kept ones first, each where it was put, then the
        others, the last changed first."""
        return self._read(self._conn, _UP)

    @staticmethod
    def preview(path: Path) -> list[Card]:
        """Read existing cards without creating, migrating or waiting for the database."""
        if not path.exists():
            return []
        with closing(
            sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0)
        ) as db:
            db.row_factory = sqlite3.Row
            return BoardStore._read(db, _UP)

    def get(self, card_id: str) -> Card | None:
        """The card with this id, one that was taken down included."""
        return next(iter(self._read(self._conn, "WHERE id = ?", card_id)), None)

    def add(self, face: Face, now: datetime, *, kept: bool) -> Card:
        card_id = secrets.token_hex(3)
        with self._conn:
            self._conn.execute(
                "INSERT INTO cards (id, face, kept, created_at, changed_at) VALUES (?, ?, ?, ?, ?)",
                (card_id, _json(face), kept, _utc(now), _utc(now)),
            )
        return self._kept(card_id)

    def change(self, card: Card, face: Face, now: datetime, *, kept: bool) -> Card:
        """Gives a card a new face, and puts it up if it was down."""
        with self._conn:
            self._conn.execute(
                "UPDATE cards SET face = ?, previous = ?, kept = ?, changed_at = ?, down_at = NULL"
                " WHERE id = ?",
                (_json(face), _json(card.face), kept, _utc(now), card.id),
            )
        return self._kept(card.id)

    def unchange(self, card: Card) -> None:
        """Takes the last change back as if it had never been: a new card is gone."""
        with self._conn:
            if card.previous is None:
                self._conn.execute("DELETE FROM cards WHERE id = ?", (card.id,))
            else:
                self._conn.execute(
                    "UPDATE cards SET face = previous, previous = NULL WHERE id = ?", (card.id,)
                )

    def keep(self, card_id: str, *, kept: bool) -> None:
        with self._conn:
            self._conn.execute("UPDATE cards SET kept = ? WHERE id = ?", (kept, card_id))

    def take_down(self, card_ids: list[str], now: datetime) -> None:
        with self._conn:
            self._conn.executemany(
                "UPDATE cards SET down_at = ? WHERE id = ? AND down_at IS NULL",
                [(_utc(now), card_id) for card_id in card_ids],
            )

    def put_back(self, card_id: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE cards SET down_at = NULL WHERE id = ?", (card_id,))

    def last_down(self) -> list[Card]:
        """What was taken down last, together."""
        return self._read(self._conn, "WHERE down_at = (SELECT max(down_at) FROM cards)")

    def purge(self, *, down_before: datetime, changed_before: datetime) -> int:
        """Drops for good what was taken down, or not kept nor changed, since long ago."""
        with self._conn:
            cursor = self._conn.execute(
                "DELETE FROM cards WHERE down_at < ? OR (kept = 0 AND changed_at < ?)",
                (_utc(down_before), _utc(changed_before)),
            )
        return cursor.rowcount

    def _kept(self, card_id: str) -> Card:
        return self._read(self._conn, "WHERE id = ?", card_id)[0]

    @staticmethod
    def _read(db: sqlite3.Connection, where: str, *params: str) -> list[Card]:
        return [
            Card(
                id=row["id"],
                face=Face(**json.loads(row["face"])),
                previous=Face(**json.loads(row["previous"])) if row["previous"] else None,
                kept=bool(row["kept"]),
                created_at=datetime.fromisoformat(row["created_at"]),
                changed_at=datetime.fromisoformat(row["changed_at"]),
                down_at=datetime.fromisoformat(row["down_at"]) if row["down_at"] else None,
            )
            for row in db.execute(f"SELECT * FROM cards {where}", params)
        ]


def _json(face: Face) -> str:
    return json.dumps(vars(face), ensure_ascii=False)


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")
