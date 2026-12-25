"""What something said means for a running task, decided in code."""

import pytest

from groot.domain.intent import (
    COMPLETE,
    FASTEST,
    UNFINISHED,
    Intent,
    addressed,
    classify,
    looks_at_screen,
    pause_scale,
    steers,
    without_queue_words,
)


@pytest.mark.parametrize(
    ("said", "intent"),
    [
        ("Stop.", Intent.STOP),
        ("okay stop it", Intent.STOP),
        ("cancel that", Intent.STOP),
        ("never mind", Intent.STOP),
        ("That's all, thanks", Intent.END),
        ("you can stop now", Intent.END),
        ("stop controlling my mac", Intent.END),
        ("hold on", Intent.PAUSE),
        ("wait a second", Intent.PAUSE),
        ("pause", Intent.PAUSE),
        ("continue", Intent.RESUME),
        ("okay go ahead", Intent.RESUME),
        ("No, the other one", Intent.CORRECTION),
        ("actually make it blue", Intent.CORRECTION),
        ("wait, open the second link instead", Intent.CORRECTION),
        ("then open my calendar", Intent.QUEUE),
        ("after that email it to Ariel", Intent.QUEUE),
        ("um", Intent.FILLER),
        ("okay thanks", Intent.FILLER),
        ("", Intent.FILLER),
        ("open YouTube and play lo-fi", Intent.REQUEST),
    ],
)
def test_utterances_are_sorted_by_what_they_do_to_a_task(said: str, intent: Intent) -> None:
    # Act
    got = classify(said)

    # Assert
    assert got is intent


def test_a_stop_word_inside_a_long_sentence_does_not_stop() -> None:
    # Act
    got = classify("stop the timer on my phone when the bread is done please")

    # Assert
    assert got is Intent.REQUEST


@pytest.mark.parametrize(
    ("intent", "steering"),
    [
        (Intent.STOP, True),
        (Intent.CORRECTION, True),
        (Intent.FILLER, False),
        (Intent.REQUEST, False),
    ],
)
def test_only_steering_intents_change_a_running_task(intent: Intent, steering: bool) -> None:
    # Act
    got = steers(intent)

    # Assert
    assert got is steering


def test_queue_words_are_dropped_from_the_queued_request() -> None:
    # Act
    request = without_queue_words("And then open my calendar")

    # Assert
    assert request == "open my calendar"


@pytest.mark.parametrize(
    ("partial", "scale"),
    [
        ("stop", FASTEST),
        ("hold on", COMPLETE),
        ("Scroll down.", COMPLETE),
        ("open the", UNFINISHED),
        ("search for cats and", UNFINISHED),
        ("open notes", COMPLETE),
        ("search youtube for lofi", COMPLETE),
        ("open the", UNFINISHED),
        ("I like cats", 1.0),
        ("", 1.0),
    ],
)
def test_the_end_of_turn_pause_follows_the_words(partial: str, scale: float) -> None:
    # Act
    got = pause_scale(partial)

    # Assert
    assert got == scale


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("open Slack", True),
        ("search YouTube for lofi beats", True),
        ("can you show me the weather", True),
        # A question over a running task may be anyone's: say "Groot, ..." to ask it.
        ("what's on my calendar", False),
        ("What do you want for dinner?", False),
        ("he said he would call later", False),
        ("the game was great last night", False),
        ("", False),
    ],
)
def test_a_new_command_is_told_from_talk_around_the_user(said: str, meant: bool) -> None:
    # Act
    got = addressed(said)

    # Assert
    assert got is meant


@pytest.mark.parametrize(
    ("said", "looks"),
    [
        ("close the other tabs", True),
        ("click play", True),
        ("what does this error mean", True),
        ("what's on my calendar tomorrow", False),
        ("remember that this is my work laptop", False),
        ("add milk to my to do list", False),
        ("", False),
        ("play some lofi beats on YouTube", False),
        ("open youtube and play some jazz", False),
        ("search spotify for believer", False),
        ("play the second video on YouTube", True),
        ("close youtube", True),
    ],
)
def test_a_task_on_the_screen_is_told_from_one_that_needs_none(said: str, looks: bool) -> None:
    # Act
    got = looks_at_screen(said)

    # Assert
    assert got is looks
