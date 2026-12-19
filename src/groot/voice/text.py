"""Prepare a spoken answer for the selected synthesizer."""

import re

_MARKUP = re.compile(r"[*_`#>]+")
_BULLET = re.compile(r"^\s*(?:[-•]|\d+[.)])\s+", re.MULTILINE)
_LINK_NOTE = re.compile(r"\[link removed\]")
_SPACES = re.compile(r"[ \t]{2,}")


def speakable(text: str) -> str:
    """The answer as a listener should hear it: no markdown, one line per pause."""
    text = _LINK_NOTE.sub("", text)
    text = _BULLET.sub("", text)
    text = _MARKUP.sub("", text)
    text = _SPACES.sub(" ", text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return ". ".join(line.rstrip(".:;") for line in lines) + ("." if lines else "")
