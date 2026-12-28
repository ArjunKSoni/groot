"""What kind of machine this is, where `sys.platform` alone can't tell."""

import sys


def on_android() -> bool:
    """Python before 3.13 calls Android "linux"; this it has on Android only."""
    return hasattr(sys, "getandroidapilevel")
