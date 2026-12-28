"""Running the service: the same for `groot serve` and for the app on a phone."""

from functools import partial
from pathlib import Path

import uvicorn

from groot.api.app import create_app
from groot.bootstrap import open_services
from groot.config import Settings
from groot.tools.connect import LocalServerFactory


class Service:
    """One start of the service, until it is stopped or has to start again."""

    def __init__(
        self, settings: Settings, env: Path, *, servers: LocalServerFactory | None = None
    ) -> None:
        """`env`: the file the settings were read from. `servers` makes Groot's own servers
        in this process, where none can be started beside it."""
        self._again = False
        app = create_app(
            settings, partial(open_services, env=env, servers=servers), restart=self.restart
        )
        self._server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=settings.host,
                port=settings.port,
                # No log config of uvicorn's own: its lines go through the service's format.
                log_config=None,
                # A client waiting to hear of finished work must not hold up a restart.
                timeout_graceful_shutdown=2,
            )
        )

    @property
    def started(self) -> bool:
        return self._server.started

    def restart(self) -> None:
        """Stops it, to be started again with what has changed meanwhile."""
        self._again = self._server.should_exit = True

    def run(self) -> bool:
        """Runs until it stops. Whether it is to be started again."""
        self._server.run()
        return self._again
