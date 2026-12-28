"""What kind of machine this is, where `sys.platform` alone can't tell."""

import sys


def on_android() -> bool:
    """Python before 3.13 calls Android "linux"; this it has on Android only."""
    return hasattr(sys, "getandroidapilevel")


def or_run(command: str) -> str:
    """What a hint adds for whoever has a terminal. A phone has none."""
    return "" if on_android() else f", or run `groot {command}`"
