"""Whether whoever left work open in a database is still there to finish it."""

import os


def is_elsewhere(pid: int | None, device: str | None, *, here: str) -> bool:
    """Whether another process may still be on it: one that runs on this device, or one on
    another of the user's devices, which looks after its own.

    A server asks at start, before it has any work of its own, so its own id on
    a row is an old one given out again.
    """
    if device and device != here:
        return True
    if pid is None or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
