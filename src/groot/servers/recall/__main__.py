"""Run the recall server over stdio: `python -m groot.servers.recall`."""

from groot.config import Settings
from groot.servers.recall.server import build_server
from groot.storage.journal import Journal


def main() -> None:
    settings = Settings()
    build_server(Journal(settings.journal_path), tz=settings.tz).run("stdio")


if __name__ == "__main__":
    main()
