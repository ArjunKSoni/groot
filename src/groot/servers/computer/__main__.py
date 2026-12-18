"""Run the computer server over stdio: `python -m groot.servers.computer`."""

from groot.config import Settings
from groot.servers.computer.helper import HttpHelper
from groot.servers.computer.server import build_server


def main() -> None:
    build_server(HttpHelper(Settings().helper_link_path)).run("stdio")


if __name__ == "__main__":
    main()
