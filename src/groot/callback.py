"""The browser's answer to a sign-in, caught on a loopback port, and calling a sign-in off.

A command that waits for the browser is a process on a computer, ended like any other. In
the app on a phone it is a thread, which ends only when it looks: every wait for the
browser asks `check` now and then whether the user called it off.
"""

from collections.abc import Callable, Mapping
from contextvars import ContextVar
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from groot.errors import AuthError

# The only address a sign-in comes back to.
HOST = "127.0.0.1"
# How often a wait looks whether it was called off.
LOOK_SECONDS = 1.0

called_off: ContextVar[Callable[[], bool] | None] = ContextVar("called_off", default=None)


def check() -> None:
    """Raises once the user has called the sign-in off."""
    is_called_off = called_off.get()
    if is_called_off is not None and is_called_off():
        raise AuthError("the sign-in was cancelled")


def wait_for_callback(
    port: int, path: str, accepts: Callable[[Mapping[str, str]], bool] = lambda _: True
) -> dict[str, str]:
    """What the browser came back with at `path`. Other requests, and those `accepts`
    doesn't want, are turned away and waited past."""
    received: dict[str, str] = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            given = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            ours = parsed.path == path and accepts(given)
            if ours:
                received.update(given)
            self.send_response(200 if ours else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Groot: you can close this tab." if ours else b"Not found.")

        def log_message(self, format: str, *args: object) -> None:
            return  # keep the authorization code out of the terminal

    with HTTPServer((HOST, port), Callback) as server:
        server.timeout = LOOK_SECONDS
        while not received:
            server.handle_request()
            check()
    return received
