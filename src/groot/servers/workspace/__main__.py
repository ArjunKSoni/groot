"""Run the workspace server over stdio."""

from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.llm.agent_cli import Agent
from groot.servers.workspace.server import build_server
from groot.servers.workspace.store import Notebook
from groot.storage.this_device import this_device


def create(
    settings: Settings, stack: ExitStack, *, how: Callable[[Agent, bool], list[str]] | None = None
) -> MCPServer:
    root = Path(settings.agent_root) if settings.agent_root else None
    store = Notebook(settings.workspace_path, settings.tz, settings.workspace_files)
    stack.callback(store.close)
    return build_server(
        store,
        root,
        this_device(settings.data_dir),
        # Only there while the user has other devices.
        how=how,
        waits=settings.shared_settings_path.exists,
    )


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
