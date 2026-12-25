"""The performance backlog's snapshot: written by `groot backlog`, read by the
workspace server."""

from pathlib import Path

BACKLOG = Path.home() / "groot-bugs" / "performance.md"
READ_LIMIT = 12_000


def read_snapshot(path: Path) -> str | None:
    """The start of the latest snapshot; None without one, or when it is a link."""
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    with path.open(encoding="utf-8") as snapshot:
        return snapshot.read(READ_LIMIT)
