"""Run the memory server over stdio: `python -m groot.servers.memory`."""

from contextlib import ExitStack

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.memory.server import build_server


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    return build_server(settings.profile_path)


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
