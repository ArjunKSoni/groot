"""One set of data on all of the user's devices.

Every device has a full copy and reads only that. A change is made here at once, and the
others are told that there is something new; each asks for what it doesn't have yet
(`storage/sync.py`), from any device that is there. So a device that was away catches up
from whoever it meets first, and nothing ever waits for the network.

With one device none of this runs. What goes over the line is only read by the user's own
devices (`core/devices.py`), and nothing of it is ever logged: names of databases and counts.
"""

import asyncio
import base64
import logging
import shutil
import sqlite3
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from json import loads
from pathlib import Path
from typing import Any, Literal, TypeAlias

from pydantic import ValidationError

from groot.config import Settings
from groot.core.devices import Devices
from groot.core.shared_files import PROFILE, SIGN_INS, renewed_as
from groot.domain.devices import Follower, Hello, Message
from groot.domain.sync import Cursor, Page
from groot.errors import DeviceCopied, DeviceError, DeviceUnreachable, SyncError
from groot.settings_catalog import banners, change
from groot.shared_settings import checked, move_back, move_out, only_here
from groot.storage.shared import STORE, Kept, SharedStore
from groot.storage.sync import Lost, SyncedDatabase, size_of
from groot.storage.this_device import another_device

log = logging.getLogger(__name__)

# What a device that joins does with what it already has: brings it along, or lets it go.
Joining: TypeAlias = Literal["add", "replace"]

PULL, NEWS, FILE = "pull", "news", "file"
# Seconds between two looks for changes, while another device is there, and how many times
# longer it takes while none is.
LOOK_EVERY = 0.5
ALONE_FOR_NOW = 10
# Seconds an answer may take, and how long a device is left alone that was just asked.
PULL_SECONDS = 90.0
NEWS_SECONDS = 5.0
ASK_AGAIN_AFTER = timedelta(seconds=9)
# About how much one answer holds, in bytes, and how much of a file.
REPLY_BYTES = 400_000
FILE_CHUNK = 1_000_000
NOTEBOOK, JOURNAL, TRACE = "notebook", "journal", "trace"
BACKUPS = "backups"
# Where what the user said or asked for is, so that a device with nothing in it is new.
OF_THE_USER = {
    "todos": "todos",
    "reminders": "reminders",
    NOTEBOOK: "entries",
    "toolbox": "tools",
    JOURNAL: "entries",
}
NEEDS_UPDATE = "it has another version of Groot; update both to share data again"


@dataclass(frozen=True)
class KeptText:
    """What a later change on another device replaced, as the user sees it."""

    id: str
    at: str
    # What kind of thing it was, by the name of its database or file.
    of: str
    text: str
    # The name of the device it was written on.
    by: str


class Sync(Follower):
    def __init__(
        self,
        settings: Settings,
        devices: Devices,
        databases: Sequence[SyncedDatabase],
        shared: SharedStore,
        *,
        env: Path,
        make: Callable[[], None] = lambda: None,
        changed: Callable[[str], None] = lambda name: None,
        restart: Callable[[], None],
        clock: Callable[[], datetime],
        look_every: float = LOOK_EVERY,
    ) -> None:
        """`make` makes every database that isn't there yet, and brings the others up to
        date: those of a server that is off are the same everywhere too."""
        self._settings = settings
        self._make = make
        self._devices = devices
        self._shared = shared
        self._env = env
        self._databases = {STORE: shared.db} | {db.name: db for db in databases}
        # Told what kind of thing came from another device.
        self.changed = changed
        self._restart = restart
        self._clock = clock
        self._look_every = look_every
        self._site = devices.here
        self._attaching = asyncio.Lock()
        self._attached = False
        self._newcomer: Joining | None = None
        self._had_timers = False
        self._shape = ""
        self._apart: set[str] = set()
        self._looking: asyncio.Task[None] | None = None
        # Of each device: what is being asked of it, whether it has news meanwhile, and when
        # it was last asked.
        self._pulls: dict[str, asyncio.Task[None]] = {}
        # One at a time from each: whoever waits for it then has all of it, files included.
        self._turns: dict[str, asyncio.Lock] = {}
        self._news_from: set[str] = set()
        self._asked: dict[str, datetime] = {}
        # Up to where the others were told of changes, and deletions were followed up. Two
        # marks: what is made here while another device's changes are taken in is still news.
        self._told: dict[str, int] = {}
        self._swept: dict[str, int] = {}
        self._beside: set[asyncio.Task[Any]] = set()
        devices.followers.append(self)
        devices.answers |= {
            PULL: self._answer_pull,
            NEWS: self._answer_news,
            FILE: self._answer_file,
        }

    # The service's side

    async def start(self) -> None:
        """Goes on where it was. Alone, the databases are as if there had never been others."""
        if self._devices.others():
            await self._ready()
        else:
            await asyncio.to_thread(self._detach)

    async def close(self) -> None:
        tasks = [*self._pulls.values(), *self._beside]
        if self._looking is not None:
            tasks.append(self._looking)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for db in self._databases.values():
            db.close()

    # What the user does

    async def join(self, code: str, how: Joining) -> None:
        """Joins other devices, with a copy of what is here put aside first."""
        self._newcomer = how
        self._had_timers = checked(self._env).scheduler_enabled
        try:
            device = await self._devices.join(code, self._prepare)
            await self._first_copy(device)
        except DeviceCopied as exc:
            await asyncio.to_thread(another_device, self._settings.data_dir)
            self._restart()
            raise DeviceCopied(
                f"{exc}. It has one of its own now, and Groot starts again: use the code once "
                "more in a few seconds"
            ) from None
        finally:
            self._newcomer = None

    async def has_data(self) -> bool:
        """Whether anything of the user's is on this device yet."""
        return await asyncio.to_thread(self._has_data)

    def _has_data(self) -> bool:
        return self._shared.holds(PROFILE) or any(
            db.holds(OF_THE_USER[name])
            for name, db in self._databases.items()
            if name in OF_THE_USER
        )

    async def id(self) -> str:
        return await self._devices.id()

    async def catch_up(self) -> None:
        """Gets what the others that are there have and this device doesn't."""
        await asyncio.gather(*(self.fetch(device.id) for device in self._devices.live()))

    async def fetch(self, device: str) -> None:
        """The same from one of them."""
        self._pull_soon(device)
        await asyncio.wait({self._pulls[device]})

    async def take_in(self) -> None:
        """Has what was just written to a file ready for the others."""
        await asyncio.to_thread(self._shared.look, now=True)

    def apart(self) -> set[str]:
        """The devices that share no data for now, having another version of Groot."""
        return set(self._apart)

    def cleared(self, store: str) -> None:
        """The user deleted all of a database here."""
        if self._attached:
            db = self._databases[store]
            self._shared.note_read(self._site, {store: (db.epoch(), db.upto())})

    def still_have(self, store: str) -> list[str]:
        """The names of the devices that have yet to hear that the user deleted all of a
        database here."""
        if not self._attached or store not in self._databases:
            return []
        epoch, upto = self._shared.read_by(self._site).get(store, ("", 0))
        if epoch != self._databases[store].epoch():
            return []
        read = {d.name: self._shared.read_by(d.id).get(store) for d in self._devices.others()}
        return [name for name, at in read.items() if at is None or at[0] != epoch or at[1] < upto]

    def backups(self) -> list[Path]:
        """What was here before this device joined others, the latest first."""
        return sorted((self._settings.data_dir / BACKUPS).glob("*"), reverse=True)

    async def purge(self, now: datetime, retention: timedelta) -> None:
        """Drops what was kept or backed up longer ago than that."""
        await asyncio.to_thread(self._purge, now, retention)

    def _purge(self, now: datetime, retention: timedelta) -> None:
        before = now - retention
        self._shared.purge_kept(before.astimezone(UTC).isoformat())
        for backup in self.backups():
            if datetime.fromtimestamp(backup.stat().st_mtime, UTC) < before:
                shutil.rmtree(backup)

    def delete_backups(self) -> None:
        shutil.rmtree(self._settings.data_dir / BACKUPS, ignore_errors=True)

    def shares(self) -> bool:
        """Whether there are other devices to share with."""
        return self._attached

    def kept(self) -> list[KeptText]:
        """What later changes replaced unseen, the latest first. A short read, on the event
        loop, where the devices are known."""
        return [
            KeptText(
                id=kept.id,
                at=kept.at,
                of=_kind(kept),
                text=_text(kept),
                by=self._devices.name_of(kept.site),
            )
            for kept in self._shared.kept()
        ]

    async def put_back(self, kept_id: str) -> None:
        """Writes a replaced text again, as if the user had just written it."""
        kept = next((one for one in self._shared.kept() if one.id == kept_id), None)
        if kept is None:
            raise DeviceError("that is no longer kept")
        lost = Lost(kept.store, kept.table, kept.key, kept.column, loads(kept.value), 0, kept.site)
        if not await asyncio.to_thread(self._databases[kept.store].put_back, lost):
            raise DeviceError("what it was part of has been deleted")
        await asyncio.to_thread(self._shared.let_go, kept_id)
        for name in await asyncio.to_thread(self._in_files, [kept.store]):
            self.changed(name)

    # Who comes and goes

    def heard(self, device: str, hello: Hello) -> None:
        if self._newcomer is not None:
            # It is about to get everything (`join`).
            return
        asked = self._asked.get(device)
        if asked is None or not timedelta() <= self._clock() - asked < ASK_AGAIN_AFTER:
            self._pull_soon(device)

    def dropped(self, device: str) -> None:
        self._apart.discard(device)
        self._turns.pop(device, None)
        self._asked.pop(device, None)
        if (pull := self._pulls.pop(device, None)) is not None:
            pull.cancel()

    async def left(self) -> None:
        # The others go on with the sign-ins: two that renew one would end it.
        await self._stop_looking()
        await asyncio.to_thread(self._detach)
        await asyncio.to_thread(self._shared.forget_files, SIGN_INS)

    async def alone(self) -> None:
        await self._stop_looking()
        await asyncio.to_thread(self._detach)

    async def removed(self) -> None:
        """The user took this device off the list: what was shared is erased here."""
        await self._stop_looking()
        await asyncio.to_thread(self._erase)
        self._restart()

    # Getting ready

    async def _prepare(self) -> None:
        """What a newcomer does before anything of the others reaches it."""
        await asyncio.to_thread(self._back_up)
        await self._ready()

    async def _ready(self) -> None:
        async with self._attaching:
            if not self._attached:
                await asyncio.to_thread(self._attach)
                self._attached = True
            if self._looking is None:
                self._looking = asyncio.create_task(self._look_forever())

    def _attach(self) -> None:
        newcomer = self._newcomer is not None
        self._make()
        move_out(
            self._env,
            self._settings.shared_settings_path,
            backup=self._backup_folder() / "settings-before.env",
            newcomer=newcomer,
        )
        for name, db in self._databases.items():
            if self._newcomer == "replace" and name != STORE:
                db.empty()
            if name != STORE:
                db.attach(self._site, newcomer=newcomer)
        self._shared.start(self._site, newcomer=newcomer, replace=self._newcomer == "replace")
        if self._newcomer == "replace":
            shutil.rmtree(self._settings.workspace_files, ignore_errors=True)
        self._shape = "-".join(f"{name}:{db.shape()}" for name, db in self._databases.items())
        self._told = {name: db.upto() for name, db in self._databases.items()}
        # From the start: Groot may have stopped before it was done with that.
        self._swept = dict.fromkeys(self._databases, 0)
        for name in self._databases:
            self._sweep(name)

    def _detach(self) -> None:
        self._attached = False
        for db in self._databases.values():
            if db.attached():
                db.detach()
        move_back(self._env, self._settings.shared_settings_path)

    def _erase(self) -> None:
        self._attached = False
        self._shared.forget_files()
        for db in self._databases.values():
            db.empty()
        shutil.rmtree(self._settings.workspace_files, ignore_errors=True)

    async def _stop_looking(self) -> None:
        looking, self._looking = self._looking, None
        if looking is not None:
            looking.cancel()
            await asyncio.gather(looking, return_exceptions=True)

    def _back_up(self) -> None:
        """A copy of what this device shares from now on, sign-ins aside."""
        folder = self._backup_folder()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for db in self._databases.values():
            if db.name != STORE:
                copy = folder / db.path.name
                copy.touch(mode=0o600)
                with db.reading() as conn:
                    target = sqlite3.connect(copy)
                    conn.backup(target)
                    target.close()
        for path in (
            self._settings.profile_path,
            self._settings.rulebook_path,
            self._settings.added_servers_path,
        ):
            if path.exists():
                shutil.copyfile(path, folder / path.name)
                (folder / path.name).chmod(0o600)
        if self._settings.workspace_files.exists():
            shutil.copytree(self._settings.workspace_files, folder / "workspace-files")

    def _backup_folder(self) -> Path:
        at = self._clock().astimezone(self._settings.tz)
        return self._settings.data_dir / BACKUPS / at.strftime("%Y-%m-%d-%H%M%S")

    async def _first_copy(self, device: str) -> None:
        try:
            await self._pull(device)
        except DeviceUnreachable:
            # It goes on by itself when they next meet.
            log.warning("the first copy broke off; the rest comes when the devices meet")
        if device in self._apart:
            raise DeviceError(f"joined, but no data is shared: {NEEDS_UPDATE}")
        if self._had_timers and not checked(self._env).scheduler_enabled:
            await asyncio.to_thread(change, self._env, "scheduler_enabled", "true")
            await asyncio.to_thread(self._shared.start, self._site)
        if any(device.shows for device in self._devices.others()):
            await asyncio.to_thread(self._show_too)
        # What this one brought along.
        await self._send_news(device)
        self._restart()

    def _show_too(self) -> None:
        """The others show notifications, so this one does, unless the user has said here
        whether it does."""
        name = "notify_channel"
        if not only_here(self._env, name):
            change(self._env, name, banners())

    # Noticing changes here

    async def _look_forever(self) -> None:
        while True:
            # Also while nobody is there: an edit counts from when it is noticed.
            there = bool(self._devices.live())
            await asyncio.sleep(self._look_every * (1 if there else ALONE_FOR_NOW))
            try:
                news, sign_ins = await asyncio.to_thread(self._look)
                for kind in sign_ins:
                    for follower in self._devices.followers:
                        follower.signed_in(kind)
                if news:
                    self._tell()
            except (SyncError, sqlite3.Error, OSError) as exc:
                log.warning("changes here couldn't be read: %s", exc)
            except Exception:
                log.exception("looking for changes failed")

    def _look(self) -> tuple[bool, set[str]]:
        """Whether anything changed here since the last look, by anyone, and by what names
        the sign-ins are renewed that are new here."""
        self._shared.look()
        news = False
        for name, db in self._databases.items():
            upto = db.upto()
            if upto != self._told[name]:
                news = True
                self._told[name] = upto
                self._sweep(name)
        edited = (renewed_as(kind, key) for kind, key in self._shared.edited())
        return news, {sign_in for sign_in in edited if sign_in}

    def _sweep(self, name: str) -> None:
        """What was deleted takes with it all that was kept of it."""
        db = self._databases[name]
        upto = db.upto()
        self._shared.erase(name, db.deleted(self._swept[name]))
        self._swept[name] = upto

    def _tell(self) -> None:
        for device in self._devices.live():
            self._do(self._send_news(device.id))

    async def _send_news(self, device: str) -> None:
        try:
            await self._devices.ask(device, {"ask": NEWS}, wait=NEWS_SECONDS)
        except DeviceError:
            # It asks by itself once it is back, and is asked at once.
            self._asked.pop(device, None)

    # Asking the others

    def _pull_soon(self, device: str) -> None:
        going = self._pulls.get(device)
        if going is not None and not going.done():
            self._news_from.add(device)
            return
        self._pulls[device] = asyncio.create_task(self._pull_quietly(device))

    async def _pull_quietly(self, device: str) -> None:
        while True:
            self._news_from.discard(device)
            try:
                await self._pull(device)
            except DeviceUnreachable:
                self._asked.pop(device, None)
                return
            except (DeviceError, SyncError, sqlite3.Error, OSError) as exc:
                log.warning("device %s: its changes couldn't be taken: %s", device[:8], exc)
                return
            except Exception:
                log.exception("device %s: taking its changes failed", device[:8])
                return
            if device not in self._news_from:
                return

    async def _pull(self, device: str) -> None:
        """Gets all that `device` has and this one doesn't."""
        async with self._turns.setdefault(device, asyncio.Lock()):
            await self._get_all(device)

    async def _get_all(self, device: str) -> None:
        await self._ready()
        self._asked[device] = self._clock()
        more = True
        while more:
            at = await asyncio.to_thread(self._cursors, device)
            reply = await self._devices.ask(
                device, {"ask": PULL, "shape": self._shape, "at": at}, wait=PULL_SECONDS
            )
            if not self._same_shape(device, reply):
                return
            pages, has = _read_pages(reply.get("pages")), _read_cursors(reply.get("has"))
            await asyncio.to_thread(self._shared.note_read, device, has)
            for name in await asyncio.to_thread(self._take, device, pages, has):
                self.changed(name)
            more = bool(reply.get("more"))
        for follower in self._devices.followers:
            follower.caught_up(device)
        await self._get_files(device)

    def _same_shape(self, device: str, message: Message) -> bool:
        if message.get("shape") == self._shape:
            self._apart.discard(device)
            return True
        if device not in self._apart:
            log.warning("device %s shares no data: %s", device[:8], NEEDS_UPDATE)
            self._apart.add(device)
        return False

    def _cursors(self, device: str) -> dict[str, Cursor]:
        return {name: db.cursor(device) for name, db in self._databases.items()}

    def _take(self, device: str, pages: dict[str, Page], has: dict[str, Cursor]) -> list[str]:
        """Writes what came. The databases that changed."""
        changed: list[str] = []
        for name, page in pages.items():
            db = self._databases.get(name)
            if db is None:
                raise SyncError(f"there is no shared {name[:40]!r} here")
            folders = self._folders() if name == NOTEBOOK else set()
            keep = partial(self._shared.keep, at=self._clock().astimezone(UTC).isoformat())
            came = db.apply(device, page, peer_has=has.get(name, ("", 0)), keep=keep)
            self._sweep(name)
            if name == NOTEBOOK:
                for gone in folders - self._folders():
                    shutil.rmtree(self._settings.workspace_files / gone, ignore_errors=True)
            if came.tables:
                changed.append(name)
        return self._in_files(changed)

    def _in_files(self, changed: list[str]) -> list[str]:
        """What changed, by the kinds of files where it is one of those, once written."""
        if STORE not in changed:
            return changed
        kinds = self._shared.write_files()
        return [*(name for name in changed if name != STORE), *sorted(kinds)]

    # What the others ask

    async def _answer_pull(self, device: str, message: Message) -> Message:
        await self._ready()
        if not self._same_shape(device, message):
            return {"shape": self._shape}
        at = _read_cursors(message.get("at"))
        await asyncio.to_thread(self._shared.note_read, device, at)
        return await asyncio.to_thread(self._pages, device, at)

    def _pages(self, device: str, at: dict[str, Cursor]) -> Message:
        pages: dict[str, Any] = {}
        left, more = REPLY_BYTES, False
        for name, db in self._databases.items():
            if left <= 0:
                more = True
                break
            page = db.changes(*at.get(name, ("", 0)), limit=left)
            if page.rows or page.more or page.upto != at.get(name, ("", 0))[1]:
                pages[name] = page.model_dump(mode="json")
                left -= size_of(page)
            more = more or page.more
        return {"shape": self._shape, "pages": pages, "has": self._cursors(device), "more": more}

    async def _answer_news(self, device: str, message: Message) -> Message:
        self._pull_soon(device)
        return {}

    # The files of workspaces

    def _folders(self) -> set[str]:
        return {folder for folder, _, _ in self._files()}

    def _files(self) -> list[tuple[str, str, int]]:
        db = self._databases.get(NOTEBOOK)
        if db is None:
            return []
        with db.reading() as conn:
            rows = conn.execute("SELECT folder, name, size FROM files").fetchall()
        return [(row["folder"], row["name"], row["size"]) for row in rows]

    async def _get_files(self, device: str) -> None:
        """Copies the files this device has only heard of."""
        for folder, name, _ in await asyncio.to_thread(self._files):
            path = self._file(folder, name)
            if path.exists():
                continue
            draft = path.with_name(f".{path.name}.part")
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft.touch(mode=0o600)
            try:
                at, more = 0, True
                with draft.open("wb") as file:
                    while more:
                        ask = {"ask": FILE, "folder": folder, "name": name, "at": at}
                        reply = await self._devices.ask(device, ask, wait=PULL_SECONDS)
                        data = base64.b64decode(str(reply.get("data", "")))
                        await asyncio.to_thread(file.write, data)
                        at, more = at + len(data), bool(reply.get("more")) and bool(data)
                draft.replace(path)
            except DeviceUnreachable:
                raise
            except DeviceError:
                # It hasn't got it either: another device may.
                continue
            finally:
                draft.unlink(missing_ok=True)

    def _file(self, folder: str, name: str) -> Path:
        if any(Path(part).name != part or part in ("", ".", "..") for part in (folder, name)):
            raise DeviceError("that is no file of a workspace")
        return self._settings.workspace_files / folder / name

    async def _answer_file(self, device: str, message: Message) -> Message:
        folder, name, at = message.get("folder"), message.get("name"), message.get("at")
        if not (isinstance(folder, str) and isinstance(name, str) and isinstance(at, int)):
            raise DeviceError("that question for a file can't be read")
        path = self._file(folder, name)
        known = await asyncio.to_thread(self._files)
        if not any((folder, name) == file[:2] for file in known) or not path.is_file():
            raise DeviceError("that file isn't here")

        def read() -> tuple[bytes, bool]:
            with path.open("rb") as file:
                file.seek(max(at, 0))
                return file.read(FILE_CHUNK), bool(file.read(1))

        data, more = await asyncio.to_thread(read)
        return {"data": base64.b64encode(data).decode(), "more": more}

    # Below

    def _do(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._beside.add(task)
        task.add_done_callback(self._beside.discard)


def _read_pages(pages: object) -> dict[str, Page]:
    if not isinstance(pages, dict):
        raise SyncError("what another device sent can't be read")
    try:
        return {str(name): Page.model_validate(page) for name, page in pages.items()}
    except ValidationError:
        raise SyncError("what another device sent can't be read") from None


def _read_cursors(at: object) -> dict[str, Cursor]:
    if not isinstance(at, dict):
        raise DeviceError("how far a device has read can't be understood")
    try:
        return {str(name): (str(epoch), int(after)) for name, (epoch, after) in at.items()}
    except (ValueError, TypeError):
        raise DeviceError("how far a device has read can't be understood") from None


def _kind(kept: Kept) -> str:
    return str(loads(kept.key)[0]) if kept.store == STORE else kept.store


def _text(kept: Kept) -> str:
    """The text in it: a card or a tool is kept as the JSON it is made of."""
    value = loads(kept.value)
    if kept.column in ("face", "plan"):
        made = loads(value)
        return "\n".join(str(made[k]) for k in ("title", "name", "body", "script") if made.get(k))
    return str(value)
