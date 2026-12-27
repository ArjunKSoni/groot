"""What a server's tools look like, as another of the user's devices described them.

A server that doesn't start here, or that the user keeps to one device, still belongs to
Groot: its tools are listed on every device in the same words, and a call goes to one where
it works (`Elsewhere`). Only names, descriptions and schemas come from there. What a tool may
do is always this device's own registry's word.
"""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from groot.storage.files import write_private


class KnownTool(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(max_length=200)
    description: str = Field(default="", max_length=20_000)
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None
    says_read_only: bool = False


class Known(BaseModel):
    """The tools of one server, and who said so, by the name that device's data goes by."""

    model_config = ConfigDict(frozen=True)

    device: str
    tools: tuple[KnownTool, ...] = Field(max_length=1000)


_ALL = TypeAdapter(dict[str, Known])


class KnownTools:
    def __init__(self, path: Path) -> None:
        self._path = path

    def of(self, server: str) -> Known | None:
        return self._read().get(server)

    def learn(self, server: str, device: str, tools: tuple[KnownTool, ...]) -> bool:
        """Whether that is news."""
        known, learned = self._read(), Known(device=device, tools=tools)
        if known.get(server) == learned:
            return False
        kept = known | {server: learned}
        write_private(self._path, _ALL.dump_json(kept, indent=1).decode())
        return True

    def _read(self) -> dict[str, Known]:
        try:
            return _ALL.validate_json(self._path.read_bytes())
        except (FileNotFoundError, ValidationError):
            # It is told again by the device that has the server.
            return {}
