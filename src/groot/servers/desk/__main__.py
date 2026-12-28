"""Run the desk server over stdio: `python -m groot.servers.desk`."""

from contextlib import ExitStack

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.desk.server import build_server


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    return build_server()


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
