import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from groot.config import Settings
from groot.errors import ConfigError
from groot.settings_catalog import catalog, change
from groot.voice.registry import SYNTHESIZERS, TRANSCRIBERS, WAKE_DETECTORS


@pytest.fixture
def env(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text("# my settings\nGROOT_TIMEZONE=UTC\nexport GROOT_VOICE_STT=apple  # engine\n")
    return path


def test_catalog_describes_every_setting_without_exposing_secrets(
    settings: Settings, env: Path
) -> None:
    # Arrange
    settings.compat_api_key = SecretStr("private-value")

    # Act
    data = catalog(settings, env)
    rows = {entry["name"]: entry for entry in data["settings"]}

    # Assert
    assert rows.keys() == Settings.model_fields.keys()
    assert all(row["help"] and row["group"] != "Other" and row["scope"] for row in rows.values())
    assert rows["compat_api_key"]["value"] is True
    assert rows["google_client_secret"]["value"] is False
    assert "private-value" not in json.dumps(data)
    assert rows["voice_stt"]["choices"] == sorted(TRANSCRIBERS)
    assert rows["voice_tts"]["choices"] == sorted(SYNTHESIZERS)
    assert rows["voice_wake"]["choices"] == sorted(WAKE_DETECTORS)
    assert rows["voice_stt"]["in_env_file"]
    assert "chatgpt" in rows["llm_provider"]["choices"]


def test_change_keeps_comments_order_and_owner_only_access(env: Path) -> None:
    # Act
    change(env, "voice_stt", "whisper")

    # Assert
    assert (
        env.read_text()
        == "# my settings\nGROOT_TIMEZONE=UTC\nexport GROOT_VOICE_STT=whisper  # engine\n"
    )
    assert env.stat().st_mode & 0o777 == 0o600


def test_secret_roundtrips_quotes_spaces_and_backslashes(env: Path) -> None:
    # Arrange
    value = """secret's "two" # words \\ end"""

    # Act
    change(env, "compat_api_key", value)

    # Assert
    assert Settings(_env_file=env).compat_api_key.get_secret_value() == value


def test_unset_removes_the_override(env: Path) -> None:
    # Act
    change(env, "voice_stt", None)

    # Assert
    assert env.read_text() == "# my settings\nGROOT_TIMEZONE=UTC\n"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("voice_pause_seconds", "0"),
        ("host", "0.0.0.0"),
        ("voice_stt", "cloud"),
        ("timezone", None),
        ("voice_wake_phrases", ""),
    ],
)
def test_failed_validation_never_replaces_the_live_file(
    env: Path, name: str, value: str | None
) -> None:
    # Arrange
    inode = env.stat().st_ino
    original = env.read_text()

    # Act
    with pytest.raises(ConfigError):
        change(env, name, value)

    # Assert
    assert env.read_text() == original
    assert env.stat().st_ino == inode
    assert list(env.parent.iterdir()) == [env]
