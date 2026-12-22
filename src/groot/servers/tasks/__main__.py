"""Run the tasks server over stdio: `python -m groot.servers.tasks`."""

from datetime import timedelta

from groot.config import Settings
from groot.servers.tasks.server import build_server
from groot.servers.tasks.store import TaskStore


def main() -> None:
    settings = Settings()
    build_server(
        TaskStore(settings.tasks_path),
        tz=settings.tz,
        retention=timedelta(days=settings.task_retention_days),
    ).run("stdio")


if __name__ == "__main__":
    main()
