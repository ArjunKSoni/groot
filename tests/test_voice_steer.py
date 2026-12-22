"""Hearing what the user says to a running task, and nothing else."""

import threading
from typing import Any, cast

import pytest

from groot.domain.intent import Intent
from groot.voice.base import Microphone, Transcriber
from groot.voice.endpoint import Endpointer
from groot.voice.steer import SteerListener


def listener(steered: list[tuple[str, Intent]]) -> SteerListener:
    return SteerListener(
        microphone=cast(Microphone, None),
        transcriber=cast(Transcriber, None),
        speech=threading.Lock(),
        yield_mic=threading.Event(),
        pause=1.2,
        wake=[["hey", "groot"], ["groot"]],
        steer=lambda text, intent: steered.append((text, intent)),
        emit=lambda event: None,
    )


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("stop", [("stop", Intent.STOP)]),
        ("No, the other one.", [("No, the other one.", Intent.CORRECTION)]),
        ("then open my calendar", [("then open my calendar", Intent.QUEUE)]),
        ("Groot, also mute the tab", [("also mute the tab", Intent.REQUEST)]),
        ("and then he said the meeting moved to Friday", []),
        ("did you see the game last night", []),
        ("mm okay", []),
    ],
)
def test_only_what_is_said_to_the_task_steers_it(
    said: str, expected: list[tuple[str, Intent]]
) -> None:
    # Arrange
    steered: list[tuple[str, Intent]] = []
    hearing = listener(steered)

    # Act
    hearing.heard(said)

    # Assert
    assert steered == expected


def test_a_confirmation_card_takes_the_microphone_from_the_listener() -> None:
    # Arrange
    speech = threading.Lock()
    yield_mic = threading.Event()
    yield_mic.set()
    opened: list[Any] = []

    class Mic:
        def open(self) -> None:
            opened.append(True)

    hearing = SteerListener(
        microphone=cast(Microphone, Mic()),
        transcriber=cast(Transcriber, None),
        speech=speech,
        yield_mic=yield_mic,
        pause=1.2,
        wake=[],
        steer=lambda text, intent: None,
        emit=lambda event: None,
    )

    # Act
    hearing.step()

    # Assert
    assert opened == []
    assert not speech.locked()


def test_a_plainly_finished_command_ends_the_turn_sooner() -> None:
    # Arrange
    endpointer = Endpointer(pause=1.2)
    endpointer.heard(1.0)
    endpointer.adjust(0.35)

    # Act
    early = endpointer.finished(1.0 + 0.45)

    # Assert
    assert early


def test_an_unfinished_sentence_waits_longer() -> None:
    # Arrange
    endpointer = Endpointer(pause=1.2)
    endpointer.heard(1.0)
    endpointer.adjust(1.6)

    # Act
    waiting = endpointer.finished(1.0 + 1.3)

    # Assert
    assert not waiting


def test_the_pause_never_drops_below_the_floor() -> None:
    # Arrange
    endpointer = Endpointer(pause=0.5)
    endpointer.adjust(0.1)

    # Act
    used = endpointer.pause_used

    # Assert
    assert used == 0.3
