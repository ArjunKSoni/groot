"""Run the reminders server over stdio: `python -m groot.servers.reminders`."""

from contextlib import ExitStack
from datetime import timedelta

from mcp.server.mcpserver import MCPServer

from groot.config import Settings
from groot.servers.reminders.server import build_server
from groot.servers.reminders.store import ReminderStore


def create(settings: Settings, stack: ExitStack) -> MCPServer:
    store = ReminderStore(settings.reminders_path)
    stack.callback(store.close)
    return build_server(
        store,
        tz=settings.tz,
        retention=timedelta(days=settings.retention_days),
    )


def main() -> None:
    with ExitStack() as stack:
        create(Settings(), stack).run("stdio")


if __name__ == "__main__":
    main()
