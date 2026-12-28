"""The servers the user added, as what can change by itself: each server, and what is off."""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from groot.errors import ConfigError
from groot.tools.registry import ServerSpec, entry_of, load_added, save_added

SERVER = "server "
OFF = "off "


class ServersFile:
    kind = "server"
    stays = True

    def __init__(self, path: Path) -> None:
        self._path = path

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        added, disabled = load_added(self._path)
        servers = {
            SERVER + spec.name: json.dumps(entry_of(spec), ensure_ascii=False) for spec in added
        }
        return servers | {OFF + name: "" for name in sorted(disabled)}

    def write(self, values: Mapping[str, str]) -> None:
        if not values:
            self._path.unlink(missing_ok=True)
            return
        added = [
            ServerSpec.of_yours(key.removeprefix(SERVER), json.loads(value))
            for key, value in values.items()
            if key.startswith(SERVER)
        ]
        disabled = {key.removeprefix(OFF) for key in values if key.startswith(OFF)}
        if len(added) + len(disabled) != len(values):
            raise ConfigError("another device keeps servers in a way this one doesn't know")
        save_added(added, disabled, self._path)

    def keeps(self, key: str) -> bool:
        # A server's entry holds its tokens.
        return False
