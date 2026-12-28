"""What the user has on a device stays there, whatever happens between their devices."""

import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from groot.bootstrap import make_databases
from groot.config import Settings
from groot.core.sync import Joining
from groot.domain.devices import Invitation, Message
from groot.errors import DeviceError, DeviceUnreachable
from groot.settings_catalog import change
from groot.storage.database import connect
from groot.storage.files import write_private
from groot.storage.sync import SyncedDatabase
from groot.storage.synced import TABLES, synced_databases
from tests.fake_network import until
from tests.homes import NOW, Home, homes

pytestmark = pytest.mark.anyio


def with_leftover_column(home: Home) -> None:
    """As a trial version of Groot may have left one."""
    with home.todos._conn as conn:
        conn.execute("ALTER TABLE todos ADD COLUMN colour TEXT")


def without_a_column(home: Home) -> None:
    """As a version that knows less of to-dos has them."""
    for db in home.sync._databases.values():
        if db.name == "todos":
            table = db.tables["todos"]
            fewer = tuple(column for column in table.columns if column != "nudged_at")
            db.tables["todos"] = type(table)(table.name, table.key, fewer, cells=True)


def breaking_off(home: Home, monkeypatch: pytest.MonkeyPatch, *, after: int) -> None:
    """The connection is gone once so many questions for data were answered."""
    line_up, asked = home.devices._line_up, 0

    async def breaks() -> Any:
        line = await line_up()
        ask = line.ask

        async def once(device: str, contact: Any, message: Message, *, wait: float) -> Message:
            nonlocal asked
            asked += message["ask"] == "pull"
            if asked > after:
                # For good: not even a goodbye gets through.
                raise DeviceUnreachable("the network is gone")
            return await ask(device, contact, message, wait=wait)

        monkeypatch.setattr(line, "ask", once)
        return line

    monkeypatch.setattr(home.devices, "_line_up", breaks)


# Being removed


async def test_a_removed_device_keeps_everything_it_has(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone") as (mac, phone):
        # Arrange
        space = str(mac.notebook.edit({"kind": "space", "title": "House"})["id"])
        file = mac.settings.workspace_files / "f1" / "plan.pdf"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"plan")
        mac.notebook.add_file(space, "f1", "plan.pdf", 4, text="Plan", summary="A plan")
        mac.add("Buy milk")
        mac.learn("I drink tea")
        mac.journal.add(NOW, "Is the garden wet?", "Yes.", tainted=False)
        change(mac.env, "journal_days", "4")
        await until(lambda: phone.todo() == ["Buy milk"] and phone.facts() == ["I drink tea"])

        # Act
        await phone.devices.remove(await mac.sync.id())
        await mac.meet()

        # Assert
        assert mac.devices.listing().was_removed
        assert mac.todo() == ["Buy milk"]
        assert mac.facts() == ["I drink tea"]
        assert len(mac.journal.since(NOW)) == 1
        assert file.read_bytes() == b"plan"
        assert mac.settings_now().journal_days == 4
        assert not mac.settings.shared_settings_path.exists()
        assert not mac.sync.shares()
        assert phone.todo() == ["Buy milk"]


async def test_a_device_is_removed_right_after_it_let_another_in(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.add("Buy milk")
        mac.learn("I drink tea")
        without_a_column(phone)
        await phone.join(mac)

        # Act
        await phone.devices.remove(await mac.sync.id())
        await mac.meet()

        # Assert
        assert mac.todo() == ["Buy milk"]
        assert mac.facts() == ["I drink tea"]


async def test_only_a_sign_in_that_two_cannot_renew_leaves_a_removed_device(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        tokens = json.dumps({"refresh_token": "r", "client_id": "c"})
        write_private(mac.settings.chatgpt_auth_path, tokens)
        write_private(mac.settings.google_token_path, tokens)
        await phone.join(mac)

        # Act
        await phone.devices.remove(await mac.sync.id())
        await mac.meet()

        # Assert
        assert mac.settings.google_token_path.exists()
        assert not mac.settings.chatgpt_auth_path.exists()
        assert phone.settings.chatgpt_auth_path.exists()


async def test_being_removed_is_followed_through_whoever_heard_of_it(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        tokens = json.dumps({"refresh_token": "r", "client_id": "c"})
        write_private(mac.settings.chatgpt_auth_path, tokens)
        await phone.join(mac)
        await mac.devices.remove(await phone.sync.id())
        hearing, restarts = asyncio.create_task(phone.meet()), phone.restarts
        await until(lambda: phone.devices.others() == [])

        # Act
        hearing.cancel()

        # Assert
        await until(lambda: phone.restarts > restarts)
        assert phone.devices.listing().was_removed
        assert not phone.settings.chatgpt_auth_path.exists()
        assert mac.settings.chatgpt_auth_path.exists()


async def test_a_question_under_way_does_not_bring_sharing_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone") as (mac, phone):
        # Arrange
        mac.add("Buy milk")
        await until(lambda: phone.todo() == ["Buy milk"])
        ask = phone.devices.ask

        async def slow(device: str, message: Message, *, wait: float) -> Message:
            await asyncio.sleep(0.02)
            return await ask(device, message, wait=wait)

        monkeypatch.setattr(phone.devices, "ask", slow)
        mac.add("Call Ariel")
        fetching = asyncio.create_task(phone.sync.fetch(await mac.sync.id()))
        await asyncio.sleep(0.005)

        # Act
        await phone.devices.leave()
        await fetching
        await asyncio.sleep(0.05)

        # Assert
        assert not phone.sync.shares()
        assert not SyncedDatabase("todos", phone.settings.todos_path, ()).attached()
        assert "Buy milk" in phone.todo()


# Joining


async def test_an_older_groot_is_not_let_in(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange: it says nothing of how it talks, and would erase itself once removed.
        invitation = Invitation.read(await mac.devices.invite())
        about = await phone.devices._about()
        ask = {"ask": "join", "secret": invitation.secret, "me": about.model_dump(mode="json")}

        # Act
        with pytest.raises(DeviceError, match=r"“phone” has an older version of Groot"):
            await mac.devices.answer(await phone.sync.id(), ask)

        # Assert
        assert mac.devices.listing().waiting == []


async def test_a_newcomer_goes_no_further_with_an_older_groot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        phone.add("Call Ariel")
        phone.learn("I drink tea")
        answer = mac.devices.answer

        async def older(device: str, message: Message) -> Message:
            reply = await answer(device, message)
            return {key: value for key, value in reply.items() if key != "format"}

        monkeypatch.setattr(mac.devices, "answer", older)

        # Act
        with pytest.raises(DeviceError, match="older version of Groot"):
            await phone.join(mac, "replace")

        # Assert
        assert phone.todo() == ["Call Ariel"]
        assert phone.facts() == ["I drink tea"]
        assert phone.devices.others() == []
        assert phone.sync.backups.all() == []


async def test_a_column_left_over_on_one_device_is_no_other_version(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        with_leftover_column(mac)
        mac.add("Buy milk")

        # Act
        await phone.join(mac)

        # Assert
        assert phone.todo() == ["Buy milk"]
        assert phone.sync.apart() == mac.sync.apart() == {}


async def test_what_both_know_alike_is_shared_across_versions(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        without_a_column(phone)
        mac.add("Buy milk")
        mac.learn("I drink tea")
        phone.add("Call Ariel")

        # Act
        await phone.join(mac, "replace")
        await mac.meet()

        # Assert
        here, there = await mac.sync.id(), await phone.sync.id()
        assert phone.facts() == ["I drink tea"]
        assert phone.todo() == ["Call Ariel"]
        assert mac.todo() == ["Buy milk"]
        await until(lambda: mac.sync.apart() == {there: {"todos"}})
        assert phone.sync.apart() == {here: {"todos"}}


async def test_what_both_devices_have_is_backed_up_before_they_share(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.learn("I drink tea")
        phone.learn("I run on Mondays")

        # Act
        await phone.join(mac)
        await mac.meet()

        # Assert
        (here,), (there,) = mac.sync.backups.all(), phone.sync.backups.all()
        assert "I drink tea" in (here / "profile.md").read_text()
        assert "I run on Mondays" in (there / "profile.md").read_text()
        assert "I run on Mondays" not in (here / "profile.md").read_text()


async def test_nothing_is_let_go_until_the_others_data_is_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        for number in range(300):
            mac.add(f"{number:03} " + "x" * 4000)
        phone.add("Call Ariel")
        phone.learn("I drink tea")
        change(phone.env, "journal_days", "9")
        breaking_off(phone, monkeypatch, after=1)

        # Act
        with pytest.raises(DeviceError, match="nothing here was changed"):
            await phone.join(mac, "replace")

        # Assert
        assert phone.todo() == ["Call Ariel"]
        assert phone.facts() == ["I drink tea"]
        assert phone.settings_now().journal_days == 9
        assert phone.devices.others() == []
        assert not phone.sync.shares()


async def test_who_lets_a_device_in_that_breaks_off_is_alone_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.add("Buy milk")

        async def fails(*_: object) -> None:
            raise OSError("no space left on device")

        monkeypatch.setattr(phone.sync, "_prepare", fails)

        # Act
        with pytest.raises(OSError, match="no space"):
            await phone.join(mac)

        # Assert
        assert mac.devices.others() == []
        assert mac.todo() == ["Buy milk"]


async def test_nothing_is_replaced_with_nothing(tmp_path: Path) -> None:
    async with homes(tmp_path, "phone", "mac", joined=False) as (phone, mac):
        # Arrange
        mac.add("Buy milk")
        mac.learn("I drink tea")

        # Act
        await mac.join(phone, "replace")

        # Assert
        assert mac.todo() == ["Buy milk"]
        assert mac.facts() == ["I drink tea"]
        await until(lambda: phone.todo() == ["Buy milk"])


@pytest.mark.parametrize("how", ["add", "replace"])
async def test_a_joining_cut_short_is_undone_at_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: Joining
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange: Groot is killed right before the phone belongs with the mac.
        mac.add("Buy milk")
        phone.add("Call Ariel")
        phone.learn("I drink tea")
        phone.journal.add(NOW, "Is the garden wet?", "Yes.", tainted=False)
        change(phone.env, "journal_days", "9")
        before = phone.env.read_text()
        monkeypatch.setattr(phone.master, "joins", killed)
        monkeypatch.setattr(phone.sync, "_go_alone", nothing)
        with pytest.raises(asyncio.CancelledError):
            await phone.join(mac, how)
        monkeypatch.undo()
        halfway = phone.todo()

        # Act
        again = phone.new_sync()
        await again.start()

        # Assert
        assert halfway == (["Buy milk"] if how == "replace" else ["Call Ariel"])
        assert phone.todo() == ["Call Ariel"]
        assert phone.facts() == ["I drink tea"]
        assert len(phone.journal.since(NOW)) == 1
        assert phone.env.read_text() == before
        assert not phone.settings.shared_settings_path.exists()
        await again.close()


async def killed() -> None:
    raise asyncio.CancelledError


async def nothing() -> None:
    return None


async def test_asking_to_join_twice_leaves_the_first_alone(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.add("Buy milk")
        phone.add("Call Ariel")
        code = await mac.devices.invite()
        joining = asyncio.create_task(phone.sync.join(code, "add"))
        await until(lambda: bool(mac.devices.listing().waiting))

        # Act
        with pytest.raises(DeviceError, match="already waiting"):
            await phone.sync.join(code, "replace")
        (newcomer,) = mac.devices.listing().waiting
        mac.devices.decide(newcomer.id, yes=True)
        await joining

        # Assert
        assert phone.todo() == ["Buy milk", "Call Ariel"]


async def test_a_device_that_broke_off_can_try_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange: the mac let it in, and couldn't be told that nothing came of it.
        mac.add("Buy milk")
        breaking_off(phone, monkeypatch, after=0)
        with pytest.raises(DeviceError):
            await phone.join(mac, "replace")
        monkeypatch.undo()
        broken_off = len(mac.devices.others())

        # Act
        await phone.join(mac)

        # Assert
        assert broken_off == 1
        assert [device.name for device in mac.devices.others()] == ["phone"]
        assert phone.todo() == ["Buy milk"]


async def test_a_service_that_ends_while_it_joins_finishes_with_that_first(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        phone.add("Call Ariel")
        code = await mac.devices.invite()
        joining = asyncio.create_task(phone.sync.join(code, "replace"))
        await until(lambda: bool(mac.devices.listing().waiting))

        # Act
        await phone.sync.close()

        # Assert
        assert joining.cancelled()
        assert phone.todo() == ["Call Ariel"]


async def test_notes_of_an_earlier_group_do_not_count_in_the_next(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone") as (mac, phone):
        # Arrange: what the phone deleted while on its own is no deletion for the mac.
        mac.add("Buy milk")
        mac.learn("I drink tea")
        await until(lambda: phone.todo() == ["Buy milk"] and phone.facts() == ["I drink tea"])
        await phone.devices.leave()
        for todo in phone.todos.open():
            phone.todos.remove(todo.id)
        phone.settings.profile_path.write_text("")

        # Act
        await phone.join(mac)
        await mac.meet()

        # Assert
        assert mac.todo() == phone.todo() == ["Buy milk"]
        assert mac.facts() == phone.facts() == ["I drink tea"]


# While they share


async def test_a_file_that_is_lost_comes_back_and_is_no_deletion(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone") as (mac, phone):
        # Arrange
        mac.learn("I drink tea")
        mac.settings.rulebook_path.write_text("# mine")
        change(mac.env, "journal_days", "4")
        lost = [
            phone.settings.profile_path,
            phone.settings.rulebook_path,
            phone.settings.shared_settings_path,
        ]
        await until(lambda: phone.facts() == ["I drink tea"] and lost[1].exists())
        await until(lambda: phone.settings_now().journal_days == 4)

        # Act
        for path in lost:
            path.unlink()

        # Assert
        await until(lambda: all(path.exists() for path in lost))
        await until(lambda: phone.facts() == ["I drink tea"])
        await asyncio.sleep(0.05)
        assert mac.facts() == ["I drink tea"]
        assert mac.settings.rulebook_path.read_text() == lost[1].read_text() == "# mine"
        assert mac.settings_now().journal_days == phone.settings_now().journal_days == 4


async def test_signing_out_still_reaches_every_device(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        write_private(mac.settings.google_token_path, json.dumps({"refresh_token": "r"}))
        await phone.join(mac)

        # Act
        phone.settings.google_token_path.unlink()

        # Assert
        await until(lambda: not mac.settings.google_token_path.exists())


# Bringing back


async def test_a_backup_brings_back_what_is_missing_and_nothing_else(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.add("Buy milk")
        phone.add("Call Ariel")
        phone.learn("I run on Mondays")
        space = str(phone.notebook.edit({"kind": "space", "title": "House"})["id"])
        file = phone.settings.workspace_files / "f1" / "plan.pdf"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"plan")
        phone.notebook.add_file(space, "f1", "plan.pdf", 4, text="Plan", summary="A plan")
        await phone.join(mac, "replace")
        let_go = (phone.todo(), phone.facts(), file.exists())
        mac.notebook.edit({"kind": "space", "title": "House"})
        await until(lambda: len(phone.notebook.find("space")["entries"]) == 1)

        # Act
        await phone.sync.bring_back()

        # Assert
        assert let_go == (["Buy milk"], [], False)
        assert phone.todo() == ["Buy milk", "Call Ariel"]
        assert phone.facts() == ["I run on Mondays"]
        assert file.read_bytes() == b"plan"
        titles = [entry["title"] for entry in phone.notebook.find("space")["entries"]]
        assert sorted(titles) == ["House", "House (2)"]
        await until(lambda: mac.todo() == ["Buy milk", "Call Ariel"])
        await until(lambda: mac.facts() == ["I run on Mondays"])


async def test_a_device_that_was_always_alone_has_nothing_to_bring_back(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", joined=False) as (mac,):
        # Act & Assert
        with pytest.raises(DeviceError, match="no copy"):
            await mac.sync.bring_back()


async def test_joining_goes_on_when_nobody_waits_for_it_any_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with homes(tmp_path, "mac", "phone", joined=False) as (mac, phone):
        # Arrange
        mac.add("Buy milk")
        copying = asyncio.Event()
        pull = phone.sync._pull

        async def slow(device: str) -> None:
            copying.set()
            await asyncio.sleep(0.02)
            await pull(device)

        monkeypatch.setattr(phone.sync, "_pull", slow)
        joining = asyncio.create_task(phone.join(mac))
        await copying.wait()

        # Act
        joining.cancel()
        await asyncio.wait({joining})

        # Assert
        await until(lambda: phone.restarts == 1)
        assert phone.todo() == ["Buy milk"]


# The lists of columns


def test_every_column_is_shared_or_said_to_stay(settings: Settings) -> None:
    # Arrange: a new column is named in `storage/synced.py`, or here.
    stay = {("notebook", "entries"): ["rowid"]}
    connect(settings.db_path).close()

    # Act
    make_databases(settings)

    # Assert
    there = {
        (db.name, table): columns_of(db.path, table)
        for db in synced_databases(settings)
        for table in db.tables
    }
    assert there == {
        (name, table.name): sorted([*table.columns, *stay.get((name, table.name), [])])
        for name, tables in TABLES.items()
        for table in tables
    }


def columns_of(path: Path, table: str) -> list[str]:
    with closing(sqlite3.connect(path)) as conn:
        return sorted(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
