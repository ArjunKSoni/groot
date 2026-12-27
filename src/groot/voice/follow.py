"""Starting the voice again when a setting it goes by changed on another of the user's devices.

It reads its settings once, as the service does (`core/restarts.py`), and loads its models by
them. A change made on this device needs none of this: whoever makes it restarts the voice.
"""

import logging
from collections.abc import Callable

from groot.config import Settings, is_client, is_everywhere
from groot.errors import ConfigError
from groot.voice.runtime import VoiceRuntime

log = logging.getLogger(__name__)

LOOKS_SECONDS = 5.0
_GOES_BY = [name for name in Settings.model_fields if is_client(name) and is_everywhere(name)]


def follow(
    runtime: VoiceRuntime,
    settings: Settings,
    read: Callable[[], Settings],
    again: Callable[[bool], None],
    *,
    every: float = LOOKS_SECONDS,
) -> None:
    """Looks for as long as the runtime runs, which has read `settings`. `again` starts it
    anew, listening for its name if it did."""
    path, seen = settings.shared_settings_path, 0
    changed = False
    while not runtime.closed(within=every):
        # With one device there is no such file, and this is all that happens.
        written = path.stat().st_mtime_ns if path.exists() else 0
        if written != seen:
            seen, changed = written, _differ(settings, read)
        if changed and runtime.quiet:
            log.info("starting again, to use what changed on another device")
            again(runtime.armed)
            return


def _differ(settings: Settings, read: Callable[[], Settings]) -> bool:
    try:
        now = read()
    except ConfigError:
        return False
    return any(getattr(now, name) != getattr(settings, name) for name in _GOES_BY)
