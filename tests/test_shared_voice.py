"""One voiceprint on all of the user's devices (voice/speaker/), learned on any of them."""

import json
from dataclasses import fields
from pathlib import Path

import numpy as np
import pytest

from groot import client, settings_catalog
from groot.config import Settings
from groot.core.privacy import Kept
from groot.errors import VoiceError
from groot.storage.files import write_private
from groot.voice.speaker import setup
from groot.voice.speaker.file import VoiceprintFile
from groot.voice.speaker.profile import Entry, Mic, Profile, Vector, load, save, unit
from tests.fake_network import until
from tests.homes import Home, homes

pytestmark = pytest.mark.anyio

USER: Vector = np.eye(192, dtype=np.float32)[0]
GUEST: Vector = np.eye(192, dtype=np.float32)[1]


def close_to(voice: Vector, *, by: float) -> Vector:
    """The same voice through another microphone."""
    return unit(voice + by * np.eye(192, dtype=np.float32)[2])


def learn(home: Home, voice: Vector, mic: str = "Built-in") -> None:
    with setup.changing(home.settings) as profile:
        profile.learn(Mic(home.devices.here, mic, "apple"), voice)


def mics(home: Home) -> set[tuple[str, str]]:
    """The microphones known there, each with the name of the device it was learned on."""
    if not home.settings.voice_id_path.exists():
        return set()
    known = [entry.mic for entry in load(home.settings).entries]
    return {(mic.device.removesuffix("-data"), mic.name) for mic in known}


async def test_a_voice_learned_on_one_device_is_known_on_the_others(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Act
        learn(mac, USER)
        await until(lambda: mics(pi) == {("mac", "Built-in")})

        # Assert
        assert load(pi.settings).average @ USER == pytest.approx(1)
        assert pi.settings.voice_id_path.stat().st_mode & 0o777 == 0o600
        assert not pi.settings_now().voice_id


async def test_microphones_learned_on_two_devices_at_once_are_both_kept(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, USER)
        await until(lambda: len(mics(pi)) == 1)
        await pi.go_away()

        # Act
        learn(mac, close_to(USER, by=0.5), "Headset")
        learn(pi, close_to(USER, by=0.3))
        mac.network.away.clear()
        await mac.meet()
        everything = {("mac", "Built-in"), ("mac", "Headset"), ("pi", "Built-in")}
        await until(lambda: mics(mac) == mics(pi) == everything)

        # Assert
        assert mac.settings.voice_id_path.exists()


async def test_the_file_settles_and_goes_back_and_forth_no_more(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, close_to(USER, by=0.37))
        await until(lambda: len(mics(pi)) == 1)
        written = pi.settings.voice_id_path.stat().st_mtime_ns
        rows = VoiceprintFile(mac.settings.voice_id_path).read()

        # Act
        for _ in range(3):
            await mac.meet()
            await pi.meet()

        # Assert
        assert VoiceprintFile(pi.settings.voice_id_path).read() == rows
        assert pi.settings.voice_id_path.stat().st_mtime_ns == written


async def test_a_forgotten_voice_is_forgotten_on_every_device(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, USER)
        learn(pi, USER, "Desk")
        await until(lambda: len(mics(mac)) == len(mics(pi)) == 2)

        # Act
        setup.forget(mac.settings)
        await until(lambda: not pi.settings.voice_id_path.exists())

        # Assert
        assert not mac.settings.voice_id_path.exists()


async def test_a_voice_can_be_learned_again_after_it_was_forgotten(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, USER)
        await until(lambda: len(mics(pi)) == 1)
        setup.forget(mac.settings)
        await until(lambda: not mics(pi))

        # Act
        learn(mac, close_to(USER, by=0.2))
        await until(lambda: len(mics(pi)) == 1)

        # Assert
        assert load(pi.settings).average @ USER < 0.999


async def test_a_removed_device_keeps_no_voiceprint(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, USER)
        await until(lambda: len(mics(pi)) == 1)

        # Act
        await mac.devices.remove(await pi.sync.id())
        await pi.meet()
        await until(lambda: not pi.settings.voice_id_path.exists())

        # Assert
        assert mics(mac) == {("mac", "Built-in")}


async def test_no_backup_holds_the_voice(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi", joined=False) as (mac, pi):
        # Arrange
        learn(pi, USER)

        # Act
        await pi.join(mac)
        await until(lambda: len(mics(mac)) == 1)

        # Assert
        assert not list((pi.settings.data_dir / "backups").rglob("voice*"))


async def test_a_damaged_file_takes_no_voice_from_the_others(tmp_path: Path) -> None:
    async with homes(tmp_path, "mac", "pi") as (mac, pi):
        # Arrange
        learn(mac, USER)
        await until(lambda: len(mics(pi)) == 1)

        # Act
        write_private(pi.settings.voice_id_path, '{"model": ')
        for _ in range(3):
            await pi.meet()
            await mac.meet()

        # Assert
        assert mics(mac) == {("mac", "Built-in")}


# What the file may hold


def some(settings: Settings, *entries: tuple[Mic, Vector]) -> VoiceprintFile:
    profile = Profile()
    for mic, voice in entries:
        profile.learn(mic, voice)
    save(settings, profile)
    return VoiceprintFile(settings.voice_id_path)


@pytest.mark.parametrize("vector", [[0.0] * 192, [1.0], [float("nan")] * 192, "abc", [[1.0]] * 192])
def test_numbers_that_are_no_voice_are_never_shared(settings: Settings, vector: object) -> None:
    # Arrange
    file = some(settings, (Mic("mac", "Built-in", "apple"), USER))
    data = json.loads(settings.voice_id_path.read_text())
    data["entries"][0]["vector"] = vector
    write_private(settings.voice_id_path, json.dumps(data))

    # Act & Assert
    with pytest.raises(VoiceError):
        file.read()


def test_numbers_that_are_no_voice_are_never_taken_from_another_device(settings: Settings) -> None:
    # Arrange
    file = some(settings, (Mic("mac", "Built-in", "apple"), USER))
    before = settings.voice_id_path.read_text()
    rows = {key: value.replace("1.0", "0.0") for key, value in file.read().items()}

    # Act & Assert
    with pytest.raises(VoiceError):
        file.write(rows)
    assert settings.voice_id_path.read_text() == before


def test_a_voiceprint_of_another_model_makes_way_for_one_that_can_be_used(
    settings: Settings,
) -> None:
    # Arrange
    file = some(settings, (Mic("mac", "Built-in", "apple"), USER))
    rows = file.read()
    old = json.loads(settings.voice_id_path.read_text()) | {"model": "older"}
    write_private(settings.voice_id_path, json.dumps(old))

    # Act
    held = file.read()
    file.write(rows)

    # Assert
    assert held == {}
    assert load(settings).average @ USER == pytest.approx(1)


# Whose voice it is


def test_another_voice_learned_elsewhere_never_joins_the_one_learned_here() -> None:
    """Two devices that learned apart from each other may each know another person."""
    # Arrange
    here = Mic("mac", "Built-in", "apple")
    there = Mic("pi", "Built-in", "portaudio")
    entries = [Entry(there, "2026-01-01", GUEST), Entry(here, "2026-02-01", USER)]

    # Act
    on_mac = Profile(entries, here="mac")
    on_pi = Profile(entries, here="pi")

    # Assert
    assert on_mac.average @ USER == pytest.approx(1)
    assert on_pi.average @ GUEST == pytest.approx(1)
    assert [entry.mic for entry in on_mac.apart] == [there]


def test_where_nothing_was_learned_the_voice_known_longest_counts() -> None:
    # Arrange
    first, second = Mic("mac", "Built-in", "apple"), Mic("desk", "Built-in", "apple")
    entries = [Entry(second, "2026-02-01", GUEST), Entry(first, "2026-01-01", USER)]

    # Act
    profile = Profile(entries, here="pi")

    # Assert
    assert profile.average @ USER == pytest.approx(1)


# On a device that knows the voice from another one


def test_voice_id_can_be_turned_on_with_the_voice_learned_elsewhere(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    env = tmp_path / ".env"
    env.write_text("GROOT_TIMEZONE=UTC\n")
    monkeypatch.setattr(settings_catalog, "env_file", lambda: env)
    some(settings, (Mic("mac", "Built-in", "apple"), USER))
    fetched: list[str] = []
    monkeypatch.setattr(setup, "setup_speaker", lambda *_: fetched.append("model"))
    monkeypatch.setattr(setup, "Model", lambda _: fetched.append("loaded"))

    # Act
    said = setup.change(settings, "on")

    # Assert
    assert said == "Voice ID on."
    assert fetched == ["model", "loaded"]
    assert Settings(_env_file=env).voice_id


def test_a_voice_from_another_device_is_no_error_while_voice_id_is_off(settings: Settings) -> None:
    # Arrange
    some(settings, (Mic("mac", "Built-in", "apple"), USER))

    # Act
    status = setup.status(settings)

    # Assert
    assert status["error"] == ""
    assert [mic["name"] for mic in status["inputs"]] == ["Built-in"]
    assert not status["learned"]


def test_a_microphone_is_listed_with_the_device_it_was_learned_on(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    here = client.device_id(settings)
    some(
        settings,
        (Mic(here, "Built-in", "apple"), USER),
        (Mic("pi", "Built-in", "portaudio"), USER),
        (Mic("gone", "Headset", "portaudio"), USER),
    )
    view = {"devices": [{"here": here, "name": "MacBook"}, {"here": "pi", "name": "Kitchen-Pi"}]}
    monkeypatch.setattr(client, "request", lambda *_: view)

    # Act
    status = setup.status(settings)

    # Assert
    on = [mic["device"] for mic in status["inputs"]]
    assert on == ["", "Kitchen-Pi", "another device"]


def test_privacy_lists_the_voice_like_everything_else(settings: Settings) -> None:
    # Arrange
    some(settings, (Mic("mac", "Built-in", "apple"), USER))

    # Act
    entry = setup.privacy(settings)

    # Assert
    assert {field.name for field in fields(Kept)} == set(entry)
