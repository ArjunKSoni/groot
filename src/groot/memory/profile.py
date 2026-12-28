"""Memory you own: profile.md, written by you and loaded into the system prompt.

Nothing read from mail or calendar is ever written here. Additions come only
from your own words, through the memory server, under the "Learned" heading.
"""

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

LEARNED_HEADING = "## Learned"

PROFILE_TEMPLATE = """\
# Profile

Facts the assistant should always know. You write and edit this file; the
assistant never changes it on its own.

## About me
- Name:
- Usual working hours:

## People
<!-- - Ariel: my manager -->

## Preferences
<!-- - Keep answers to two or three lines. -->
"""


def load_profile(path: Path) -> str:
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


def hand_written(profile: str) -> str:
    """The profile without what Groot learned."""
    return profile.partition(f"\n{LEARNED_HEADING}")[0].strip()


# When and how a fact was saved, and the device it is about, if it is about one.
SAVED = re.compile(r"\s*\((asked|learned|added) (\d{4}-\d{2}-\d{2})(?:, about ([^()]+))?\)$")


def learned_lines(lines: list[str]) -> list[int]:
    """Indexes of the fact lines in the Learned section, up to the next heading."""
    start = next((i for i, line in enumerate(lines) if is_learned_heading(line)), None)
    if start is None:
        return []
    found: list[int] = []
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("#"):
            break
        if lines[index].startswith("- "):
            found.append(index)
    return found


def is_learned_heading(line: str) -> bool:
    # Profiles from before facts saved themselves say "## Learned (approved by you)".
    return line.startswith(LEARNED_HEADING)


def fact_of(line: str) -> str:
    return SAVED.sub("", line.removeprefix("- ")).strip()


def device_of(line: str) -> str:
    """The name of the device a fact is about. Empty for one about the user."""
    saved = SAVED.search(line)
    return (saved.group(3) or "") if saved else ""


def fact_id(fact: str, device: str = "") -> str:
    """A short, stable id for a fact, so history can point at it without keeping its text."""
    known = f"{fact}\n{device}" if device else fact
    return hashlib.sha256(known.casefold().encode()).hexdigest()[:10]


def apart(profile: str, devices: Sequence[str]) -> tuple[str, dict[str, list[str]]]:
    """The profile without what it says of `devices`, and that, for each it says anything
    of. A fact about a device that goes by another name now stays in: it is still known."""
    names = {device.casefold(): device for device in devices}
    lines = profile.splitlines()
    about: dict[str, list[str]] = {}
    for index in reversed(learned_lines(lines)):
        if (name := names.get(device_of(lines[index]).casefold())) is not None:
            about.setdefault(name, []).insert(0, fact_of(lines.pop(index)))
    return "\n".join(lines), about
