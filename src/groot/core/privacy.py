"""What Groot keeps about the user, for how long, and deleting it: Settings → Privacy.

Counts and dates only: nothing kept is ever part of the listing. A deletion is
the user's own click, never a tool the model can call.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from groot.config import Settings
from groot.core.memories import Memories
from groot.core.workspaces import Workspaces
from groot.errors import GrootError
from groot.storage.journal import Journal
from groot.storage.trace import Trace, trace_extent

type Deletable = Literal["journal", "trace"]


@dataclass(frozen=True)
class Kept:
    id: str
    title: str
    what: str
    # The file it is in, and how long it stays, in words.
    where: str
    kept_for: str
    # How many there are and the day of the oldest, where that can be counted.
    count: int | None = None
    oldest: str | None = None
    # What deleting it all does, to be read before saying yes. Empty: not from here.
    deleting: str = ""


class Privacy:
    def __init__(
        self,
        settings: Settings,
        memories: Memories,
        workspaces: Workspaces,
        journal: Journal | None,
        trace: Trace,
        forget_conversation: Callable[[], None],
    ) -> None:
        self._settings = settings
        self._memories = memories
        self._workspaces = workspaces
        self._journal = journal
        self._trace = trace
        self._forget_conversation = forget_conversation

    async def listing(self) -> list[Kept]:
        settings = self._settings
        return [
            Kept(
                "memory",
                "Facts about you",
                "What you told Groot to remember, and what it learned from your own words.",
                str(settings.profile_path),
                "Until you forget them, one by one, in Settings → Memory.",
                count=len(await self._memories.learned()),
            ),
            await self._workspace_kept(),
            self._journal_kept(),
            self._trace_kept(),
            Kept(
                "tasks",
                "Finished tasks",
                "What you asked for and the notes Groot took while doing it.",
                str(settings.tasks_path),
                _days(settings.task_retention_days),
            ),
            Kept(
                "mail",
                "Mail alerts and proposed changes",
                "Which messages you were alerted to, and the changes Groot proposed.",
                str(settings.db_path),
                _days(settings.retention_days),
            ),
        ]

    async def delete(self, kind: Deletable) -> None:
        """Deletes all of one kind, for good."""
        if kind == "journal":
            if self._journal is not None:
                self._journal.clear()
            # What the running conversation carries is part of what was remembered.
            self._forget_conversation()
            return
        if self._settings.trace_enabled:
            if not await asyncio.to_thread(self._trace.clear):
                raise GrootError("the timeline could not be deleted; try again")
            return
        # Off, so nothing has it open: what an earlier time left goes with its file.
        for file in self._settings.data_dir.glob(f"{self._settings.trace_db_path.name}*"):
            file.unlink(missing_ok=True)

    async def _workspace_kept(self) -> Kept:
        on = self._workspaces.on
        spaces = await self._workspaces.listing() if on else []
        return Kept(
            "workspace",
            "Documents in your workspaces",
            "Your notes and research, agents' reports, and copies of the files you added.",
            str(self._settings.workspace_path),
            "Until you delete them, in Settings → Workspace.",
            count=sum(len(space["documents"]) for space in spaces) if on else None,
        )

    def _journal_kept(self) -> Kept:
        settings = self._settings
        count, oldest = (0, None) if self._journal is None else self._journal.extent()
        # Its answers may repeat mail, so it never outlives the mail records.
        days = min(settings.journal_days, settings.retention_days)
        return Kept(
            "journal",
            "Past conversations",
            "Each question and answer in two short lines, with secrets taken out, so Groot "
            "knows what came before.",
            str(settings.journal_path),
            _days(days) if self._journal is not None else "Not kept: it is turned off.",
            count=count,
            oldest=_day(oldest, settings),
            deleting="Groot forgets every past conversation, and the one you are in. "
            "Facts about you stay."
            if count
            else "",
        )

    def _trace_kept(self) -> Kept:
        settings = self._settings
        count, oldest = trace_extent(settings.trace_db_path)
        if settings.trace_enabled:
            kept_for = _days(settings.trace_retention_days)
        elif count:
            kept_for = "Turned off, but these older ones stay until you delete them."
        else:
            kept_for = "Not kept: it is turned off."
        return Kept(
            "trace",
            "Timeline",
            "Your questions, the replies and each step, with secrets taken out, for Logs.",
            str(settings.trace_db_path),
            kept_for,
            count=count,
            oldest=_day(oldest, settings),
            deleting="The Logs window's timeline is emptied. Past conversations and facts "
            "about you stay."
            if count
            else "",
        )


def _days(days: int) -> str:
    return f"{days} day{'' if days == 1 else 's'}, then deleted."


def _day(at: float | None, settings: Settings) -> str | None:
    return None if at is None else datetime.fromtimestamp(at, settings.tz).date().isoformat()
