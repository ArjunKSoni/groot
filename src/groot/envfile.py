"""Edit a single-line .env setting, preserving other lines and inline comments."""

import os
import re
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

from groot.errors import ConfigError

_PLAIN = re.compile(r"[\w@%+=:,./~-]*")
_VALUE = re.compile(r"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^'"].*?|)(\s+#.*)?$""")


def encode(value: str) -> str:
    if _PLAIN.fullmatch(value):
        return value
    if "\n" in value or "\r" in value or "\x00" in value:
        raise ConfigError("a setting must fit on one line")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _key(key: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=\s*", re.IGNORECASE)


def has(path: Path, key: str) -> bool:
    match = _key(key).match
    return path.exists() and any(match(line) for line in path.read_text().splitlines())


def change(path: Path, key: str, value: str | None, validate: Callable[[Path], None]) -> None:
    """Validate an owner-only candidate before atomically replacing the live file."""
    original = path.read_text() if path.exists() else ""
    lines: list[str] = []
    match = _key(key).match
    found = False
    for line in original.splitlines():
        prefix = match(line)
        if not prefix:
            lines.append(line)
            continue
        old = _VALUE.fullmatch(line[prefix.end() :])
        if not old:
            raise ConfigError(f"Edit the multiline setting {key} in .env directly")
        found = True
        if value is not None:
            lines.append(prefix.group() + encode(value) + (old[1] or ""))
    if not found and value is not None:
        lines.append(f"{key}={encode(value)}")
    with NamedTemporaryFile(mode="w", dir=path.parent, delete_on_close=False) as file:
        file.write("\n".join(lines) + ("\n" if lines else ""))
        file.close()
        candidate = Path(file.name)
        validate(candidate)
        if (path.read_text() if path.exists() else "") != original:
            raise ConfigError(".env changed during the edit. Reload settings and try again.")
        os.replace(candidate, path)
