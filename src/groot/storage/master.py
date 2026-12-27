"""Who looks after what must happen once, as far as this device knows (core/master.py)."""

import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class MasterState:
    # Counts up with each device that takes over: the higher one is right.
    term: int = 0
    # The name the master's data goes by. Empty: nobody yet.
    holder: str = ""
    # Whether another device may have renewed a sign-in without this one knowing.
    stale: bool = False
    # Whether another one was the master meanwhile, so that this may well be so.
    overtaken: bool = False
    # Those it has the newest of all the same: the user signed in just now.
    fresh: frozenset[str] = frozenset()
    # Who was there while this device was the master, and may have taken over since.
    witnesses: frozenset[str] = frozenset()


class MasterStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def read(self) -> MasterState:
        row = self._conn.execute("SELECT * FROM master").fetchone()
        if row is None:
            return MasterState()
        return MasterState(
            row["term"],
            row["holder"],
            bool(row["stale"]),
            bool(row["overtaken"]),
            frozenset(json.loads(row["fresh"])),
            frozenset(json.loads(row["witnesses"])),
        )

    def keep(self, state: MasterState) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO master"
                " (id, term, holder, stale, overtaken, fresh, witnesses)"
                " VALUES (1, ?, ?, ?, ?, ?, ?)",
                (
                    state.term,
                    state.holder,
                    state.stale,
                    state.overtaken,
                    json.dumps(sorted(state.fresh)),
                    json.dumps(sorted(state.witnesses)),
                ),
            )
