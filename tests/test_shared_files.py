"""Files that are the same on every device (storage/shared.py, memory/shared.py)."""

import errno
import os
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest

from groot.memory.shared import ProfileFile
from groot.servers.memory.server import append_fact, learned_facts, remove_fact
from groot.storage import files
from groot.storage.files import write_private
from groot.storage.shared import (
    TRY_AGAIN_AFTER,
    JsonFile,
    SharedStore,
    WholeFile,
    open_shared,
)

TODAY = date(2027, 1, 4)


class Home:
    """One device's data folder and what keeps its files the same as elsewhere."""

    def __init__(self, folder: Path, name: str) -> None:
        self.name = name
        self.folder = folder / name
        self.folder.mkdir()
        self.profile = self.folder / "profile.md"
        self.rulebook = self.folder / "rulebook.toml"
        self.sign_in = self.folder / "sign-in.json"
        self.store = self.open()

    def open(self) -> SharedStore:
        return SharedStore(
            open_shared(self.folder / "sync.db"),
            [
                ProfileFile(self.profile),
                WholeFile("rulebook", self.rulebook, keeps=True),
                JsonFile("sign-in", self.sign_in, own=("host",)),
            ],
        )

    def join(self, *, newcomer: bool = False, replace: bool = False) -> "Home":
        self.store.start(self.name, newcomer=newcomer, replace=replace)
        return self

    def look(self) -> None:
        # Twice: a file is read once it has stopped changing.
        self.store.look()
        self.store.look()

    def pull(self, other: "Home") -> set[str]:
        other.look()
        self.look()
        mine, theirs = self.store.db, other.store.db
        page = theirs.changes(*mine.cursor(other.name))
        found = mine.apply(other.name, page, peer_has=theirs.cursor(self.name))
        self.store.keep(found.lost, at="2027-01-04T09:00:00+00:00")
        return self.store.write_files()


@pytest.fixture
def mac(tmp_path: Path) -> Home:
    return Home(tmp_path, "mac")


@pytest.fixture
def pi(tmp_path: Path) -> Home:
    return Home(tmp_path, "pi")


def test_facts_learned_on_two_devices_are_merged_one_by_one(mac: Home, pi: Home) -> None:
    # Arrange
    mac.profile.write_text("# Profile\n\nI live by the sea.\n")
    append_fact(mac.profile, "Ariel is my manager", TODAY)
    mac.join()
    pi.join()
    pi.pull(mac)

    # Act
    append_fact(mac.profile, "I drink tea", TODAY)
    append_fact(pi.profile, "I run on Mondays", TODAY)
    remove_fact(pi.profile, "Ariel is my manager")
    pi.pull(mac)
    mac.pull(pi)

    # Assert
    assert sorted(learned_facts(mac.profile)) == ["I drink tea", "I run on Mondays"]
    assert sorted(learned_facts(pi.profile)) == ["I drink tea", "I run on Mondays"]
    assert "I live by the sea." in pi.profile.read_text()


def test_the_hand_written_part_is_one_thing_and_the_older_is_kept(mac: Home, pi: Home) -> None:
    # Arrange
    mac.profile.write_text("# Profile\n\nI live by the sea.\n")
    mac.join()
    pi.join()
    pi.pull(mac)
    mac.profile.write_text("# Profile\n\nI live in the hills.\n")
    mac.look()
    pi.profile.write_text("# Profile\n\nI live in the city.\n")

    # Act
    mac.pull(pi)
    pi.pull(mac)

    # Assert
    assert mac.profile.read_text() == pi.profile.read_text()
    assert "city" in mac.profile.read_text()
    (kept,) = pi.store.kept()
    assert "I live in the hills." in kept.value


def test_a_file_and_its_removal_reach_the_other(mac: Home, pi: Home) -> None:
    # Arrange
    mac.join()
    pi.join()
    mac.rulebook.write_text("[rules]\n")
    pi.pull(mac)
    there = pi.rulebook.read_text()

    # Act
    mac.rulebook.unlink()
    changed = pi.pull(mac)

    # Assert
    assert there == "[rules]\n"
    assert changed == {"rulebook"}
    assert not pi.rulebook.exists()


def test_what_is_the_devices_own_in_a_file_stays_its_own(mac: Home, pi: Home) -> None:
    # Arrange
    mac.sign_in.write_text('{"host": "mac", "token": "one"}')
    pi.sign_in.write_text('{"host": "pi"}')
    mac.join()
    pi.join(newcomer=True)

    # Act
    pi.pull(mac)
    mac.pull(pi)

    # Assert
    assert '"pi"' in pi.sign_in.read_text()
    assert '"one"' in pi.sign_in.read_text()
    assert '"mac"' in mac.sign_in.read_text()
    assert pi.sign_in.stat().st_mode & 0o777 == 0o600


def test_a_secret_that_lost_is_never_kept(mac: Home, pi: Home) -> None:
    # Arrange
    mac.join()
    pi.join()
    mac.sign_in.write_text('{"token": "one"}')
    mac.look()
    pi.sign_in.write_text('{"token": "two"}')

    # Act
    mac.pull(pi)
    pi.pull(mac)

    # Assert
    assert mac.sign_in.read_text() == pi.sign_in.read_text()
    assert mac.store.kept() == pi.store.kept() == []


def test_a_crash_before_a_file_was_written_loses_nothing(mac: Home, pi: Home) -> None:
    # Arrange
    mac.join()
    pi.join()
    append_fact(mac.profile, "I drink tea", TODAY)
    mac.look()
    page = mac.store.db.changes("", 0)
    pi.store.db.apply("mac", page, peer_has=("", 0))
    pi.store.db.close()

    # Act
    pi.store = pi.open()
    pi.join()
    mac.pull(pi)

    # Assert
    assert learned_facts(pi.profile) == ["I drink tea"]
    assert learned_facts(mac.profile) == ["I drink tea"]


def test_what_a_newcomer_knows_is_added_and_the_rest_gives_way(mac: Home, pi: Home) -> None:
    # Arrange
    append_fact(mac.profile, "Ariel is my manager", TODAY)
    append_fact(pi.profile, "I run on Mondays", TODAY)
    mac.rulebook.write_text("mac")
    pi.rulebook.write_text("pi")

    # Act
    mac.join()
    pi.join(newcomer=True)
    pi.pull(mac)
    mac.pull(pi)

    # Assert
    for home in (mac, pi):
        assert sorted(learned_facts(home.profile)) == ["Ariel is my manager", "I run on Mondays"]
        assert home.rulebook.read_text() == "mac"


def test_a_newcomer_whose_own_is_replaced_says_nothing_of_it(mac: Home, pi: Home) -> None:
    # Arrange
    append_fact(mac.profile, "Ariel is my manager", TODAY)
    append_fact(pi.profile, "I run on Mondays", TODAY)
    pi.rulebook.write_text("pi")
    mac.join()

    # Act
    pi.join(replace=True)
    until_it_came = pi.rulebook.read_text()
    pi.pull(mac)
    mac.pull(pi)

    # Assert
    assert until_it_came == "pi"
    assert not pi.rulebook.exists()
    assert not mac.rulebook.exists()
    for home in (mac, pi):
        assert learned_facts(home.profile) == ["Ariel is my manager"]


def test_a_file_still_being_written_is_left_until_it_is_done(mac: Home) -> None:
    # Arrange
    append_fact(mac.profile, "I drink tea", TODAY)
    mac.join()
    whole = mac.profile.read_text()

    # Act
    mac.profile.write_text("")
    mac.store.look()
    mac.profile.write_text(whole + "- I run on Mondays (added 2027-01-04)\n")
    mac.store.look()
    mac.store.look()

    # Assert
    with mac.store.db.reading() as db:
        kinds = [row["key"] for row in db.execute("SELECT key FROM shared WHERE kind = 'memory'")]
        gone = mac.store.db.deleted(0)
    assert len(kinds) == 3
    assert not gone


def test_a_file_that_cant_be_read_is_left_alone(mac: Home, pi: Home) -> None:
    # Arrange
    mac.sign_in.write_text('{"token": "one"}')
    mac.join()
    pi.join()
    pi.pull(mac)

    # Act
    mac.sign_in.write_text("{broken")
    pi.pull(mac)

    # Assert
    assert '"one"' in pi.sign_in.read_text()
    assert mac.sign_in.read_text() == "{broken"


def test_what_was_kept_goes_with_the_thing_it_was_about(mac: Home, pi: Home) -> None:
    # Arrange
    mac.join()
    pi.join()
    mac.rulebook.write_text("mac")
    mac.look()
    pi.rulebook.write_text("pi")
    mac.pull(pi)
    before = mac.store.kept()

    # Act
    mac.store.erase("shared", mac.store.db.deleted(0))
    still = mac.store.kept()
    mac.rulebook.unlink()
    mac.look()
    mac.store.erase("shared", mac.store.db.deleted(0))

    # Assert
    assert len(before) == len(still) == 1
    assert mac.store.kept() == []


def test_a_kept_text_can_be_taken_out_and_grows_old(mac: Home, pi: Home) -> None:
    # Arrange
    mac.join()
    pi.join()
    mac.rulebook.write_text("mac")
    mac.look()
    pi.rulebook.write_text("pi")
    mac.pull(pi)
    (kept,) = mac.store.kept()

    # Act
    mac.store.purge_kept("2027-01-04T08:00:00+00:00")
    young = mac.store.kept()
    mac.store.purge_kept("2027-01-04T10:00:00+00:00")

    # Assert
    assert young == [kept]
    assert mac.store.kept() == []


def test_the_shared_database_is_for_its_owner_only(mac: Home) -> None:
    # Assert
    assert os.stat(mac.folder / "sync.db").st_mode & 0o777 == 0o600


def in_words(values: Mapping[str, str]) -> list[str]:
    return sorted(values.values())


def test_a_profile_written_by_another_device_reads_back_the_same(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "profile.md"
    path.write_text(
        "# Profile\n\n## About me\n- Name: Sam\n\n## Learned (approved by you)\n"
        "- I drink tea (asked 2027-01-04)\n- I run (learned 2027-01-03)\n\n## Later\nNotes.\n"
    )
    file = ProfileFile(path)
    values = file.read()

    # Act
    file.write(values)

    # Assert
    assert file.read() == values
    assert in_words(values)[-1].startswith("- I run") or len(values) == 3
    assert learned_facts(path) == ["I drink tea", "I run"]
    assert "Name: Sam" in path.read_text()
    assert "Notes." in path.read_text()


def full(monkeypatch: pytest.MonkeyPatch) -> None:
    """From now on nothing can be written: there is room for the start of a file only."""

    def write_text(self: Path, text: str, *args: object, **kwargs: object) -> int:
        self.open("w").close()
        raise OSError(errno.ENOSPC, "No space left on device")

    def temporary(*args: object, **kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(files, "NamedTemporaryFile", temporary)


def test_a_disk_that_is_full_takes_nothing_from_anybody(
    mac: Home, pi: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    append_fact(mac.profile, "I drink tea", TODAY)
    mac.join()
    pi.join(newcomer=True).pull(mac)
    append_fact(mac.profile, "I live in Pune", TODAY)

    # Act
    with monkeypatch.context() as patch:
        full(patch)
        pi.pull(mac)
        with pytest.raises(OSError, match="No space"):
            append_fact(pi.profile, "I like rain", TODAY)
        with pytest.raises(OSError, match="No space"):
            remove_fact(pi.profile, "I drink tea")
        pi.look()
    here = learned_facts(pi.profile)
    mac.pull(pi)

    # Assert
    assert here == ["I drink tea"]
    assert learned_facts(mac.profile) == ["I drink tea", "I live in Pune"]


def test_what_could_not_be_written_is_tried_again_now_and_then(
    mac: Home, pi: Home, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    append_fact(mac.profile, "I drink tea", TODAY)
    mac.join()
    pi.join(newcomer=True)
    now = 1000.0
    monkeypatch.setattr("groot.storage.shared.time.monotonic", lambda: now)

    # Act
    with monkeypatch.context() as patch:
        full(patch)
        pi.pull(mac)
        for _ in range(10):
            pi.look()
    soon = learned_facts(pi.profile)
    pi.look()
    still = learned_facts(pi.profile)
    now += TRY_AGAIN_AFTER
    pi.look()

    # Assert
    assert (soon, still, learned_facts(pi.profile)) == ([], [], ["I drink tea"])
    assert len([r for r in caplog.records if "can't be written" in r.message]) == 1


def test_a_sign_in_that_was_given_up_is_nowhere_here(mac: Home, pi: Home) -> None:
    # Arrange
    write_private(mac.sign_in, '{"token": "r-1"}')
    mac.join()
    pi.join(newcomer=True).pull(mac)

    # Act
    pi.store.db.detach()
    pi.store.forget_files(["sign-in"])
    pi.join()
    pi.look()

    # Assert: also once it belongs with others again.
    assert not pi.sign_in.exists()
    assert b"r-1" not in (pi.folder / "sync.db").read_bytes()


def test_a_link_to_the_users_file_stays_one(mac: Home, tmp_path: Path) -> None:
    # Arrange
    theirs = tmp_path / "notes" / "about-me.md"
    theirs.parent.mkdir()
    theirs.write_text("# Profile\n")
    mac.profile.symlink_to(theirs)

    # Act
    append_fact(mac.profile, "I drink tea", TODAY)

    # Assert
    assert mac.profile.is_symlink()
    assert learned_facts(theirs) == ["I drink tea"]
