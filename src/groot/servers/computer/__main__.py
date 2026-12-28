"""Run the computer server over stdio: `python -m groot.servers.computer`."""

from contextlib import ExitStack

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.computer.helper import HttpHelper
from groot.servers.computer.server import build_server


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    return build_server(HttpHelper(settings.helper_link_path))


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
