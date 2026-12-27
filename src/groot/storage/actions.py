"""Pending actions: writes the model proposed, waiting for your confirmation."""

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from groot.domain.permissions import PermissionLevel


class ActionStatus(StrEnum):
    PENDING = "pending"
    EXECUTING = "executing"
    EXECUTED = "executed"
    FAILED = "failed"
    REJECTED = "rejected"
    EXPIRED = "expired"


@dataclass(frozen=True)
class PendingAction:
    id: str
    created_at: datetime
    request_id: str
    tool: str
    arguments: dict[str, Any]
    permission: PermissionLevel
    tainted: bool  # proposed in a run that had read untrusted content
    status: ActionStatus
    result: str | None = None
    decided_at: datetime | None = None
    # The user's device that proposed it, by the name its data goes by.
    device: str = ""

    def describe(self) -> str:
        """The exact action, shown in full."""
        args = json.dumps(self.arguments, indent=2, ensure_ascii=False, sort_keys=True)
        return f"{self.tool} ({self.permission.value})\n{args}"


class ActionStore:
    def __init__(self, conn: sqlite3.Connection, *, device: str = "") -> None:
        self._conn = conn
        self.device = device
        if device:
            with conn:
                # From before proposals said so.
                conn.execute("UPDATE pending_actions SET device = ? WHERE device = ''", (device,))

    def propose(
        self,
        *,
        request_id: str,
        tool: str,
        arguments: dict[str, Any],
        permission: PermissionLevel,
        tainted: bool,
        now: datetime,
    ) -> PendingAction:
        action = PendingAction(
            id=secrets.token_hex(4),
            created_at=now,
            request_id=request_id,
            tool=tool,
            arguments=arguments,
            permission=permission,
            tainted=tainted,
            status=ActionStatus.PENDING,
            device=self.device,
        )
        with self._conn:
            self._conn.execute(
                "INSERT INTO pending_actions (id, created_at, request_id, tool, arguments, "
                "permission, tainted, status, device) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    action.id,
                    now.isoformat(),
                    request_id,
                    tool,
                    json.dumps(arguments, sort_keys=True),
                    permission.value,
                    int(tainted),
                    action.status.value,
                    action.device,
                ),
            )
        return action

    def get(self, action_id: str) -> PendingAction | None:
        row = self._conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?", (action_id,)
        ).fetchone()
        return _from_row(row) if row else None

    def pending(self) -> list[PendingAction]:
        rows = self._conn.execute(
            "SELECT * FROM pending_actions WHERE status = ? ORDER BY created_at",
            (ActionStatus.PENDING.value,),
        ).fetchall()
        return [_from_row(r) for r in rows]

    def confirmed_since(self, cutoff: datetime) -> list[PendingAction]:
        """Writes the user confirmed, those that failed included, oldest first."""
        rows = self._conn.execute(
            "SELECT * FROM pending_actions WHERE status IN (?, ?) AND decided_at >= ? "
            "ORDER BY decided_at",
            (ActionStatus.EXECUTED.value, ActionStatus.FAILED.value, cutoff.isoformat()),
        ).fetchall()
        return [_from_row(r) for r in rows]

    def decide(
        self,
        action_id: str,
        status: ActionStatus,
        now: datetime,
        result: str | None = None,
        *,
        expected: ActionStatus = ActionStatus.PENDING,
    ) -> bool:
        """Claim or finish an action only if its status still matches."""
        with self._conn:
            cursor = self._conn.execute(
                "UPDATE pending_actions SET status = ?, decided_at = ?, result = ? "
                "WHERE id = ? AND status = ?",
                (status.value, now.isoformat(), result, action_id, expected.value),
            )
        return cursor.rowcount == 1

    def claim(self, action_id: str, now: datetime) -> bool:
        """Takes on what was confirmed on another device. False when it was before."""
        with self._conn:
            cursor = self._conn.execute(
                "INSERT OR IGNORE INTO begun_for_others (action, at) VALUES (?, ?)",
                (action_id, now.isoformat()),
            )
        return cursor.rowcount == 1

    def purge(self, before: datetime) -> int:
        with self._conn:
            self._conn.execute(
                "DELETE FROM begun_for_others WHERE action NOT IN (SELECT id FROM pending_actions)"
            )
            cursor = self._conn.execute(
                "DELETE FROM pending_actions WHERE created_at < ?", (before.isoformat(),)
            )
        return cursor.rowcount


def _from_row(row: sqlite3.Row) -> PendingAction:
    return PendingAction(
        id=row["id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        request_id=row["request_id"],
        tool=row["tool"],
        arguments=json.loads(row["arguments"]),
        permission=PermissionLevel(row["permission"]),
        tainted=bool(row["tainted"]),
        status=ActionStatus(row["status"]),
        result=row["result"],
        decided_at=datetime.fromisoformat(row["decided_at"]) if row["decided_at"] else None,
        device=row["device"],
    )
