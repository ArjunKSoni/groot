"""Settings that are the same on every device (shared_settings.py)."""

import json
from pathlib import Path

import pytest

from groot import shared_settings
from groot.config import Settings
from groot.errors import ConfigError
from groot.settings_catalog import catalog, change
from groot.shared_settings import SettingsFile, move_out


def write(path: Path, *lines: str) -> Path:
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture
def env(tmp_path: Path) -> Path:
    return tmp_path / ".env"


@pytest.fixture
def shared(tmp_path: Path) -> Path:
    return tmp_path / "settings.env"


def load(env: Path, tmp_path: Path) -> Settings:
    return Settings(_env_file=env, data_dir=tmp_path)


def test_a_shared_value_counts_until_the_device_has_its_own(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(shared, "GROOT_TIMEZONE=UTC", "GROOT_JOURNAL_DAYS=3", "GROOT_RETENTION_DAYS=9")
    write(env, "GROOT_JOURNAL_DAYS=5")

    # Act
    settings = load(env, tmp_path)

    # Assert
    assert (settings.timezone, settings.journal_days, settings.retention_days) == ("UTC", 5, 9)


def test_what_is_about_one_device_is_never_taken_from_the_others(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(shared, "GROOT_TIMEZONE=UTC", "GROOT_PORT=9999", "GROOT_VOICE_STT=vosk")
    write(env)

    # Act
    settings = load(env, tmp_path)

    # Assert
    assert settings.port == 8765
    assert settings.voice_stt != "vosk"


def test_shared_settings_move_out_of_env_and_leave_a_copy(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(
        env,
        "# mine",
        "GROOT_TIMEZONE=Asia/Kolkata  # home",
        "GROOT_PORT=9000",
        'GROOT_GOOGLE_CLIENT_SECRET="a b"',
        "OTHER_SECRET=1",
    )
    before = load(env, tmp_path)

    # Act
    move_out(env, shared, backup=tmp_path / "env-before")

    # Assert
    assert env.read_text().splitlines() == ["# mine", "GROOT_PORT=9000", "OTHER_SECRET=1"]
    assert "OTHER_SECRET" not in shared.read_text()
    assert load(env, tmp_path) == before
    assert "OTHER_SECRET=1" in (tmp_path / "env-before").read_text()
    for path in (shared, tmp_path / "env-before"):
        assert path.stat().st_mode & 0o777 == 0o600


def test_moving_out_twice_changes_nothing(env: Path, shared: Path, tmp_path: Path) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", "GROOT_JOURNAL_DAYS=5")
    move_out(env, shared, backup=tmp_path / "one")
    write(env, "GROOT_JOURNAL_DAYS=7")

    # Act
    move_out(env, shared, backup=tmp_path / "two")

    # Assert
    assert env.read_text() == "GROOT_JOURNAL_DAYS=7\n"
    assert "GROOT_JOURNAL_DAYS=5" in shared.read_text()


def test_values_of_the_environment_are_shared_and_stay_the_devices_own(
    env: Path, shared: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setenv("GROOT_TIMEZONE", "Asia/Kolkata")
    monkeypatch.setenv("GROOT_PORT", "9000")

    # Act
    move_out(env, shared, backup=tmp_path / "env-before")

    # Assert
    assert shared.read_text().splitlines()[-1] == "GROOT_TIMEZONE=Asia/Kolkata"
    assert "PORT" not in shared.read_text()


def test_a_newcomer_only_fills_in_what_the_others_left_empty(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(
        env,
        "GROOT_TIMEZONE=UTC",
        "GROOT_LLM_PROVIDER=anthropic",
        "GROOT_GOOGLE_CLIENT_ID=mine",
        "GROOT_SCHEDULER_ENABLED=true",
    )

    # Act
    move_out(env, shared, backup=tmp_path / "env-before", newcomer=True)

    # Assert
    kept = SettingsFile(shared, env).read()
    assert kept == {"GROOT_GOOGLE_CLIENT_ID": "mine"}
    assert env.read_text().strip() == ""


def test_the_shared_file_reads_back_what_was_written(env: Path, shared: Path) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC")
    file = SettingsFile(shared, env)
    values = {
        "GROOT_QUIET_HOURS": "22:00-08:00",
        "GROOT_COMPAT_API_KEY": 'a "quoted" $5 key',
        "GROOT_TIMEZONE": "UTC",
    }

    # Act
    file.write(values)

    # Assert
    assert file.read() == values
    assert shared.stat().st_mode & 0o777 == 0o600


def test_settings_this_device_cant_use_are_not_written(env: Path, shared: Path) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC")
    file = SettingsFile(shared, env)
    file.write({"GROOT_JOURNAL_DAYS": "3"})

    # Act & Assert
    with pytest.raises(ConfigError):
        file.write({"GROOT_JOURNAL_DAYS": "many"})
    assert file.read() == {"GROOT_JOURNAL_DAYS": "3"}


def test_with_one_device_a_setting_is_changed_in_env(env: Path, tmp_path: Path) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}")

    # Act
    change(env, "journal_days", "4")

    # Assert
    assert "GROOT_JOURNAL_DAYS=4" in env.read_text()
    assert not (tmp_path / "settings.env").exists()


def test_with_several_devices_a_setting_changes_everywhere(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}")
    move_out(env, shared, backup=tmp_path / "env-before")

    # Act
    change(env, "journal_days", "4")
    change(env, "port", "9000")

    # Assert
    assert "GROOT_JOURNAL_DAYS=4" in shared.read_text()
    assert "JOURNAL" not in env.read_text()
    assert "GROOT_PORT=9000" in env.read_text()


def test_a_setting_can_be_changed_on_this_device_only_and_be_shared_again(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}", "GROOT_JOURNAL_DAYS=4")
    move_out(env, shared, backup=tmp_path / "env-before")

    # Act
    change(env, "journal_days", "9", here=True)
    only_here = Settings(_env_file=env).journal_days
    listed = {e["name"]: e for e in catalog(Settings(_env_file=env), env)["settings"]}
    change(env, "journal_days", None)
    again = {e["name"]: e for e in catalog(Settings(_env_file=env), env)["settings"]}

    # Assert
    assert only_here == 9
    assert listed["journal_days"]["only_here"] is True
    assert listed["journal_days"]["everywhere"] is True
    assert listed["port"]["everywhere"] is False
    # Set for all of them, so it can still go back to its default.
    assert (again["journal_days"]["in_env_file"], again["journal_days"]["only_here"]) == (
        True,
        False,
    )
    assert again["conversation_minutes"]["in_env_file"] is False
    assert Settings(_env_file=env).journal_days == 4


def test_changing_a_setting_kept_on_this_device_leaves_the_others_alone(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}", "GROOT_JOURNAL_DAYS=4")
    move_out(env, shared, backup=tmp_path / "env-before")
    change(env, "journal_days", "9", here=True)

    # Act
    change(env, "journal_days", "10")

    # Assert
    assert Settings(_env_file=env).journal_days == 10
    assert "GROOT_JOURNAL_DAYS=4" in shared.read_text()


def test_the_catalogue_says_whether_settings_are_shared(
    env: Path, shared: Path, tmp_path: Path
) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}")
    alone = catalog(Settings(_env_file=env), env)["shared"]

    # Act
    move_out(env, shared, backup=tmp_path / "env-before")

    # Assert
    assert alone is False
    listing = catalog(Settings(_env_file=env), env)
    assert listing["shared"] is True
    assert json.dumps(listing)


def test_leaving_brings_the_settings_back_into_env(env: Path, shared: Path, tmp_path: Path) -> None:
    # Arrange
    write(env, "GROOT_TIMEZONE=UTC", f"GROOT_DATA_DIR={tmp_path}", "GROOT_JOURNAL_DAYS=4")
    move_out(env, shared, backup=tmp_path / "env-before")
    change(env, "journal_days", "9", here=True)

    # Act
    shared_settings.move_back(env, shared)

    # Assert
    assert not shared.exists()
    settings = Settings(_env_file=env)
    assert (settings.timezone, settings.journal_days) == ("UTC", 9)
