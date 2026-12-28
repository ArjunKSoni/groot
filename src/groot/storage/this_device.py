"""This device's own id: a random name kept in the data folder, which says nothing about the
machine or the user. It tells whose work something is, here or on another device."""

import re
import uuid
from pathlib import Path

from groot.errors import ConfigError
from groot.storage.files import exclusively, write_private

FILE = "device-id"


def another_device(data_dir: Path) -> None:
    """Has this device go by an id of its own from its next start: its data was copied from
    another one."""
    (data_dir / FILE).unlink(missing_ok=True)
    this_device(data_dir)


def this_device(data_dir: Path) -> str:
    path = data_dir / FILE
    try:
        if not path.exists():
            # Android app storage forbids hard links. Publish the whole id under a lock.
            with exclusively(path):
                if not path.exists():
                    write_private(path, uuid.uuid4().hex)
        known = path.read_text().strip()
    except OSError as exc:
        raise ConfigError(f"cannot keep this device's id in {path}: {exc.strerror}") from None
    if not re.fullmatch(r"[0-9a-f]{32}", known):
        raise ConfigError(f"{path} is damaged; delete it and try again")
    return known
