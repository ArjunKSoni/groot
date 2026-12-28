"""Writing the files Groot keeps (storage/files.py)."""

import stat
from pathlib import Path

import pytest

from groot.errors import ConfigError
from groot.storage.files import write_private


def test_a_new_file_that_does_not_pass_leaves_the_old_one(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "servers.toml"
    path.write_text("old")

    def refuse(draft: Path) -> None:
        raise ConfigError(f"{draft.read_text()} is no good")

    # Act
    with pytest.raises(ConfigError, match="new is no good"):
        write_private(path, "new", refuse)

    # Assert
    assert path.read_text() == "old"
    assert list(tmp_path.iterdir()) == [path]


def test_a_new_file_that_passes_takes_the_place_of_the_old_one(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "servers.toml"
    path.write_text("old")
    path.chmod(0o644)
    seen: list[str] = []

    # Act
    write_private(
        path, "new", lambda draft: seen.append(f"{draft.read_text()}, {path.read_text()}")
    )

    # Assert
    assert seen == ["new, old"]
    assert path.read_text() == "new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
