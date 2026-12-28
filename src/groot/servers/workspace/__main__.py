"""Run the workspace server over stdio."""

from pathlib import Path

from groot.config import Settings
from groot.servers.workspace.server import build_server
from groot.servers.workspace.store import Notebook
from groot.storage.this_device import this_device


def main() -> None:
    settings = Settings()
    root = Path(settings.agent_root) if settings.agent_root else None
    book = Notebook(settings.workspace_path, settings.tz, settings.workspace_files)
    build_server(
        book,
        root,
        this_device(settings.data_dir),
        # Only there while the user has other devices.
        waits=settings.shared_settings_path.exists,
    ).run("stdio")


if __name__ == "__main__":
    main()
