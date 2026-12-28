"""Run the tasks server over stdio: `python -m groot.servers.tasks`."""

from contextlib import ExitStack
from datetime import timedelta

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.tasks.server import build_server
from groot.servers.tasks.store import TaskStore
from groot.storage.this_device import this_device


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    store = TaskStore(settings.tasks_path, device=this_device(settings.data_dir))
    stack.callback(store.close)
    return build_server(
        store,
        tz=settings.tz,
        retention=timedelta(days=settings.task_retention_days),
    )


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
