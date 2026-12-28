"""Run the recall server over stdio: `python -m groot.servers.recall`."""

from contextlib import ExitStack

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.recall.server import build_server
from groot.storage.journal import Journal


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    store = Journal(settings.journal_path)
    stack.callback(store.close)
    return build_server(store, tz=settings.tz)


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
