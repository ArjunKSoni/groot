import pytest

from groot.agent.speech import SpokenReply


def stream(reply: SpokenReply, text: str, piece: int = 4) -> None:
    for start in range(0, len(text), piece):
        reply.feed(text[start : start + piece])


def test_each_sentence_goes_out_once_it_is_complete() -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=False)

    # Act
    stream(reply, "You have two meetings. The first is at 3.5 hours from now")

    # Assert
    assert said == ["You have two meetings."]


def test_the_rest_goes_out_when_the_turn_ends() -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=False)
    text = "You have two meetings. The first is at 10.\n- Standup\nDone"
    stream(reply, text)

    # Act
    whole = reply.finish(text)

    # Assert
    assert whole
    assert said == ["You have two meetings.", "The first is at 10.", "- Standup", "Done"]


def test_a_short_reply_goes_out_whole_at_the_end() -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=False)
    stream(reply, "Done.")

    # Act
    whole = reply.finish("Done.")

    # Assert
    assert whole
    assert said == ["Done."]


@pytest.mark.parametrize("text", ["[quiet]Opened YouTube. It plays now.", "  [QUIET] Opened."])
def test_a_reply_marked_quiet_after_a_step_is_held_back(text: str) -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=True)
    stream(reply, text, piece=2)

    # Act
    whole = reply.finish(text)

    # Assert
    assert not whole
    assert said == []


def test_a_turn_that_did_not_stream_is_left_to_the_client() -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=False)

    # Act
    whole = reply.finish("Done.")

    # Assert
    assert not whole
    assert said == []


@pytest.mark.parametrize(
    "text",
    ["[quiet]: The sky is blue. Air scatters it.", "[quiet] The sky is blue. Air scatters it."],
)
def test_a_mark_that_cannot_keep_it_quiet_is_dropped_and_the_reply_streams(text: str) -> None:
    # Arrange
    said: list[str] = []
    reply = SpokenReply(said.append, may_stay_quiet=False)
    stream(reply, text, piece=3)

    # Act
    whole = reply.finish(text)

    # Assert
    assert whole
    assert said == ["The sky is blue.", "Air scatters it."]
