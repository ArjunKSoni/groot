"""Copies of what a device had before it shared it with others (`core/sync.py`).

One is made before anything of the others' arrives here, kept as long as the user has set, and
brought back with a click: what isn't here any more is added, and what is here stays. One also
undoes a joining that was cut short: until the device belongs with the others, a mark in the
backup says so, and which databases made way for theirs.
"""

import shutil
import sqlite3
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from groot.config import Settings
from groot.core.shared_files import shared_files
from groot.errors import DeviceError
from groot.storage.files import write_private
from groot.storage.shared import SharedStore
from groot.storage.sync import SyncedDatabase

FOLDER = "backups"
# Not brought back later: the others' settings count, and a key in it may be an old one.
SETTINGS = "settings-before.env"
WORKSPACE_FILES = "workspace-files"
UNFINISHED = "unfinished"


class Backups:
    def __init__(
        self,
        settings: Settings,
        databases: Mapping[str, SyncedDatabase],
        shared: SharedStore,
        *,
        env: Path,
        clock: Callable[[], datetime],
    ) -> None:
        self._settings = settings
        self._databases = databases
        self._shared = shared
        self._env = env
        self._clock = clock
        self._folder = settings.data_dir / FOLDER

    def all(self) -> list[Path]:
        """The latest first."""
        return sorted(self._folder.glob("*"), reverse=True)

    def make(self) -> Path:
        """A copy of what this device shares from now on, sign-ins aside."""
        folder = self._new_folder()
        folder.mkdir(mode=0o700, parents=True)
        for db in self._databases.values():
            copy = folder / db.path.name
            copy.touch(mode=0o600)
            with db.reading() as conn, closing(sqlite3.connect(copy)) as target:
                conn.backup(target)
        for path in (
            self._settings.profile_path,
            self._settings.rulebook_path,
            self._settings.added_servers_path,
        ):
            if path.exists():
                shutil.copyfile(path, folder / path.name)
                (folder / path.name).chmod(0o600)
        if self._settings.workspace_files.exists():
            shutil.copytree(self._settings.workspace_files, folder / WORKSPACE_FILES)
        return folder

    def delete(self) -> None:
        shutil.rmtree(self._folder, ignore_errors=True)

    def purge(self, before: datetime) -> None:
        for backup in self.all():
            if datetime.fromtimestamp(backup.stat().st_mtime, UTC) < before:
                shutil.rmtree(backup)

    def bring_back(self) -> set[str]:
        """Adds whatever any of them has and isn't here, as it was last. Which kinds of things
        changed."""
        if not self.all():
            raise DeviceError("there is no copy from before this device shared what it had")
        return set().union(*(self._bring_back(backup) for backup in self.all()))

    def _bring_back(self, backup: Path) -> set[str]:
        changed = {db for db, copy in self._copies(backup) if self._databases[db].bring_back(copy)}
        if (files := backup / WORKSPACE_FILES).exists():
            shutil.copytree(
                files, self._settings.workspace_files, copy_function=_if_new, dirs_exist_ok=True
            )
        there = shared_files(self._settings.model_copy(update={"data_dir": backup}), self._env)
        earlier = [file for file in there if file.paths()[0].exists()]
        return changed | self._shared.bring_back(earlier)

    # Joining others, whole or not at all

    def begin(self, backup: Path, making_way: Collection[str]) -> None:
        """This device is about to join others, and these databases are emptied for theirs."""
        (backup / UNFINISHED).write_text("\n".join(sorted(making_way)))

    def undo(self) -> None:
        """It didn't come to that: everything is as it was."""
        for mark in self._folder.glob(f"*/{UNFINISHED}"):
            names = mark.read_text().split()
            for name, copy in self._copies(mark.parent):
                if name in names:
                    self._databases[name].empty()
                    self._databases[name].bring_back(copy)
            if (settings := mark.parent / SETTINGS).exists():
                write_private(self._env, settings.read_text())
            self._settings.shared_settings_path.unlink(missing_ok=True)
            self._shared.start_over()
            mark.unlink()

    def finish(self) -> None:
        """This device belongs with the others."""
        for mark in self._folder.glob(f"*/{UNFINISHED}"):
            mark.unlink()

    # Below

    def _new_folder(self) -> Path:
        at = self._clock().astimezone(self._settings.tz).strftime("%Y-%m-%d-%H%M%S")
        there = {backup.name for backup in self.all()}
        names = (at if number == 1 else f"{at}-{number}" for number in range(1, len(there) + 2))
        return self._folder / next(name for name in names if name not in there)

    def _copies(self, backup: Path) -> Iterator[tuple[str, Path]]:
        """The databases in a backup, by name."""
        for name, db in self._databases.items():
            if (copy := backup / db.path.name).exists():
                yield name, copy


def _if_new(source: str, target: str) -> None:
    if not Path(target).exists():
        shutil.copyfile(source, target)
        Path(target).chmod(0o600)
