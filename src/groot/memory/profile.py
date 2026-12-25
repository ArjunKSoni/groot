"""Memory you own: profile.md, written by you and loaded into the system prompt.

Nothing read from mail or calendar is ever written here. Additions come only
from your own words, through the memory server, under the "Learned" heading.
"""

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
