"""The voiceprint on disk, and as what can change by itself: each microphone it was learned on.

Kept apart from what the numbers mean (`profile.py`): the service only passes them on to the
user's other devices, and needs neither NumPy nor the model for it.
"""

import json
import math
import os
import stat
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, TypeAlias

from groot.errors import VoiceError
from groot.storage.files import write_private

# Numbers of different models can't be compared: each has a voiceprint of its own.
SPEAKER_MODEL = "redimnet2-b3-mix"
SIZE = 192
BROKEN = "Voiceprint missing or damaged. Forget your voice and run groot voice-id learn."

Row: TypeAlias = dict[str, Any]


def read_rows(path: Path) -> list[Row] | None:
    """Each microphone's row; None when they are another model's."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise VoiceError(BROKEN)
        data = json.loads(path.read_bytes())
        if data["model"] != SPEAKER_MODEL:
            return None
        return _checked(data["entries"])
    except FileNotFoundError:
        raise
    except (KeyError, ValueError, TypeError, OverflowError, OSError, RecursionError):
        raise VoiceError(BROKEN) from None


def write_rows(path: Path, rows: Sequence[Row]) -> None:
    write_private(path, json.dumps({"model": SPEAKER_MODEL, "entries": _checked(rows)}))


def _checked(rows: Sequence[Row]) -> list[Row]:
    """The same rows, once each is known to be a voice."""
    seen = set()
    for row in rows:
        key, vector = _key(row), row["vector"]
        if key in seen or len(vector) != SIZE:
            raise VoiceError(BROKEN)
        if not math.isclose(math.hypot(*vector), 1, abs_tol=1e-4):
            raise VoiceError(BROKEN)
        date.fromisoformat(row["learned"])
        seen.add(key)
    return list(rows)


def _key(row: Row) -> str:
    mic = row["mic"]
    names = [mic["device"], mic["name"], mic["mode"]]
    if len(mic) != len(names) or not all(isinstance(n, str) and n.strip() for n in names):
        raise VoiceError(BROKEN)
    return json.dumps(names, ensure_ascii=False)


class VoiceprintFile:
    """The voiceprint as the user's devices share it (`storage/shared.py`). Whether it is
    used is each device's own setting."""

    kind = f"voiceprint {SPEAKER_MODEL}"
    # Forgetting a voice deletes it.
    stays = False

    def __init__(self, path: Path) -> None:
        self._path = path

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        try:
            rows = read_rows(self._path)
        except FileNotFoundError:
            return {}
        # Another model's are of no use here, and make way for some that are.
        return {_key(row): json.dumps(row, sort_keys=True) for row in rows or ()}

    def write(self, values: Mapping[str, str]) -> None:
        if not values:
            self._path.unlink(missing_ok=True)
            return
        try:
            write_rows(self._path, [json.loads(value) for value in values.values()])
        except (KeyError, TypeError):
            raise VoiceError(BROKEN) from None

    def keeps(self, key: str) -> bool:
        return False
