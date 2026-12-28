"""The user's other devices, and the keys that were taken off the list."""

import json
import sqlite3
from datetime import datetime

from groot.domain.devices import About, Device

# Stands for this device, once the user has removed it from the others.
_THIS = "this"


class DeviceStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def listed(self) -> list[Device]:
        rows = self._conn.execute(
            "SELECT * FROM devices WHERE removed_at IS NULL ORDER BY added_at, id"
        )
        return [_device(row) for row in rows]

    def find(self, device: str) -> Device | None:
        row = self._conn.execute(
            "SELECT * FROM devices WHERE id = ? AND removed_at IS NULL", (device,)
        ).fetchone()
        return _device(row) if row else None

    def removed(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT id FROM devices WHERE removed_at IS NOT NULL AND id != ?", (_THIS,)
        )
        return [row["id"] for row in rows]

    def is_removed(self, device: str) -> bool:
        found = self._conn.execute(
            "SELECT 1 FROM devices WHERE id = ? AND removed_at IS NOT NULL", (device,)
        )
        return found.fetchone() is not None

    def put(self, device: Device) -> None:
        """Adds it, or keeps what it now says of itself. Never brings a removed one back."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO devices (id, about, added_at, seen_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET about = excluded.about,"
                " seen_at = COALESCE(excluded.seen_at, seen_at) WHERE removed_at IS NULL",
                (
                    device.id,
                    device.model_dump_json(include=set(About.model_fields)),
                    device.added_at.isoformat(),
                    device.seen_at.isoformat() if device.seen_at else None,
                ),
            )

    def remove(self, device: str, now: datetime) -> None:
        """For good. Only its key is kept, so that it is known when it calls."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO devices (id, about, added_at, removed_at) VALUES (?, '{}', ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET about = '{}', seen_at = NULL,"
                " removed_at = COALESCE(removed_at, excluded.removed_at)",
                (device, now.isoformat(), now.isoformat()),
            )

    def told(self, device: str, now: datetime) -> None:
        """A removed device knows of it."""
        with self._conn:
            self._conn.execute(
                "UPDATE devices SET told_at = ?"
                " WHERE id = ? AND removed_at IS NOT NULL AND told_at IS NULL",
                (now.isoformat(), device),
            )

    def any_untold(self, since: datetime) -> bool:
        """Whether one that was removed after `since` hasn't heard of it."""
        rows = self._conn.execute(
            "SELECT removed_at FROM devices WHERE removed_at IS NOT NULL AND told_at IS NULL"
        )
        return any(datetime.fromisoformat(row["removed_at"]) > since for row in rows)

    def was_removed(self) -> bool:
        """Whether the user removed this device from the others, and it hasn't been with any
        since."""
        return self.is_removed(_THIS)

    def note_was_removed(self, now: datetime | None) -> None:
        """None: that is over."""
        if now is None:
            with self._conn:
                self._conn.execute("DELETE FROM devices WHERE id = ?", (_THIS,))
        else:
            self.remove(_THIS, now)
            self.told(_THIS, now)

    def forget_all(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM devices")
            self._conn.execute("DELETE FROM device_places")

    # In which order they become master

    def note_added(self, here: str, at: datetime | None) -> None:
        """When a device was added; None for the one where it began."""
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO device_places (here, added_at) VALUES (?, ?)",
                (here, at.isoformat() if at else None),
            )

    def places(self) -> dict[str, tuple[int | None, str | None]]:
        """Of each device, by the name its data goes by: its place and when it was added."""
        rows = self._conn.execute("SELECT here, place, added_at FROM device_places")
        return {row["here"]: (row["place"], row["added_at"]) for row in rows}

    def set_places(self, order: list[str]) -> None:
        with self._conn:
            self._conn.executemany(
                "INSERT INTO device_places (here, place) VALUES (?1, ?2)"
                " ON CONFLICT (here) DO UPDATE SET place = ?2",
                [(here, place) for place, here in enumerate(order, start=1)],
            )


def _device(row: sqlite3.Row) -> Device:
    return Device(
        **json.loads(row["about"]),
        id=row["id"],
        added_at=datetime.fromisoformat(row["added_at"]),
        seen_at=datetime.fromisoformat(row["seen_at"]) if row["seen_at"] else None,
    )
