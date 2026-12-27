"""Run the toolbox server over stdio: `python -m groot.servers.toolbox`."""

from datetime import timedelta

from groot.config import Settings
from groot.servers.toolbox.gate import Gate
from groot.servers.toolbox.server import build_server
from groot.servers.toolbox.store import ToolboxStore
from groot.storage.this_device import this_device


def main() -> None:
    settings = Settings()
    build_server(
        ToolboxStore(settings.toolbox_path, device=this_device(settings.data_dir)),
        Gate(data_dir=settings.data_dir),
        tz=settings.tz,
        retention=timedelta(days=settings.retention_days),
        timers=settings.scheduler_enabled
        # With other devices, any of them may show what a timer has to say.
        and (settings.notify_channel != "none" or settings.shared_settings_path.exists()),
    ).run("stdio")


if __name__ == "__main__":
    main()
