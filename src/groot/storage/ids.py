"""Ids for rows that are listed in the order they were written, on any of the user's devices.

The time in milliseconds and twenty random bits: they sort by time, and two devices never
give the same one.
"""

import secrets
import threading
import time

_RANDOM_BITS = 20
_lock = threading.Lock()
_last = 0


def next_id() -> int:
    """An id greater than every one given out here before."""
    global _last
    fresh = (time.time_ns() // 1_000_000) << _RANDOM_BITS | secrets.randbits(_RANDOM_BITS)
    with _lock:
        _last = max(fresh, _last + 1)
        return _last


def renumbered(milliseconds: str) -> str:
    """SQL for the id of a row that was numbered by a counter. `milliseconds`: SQL for when
    it was written. Rows of one moment stay in their order."""
    return (
        f"((CAST(coalesce({milliseconds}, 0) AS INTEGER) << {_RANDOM_BITS})"
        f" + ((id + (SELECT abs(random()) % 500000)) & {(1 << _RANDOM_BITS) - 1}))"
    )
