"""Groot's own servers inside the service's process, for a machine where no other can be
started: the app on a phone. Each server's `__main__` makes the same one it would run."""

from contextlib import ExitStack
from importlib import import_module

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.tools.connect import LocalServerFactory
from groot.tools.registry import ServerSpec


def in_process(settings: Settings, stack: ExitStack) -> LocalServerFactory:
    """`stack` closes what the servers opened."""

    def create(spec: ServerSpec) -> MCPServer:
        server: MCPServer = import_module(f"{spec.module}.__main__").create(settings, stack)
        return server

    return create
