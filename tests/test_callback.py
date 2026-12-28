"""The browser's answer to a sign-in, and calling one off."""

import socket
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest

from groot import callback
from groot.errors import AuthError


@pytest.fixture
def off() -> Iterator[threading.Event]:
    """Set to call off what this test waits for."""
    event = threading.Event()
    token = callback.called_off.set(event.is_set)
    yield event
    callback.called_off.reset(token)


@pytest.fixture
def port() -> int:
    with socket.socket() as free:
        free.bind((callback.HOST, 0))
        found: int = free.getsockname()[1]
    return found


def come_back(port: int, *paths: str) -> list[int]:
    """What the browser is told at each of `paths`, one after another."""
    with httpx2.Client(transport=httpx2.HTTPTransport(retries=20)) as browser:
        return [browser.get(f"http://127.0.0.1:{port}{path}").status_code for path in paths]


def test_what_isnt_the_answer_is_turned_away(port: int) -> None:
    # Arrange
    paths = ("/favicon.ico", "/back?state=old&code=1", "/back?state=new&code=2")

    # Act
    with ThreadPoolExecutor() as pool:
        told = pool.submit(come_back, port, *paths)
        received = callback.wait_for_callback(
            port, "/back", lambda given: given.get("state") == "new"
        )

    # Assert
    assert received == {"state": "new", "code": "2"}
    assert told.result() == [404, 404, 200]


def test_a_sign_in_called_off_ends_and_frees_its_port(
    port: int, off: threading.Event, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setattr(callback, "LOOK_SECONDS", 0.01)
    off.set()

    # Act
    with pytest.raises(AuthError, match="cancelled"):
        callback.wait_for_callback(port, "/back")
    off.clear()
    with ThreadPoolExecutor() as pool:
        pool.submit(come_back, port, "/back?code=2")
        again = callback.wait_for_callback(port, "/back")

    # Assert
    assert again == {"code": "2"}
