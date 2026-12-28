"""Files more than one process of Groot changes, or that hold what is private."""

import fcntl
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def exclusively(path: Path) -> Iterator[None]:
    """Nobody else who asks the same way changes `path` meanwhile, in this process or
    another. Never ask for the same file twice at once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(f".{path.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_private(path: Path, text: str, check: Callable[[Path], None] | None = None) -> None:
    """Replaces the file at once, for its owner only from the first byte. When it can't be
    written whole, or the power goes, the old one is still there. A link stays one. `check`
    is given the new one before it counts, and raises to keep the old one."""
    path = path.resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        draft = Path(file.name)
        try:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            if check is not None:
                check(draft)
            draft.replace(path)
        except BaseException:
            draft.unlink(missing_ok=True)
            raise
