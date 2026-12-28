"""Settings that are the same on every device.

With one device they are in `.env`. When it gets company, those that aren't about one device
move from there to `settings.env` in the data folder, which the devices keep the same
(`storage/shared.py`). What is left in a device's `.env`, or put back there, wins on it.
"""

import logging
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError
from pydantic_settings import SettingsError

from groot import envfile
from groot.config import Settings, is_everywhere
from groot.errors import ConfigError
from groot.storage.files import exclusively, write_private

log = logging.getLogger(__name__)

HEADER = (
    "# The settings all your devices share. Change them in Settings or with `groot settings`.\n"
)


def env_name(name: str) -> str:
    prefix = Settings.model_config.get("env_prefix", "")
    return f"{prefix}{name}".upper()


EVERYWHERE = {env_name(name): name for name in Settings.model_fields if is_everywhere(name)}


class SettingsFile:
    """`settings.env`, each setting a value of its own."""

    kind = "setting"
    stays = True

    def __init__(self, path: Path, env: Path) -> None:
        self._path = path
        self._env = env

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        # One that only a newer Groot knows is another device's: it stays.
        return _values(self._path, every=True)

    def write(self, values: Mapping[str, str]) -> None:
        lines = [f"{key}={envfile.encode(values[key])}" for key in sorted(values)]
        text = HEADER + "\n".join(lines) + "\n"
        draft = self._path.with_name("settings.env.new")
        try:
            write_private(draft, text)
            checked(self._env, shared=draft)
            draft.replace(self._path)
        finally:
            draft.unlink(missing_ok=True)

    def keeps(self, key: str) -> bool:
        return False


def checked(env: Path, *, shared: Path | None = None) -> Settings:
    """The settings as they would be with these files. Raises when they can't be."""
    given = _values(shared) if shared is not None else {}
    own = _values(env, every=True)
    values: dict[str, Any] = {
        EVERYWHERE[key]: value
        for key, value in given.items()
        if key not in own and key not in os.environ
    }
    try:
        return Settings(_env_file=env, **values)
    except (ValidationError, SettingsError) as exc:
        raise ConfigError(f"these settings can't be used here: {_reasons(exc)}") from None


def move_out(env: Path, shared: Path, *, backup: Path, newcomer: bool = False) -> None:
    """Moves the settings all devices share out of `.env`, once. A newcomer takes the
    others' and only brings what they may have left empty: a key, a sign-in's client."""
    if shared.exists():
        return
    own = _values(env)
    values = own | {key: os.environ[key] for key in EVERYWHERE if key in os.environ}
    if newcomer:
        values = {key: value for key, value in values.items() if _starts_empty(EVERYWHERE[key])}
    lines = [f"{key}={envfile.encode(values[key])}" for key in sorted(values)]
    write_private(shared, HEADER + "".join(f"{line}\n" for line in lines))
    if not own:
        return
    write_private(backup, env.read_text())
    try:
        for key in own:
            envfile.change(env, key, None, _anything)
    except (OSError, ConfigError) as exc:
        # They count on this device alone then, as any it sets for itself.
        log.warning("settings stay in %s, for this device only: %s", env.name, exc)


def only_here(env: Path, name: str) -> bool:
    """Whether this device has a setting of its own that the others share."""
    key = env_name(name)
    return key in os.environ or envfile.has(env, key)


def move_back(env: Path, shared: Path) -> None:
    """One device again: its settings are in `.env`, as before there were others."""
    own = _values(env, every=True)
    if not shared.exists():
        return
    for key, value in _values(shared).items():
        if key not in own and key not in os.environ:
            envfile.change(env, key, value, _anything)
    shared.unlink(missing_ok=True)


def change_shared(
    shared: Path, key: str, value: str | None, validate: Callable[[Path], None]
) -> None:
    with exclusively(shared):
        envfile.change(shared, key, value, validate)


def _values(path: Path, *, every: bool = False) -> dict[str, str]:
    """What a file sets, as it is written: nothing in it is filled in from elsewhere."""
    if not path.is_file():
        return {}
    found = {
        key.upper(): value
        for key, value in dotenv_values(path, interpolate=False).items()
        if value is not None
    }
    return found if every else {k: v for k, v in found.items() if k in EVERYWHERE}


def _starts_empty(name: str) -> bool:
    default = Settings.model_fields[name].get_default(call_default_factory=True)
    if isinstance(default, SecretStr):
        default = default.get_secret_value()
    return bool(default == "")


def _anything(_: Path) -> None:
    """The same values, in another file: they were checked when they were set."""


def _reasons(exc: ValidationError | SettingsError) -> str:
    if isinstance(exc, SettingsError):
        return "one can't be read"
    # Never the value: it may be a secret.
    return ", ".join(f"{error['loc'][0]}: {error['msg']}" for error in exc.errors())
