import argparse
import json
from pathlib import Path
from typing import Any

import pytest

from groot import client
from groot.cli import _parser, cmd_client_settings, cmd_confirm, cmd_tools
from groot.config import Settings
from groot.errors import GrootError


def printed(capsys: pytest.CaptureFixture[str], settings: Settings) -> dict[str, Any]:
    cmd_client_settings(settings, argparse.Namespace())
    data: dict[str, Any] = json.loads(capsys.readouterr().out)
    return data


def test_helper_starts_the_service_and_ocp_on_this_mac(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # Arrange
    settings = Settings(
        timezone="Asia/Kolkata",
        data_dir=tmp_path,
        llm_provider="openai_compatible",
        compat_base_url="http://127.0.0.1:3456/v1",
        voice_locale="hi-IN",
        _env_file=None,
    )

    # Act
    data = printed(capsys, settings)

    # Assert
    assert data == {
        "service_health_url": "http://127.0.0.1:8765/health",
        "start_service": True,
        "ocp_health_url": "http://127.0.0.1:3456/health",
        "log_dir": str(tmp_path / "logs"),
        "tmp_dir": str(tmp_path / "tmp"),
        "trace_path": str(tmp_path / "trace.db"),
        "helper_link_path": str(tmp_path / "helper.json"),
    }


def test_nothing_to_start_for_a_remote_service_or_another_provider(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # Arrange
    settings = Settings(
        timezone="Asia/Kolkata",
        data_dir=tmp_path,
        llm_provider="anthropic",
        service_url="https://groot-box.example.ts.net",
        _env_file=None,
    )

    # Act
    data = printed(capsys, settings)

    # Assert
    assert data["start_service"] is False
    assert data["ocp_health_url"] is None
    assert data["service_health_url"] == "https://groot-box.example.ts.net/health"


RATE_TOOL = {
    "id": "a1b2c3d4",
    "name": "exchange_rate",
    "purpose": "Looks up a rate.",
    "script": "async def main():\n    return 1",
    "on": True,
    "sites": ["api.example.com"],
    "folders": [],
    "uses": [],
    "runs": 2,
    "last_run": "2026-12-26T09:14:00+05:30",
    "last_error": "",
    "timers": [
        {"id": "t1", "title": "Rupee", "next": "", "repeats": "every day at 09:00", "paused": False}
    ],
}


class Service:
    """Stands in for the running service and keeps what was asked of it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[tuple[str, str, object]] = []
        monkeypatch.setattr(client, "request", self._request)

    def _request(
        self, _: Settings, method: str, path: str, payload: object = None, **__: object
    ) -> Any:
        if (method, path) == ("GET", "/tools"):
            gone = {"id": "e5f6a7b8", "name": "dice", "purpose": "Rolls a die."}
            return {"tools": [RATE_TOOL], "deleted": [gone], "why_not": ""}
        self.asked.append((method, path, payload))
        return {"status": "executed", "output": "first\nsecond"}


def test_tools_lists_what_each_may_read(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange
    Service(monkeypatch)

    # Act
    cmd_tools(settings, _parser().parse_args(["tools"]))

    # Assert
    shown = capsys.readouterr().out
    assert "[a1b2c3d4] exchange_rate: Looks up a rate." in shown
    assert "may read: api.example.com" in shown
    assert "timer [t1] Rupee: every day at 09:00" in shown
    assert "dice (deleted)" in shown


@pytest.mark.parametrize(
    ("words", "asked"),
    [
        (["off", "exchange_rate"], ("POST", "/tools/a1b2c3d4/off", None)),
        (["on", "a1b2c3d4"], ("POST", "/tools/a1b2c3d4/on", None)),
        (["back", "exchange_rate"], ("POST", "/tools/a1b2c3d4/back", None)),
        (["delete", "exchange_rate"], ("DELETE", "/tools/a1b2c3d4", None)),
        (["restore", "dice"], ("POST", "/tools/e5f6a7b8/restore", None)),
        (["cancel-timer", "t1"], ("DELETE", "/timers/t1", None)),
        (
            ["remove-access", "exchange_rate", "api.example.com"],
            ("DELETE", "/tools/a1b2c3d4/access", {"access": "api.example.com"}),
        ),
    ],
)
def test_tools_changes_one(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    words: list[str],
    asked: tuple[str, str, object],
) -> None:
    # Arrange
    service = Service(monkeypatch)

    # Act
    cmd_tools(settings, _parser().parse_args(["tools", *words]))

    # Assert
    assert service.asked == [asked]


def test_tools_knows_only_those_that_are_there(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    Service(monkeypatch)
    args = _parser().parse_args(["tools", "off", "nope"])

    # Act & Assert
    with pytest.raises(GrootError, match="no made tool 'nope'"):
        cmd_tools(settings, args)


def test_confirm_for_the_helper_keeps_every_line_of_the_result(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange
    service = Service(monkeypatch)

    # Act
    cmd_confirm(settings, _parser().parse_args(["confirm", "p1", "--json"]))

    # Assert
    assert json.loads(capsys.readouterr().out)["output"] == "first\nsecond"
    assert service.asked == [("POST", "/actions/p1/confirm", None)]
