from typing import Any

import pytest

from groot.client import spoken_reply
from groot.voice.text import speakable
from groot.voice.tts.say import parse_voices


@pytest.mark.parametrize(
    ("answer", "spoken"),
    [
        (
            "You have two things tomorrow:\n- 15:00: **Design review**\n- 23:30: Call",
            "You have two things tomorrow. 15:00: Design review. 23:30: Call.",
        ),
        ("See [link removed] for `details`.", "See for details."),
        ("", ""),
        ("Done!\nShall I remind you?", "Done! Shall I remind you?"),
    ],
)
def test_answers_are_read_without_markup(answer: str, spoken: str) -> None:
    # Act
    result = speakable(answer)

    # Assert
    assert result == spoken


@pytest.mark.parametrize(
    ("body", "spoken"),
    [
        ({"answer": "Opened Spotify.", "speak": False}, None),
        ({"answer": "Free after 3.", "speak": True}, "Free after 3."),
        ({"answer": "Free after 3."}, "Free after 3."),
        (
            {"answer": "Proposed a hold.", "proposals": [{"id": "p"}]},
            "Proposed a hold.\nNothing has run yet: it waits for your OK.",
        ),
    ],
)
def test_only_a_reply_kept_quiet_goes_unspoken(body: dict[str, Any], spoken: str | None) -> None:
    # Act
    result = spoken_reply(body)

    # Assert
    assert result == spoken


def test_say_voices_are_read_from_its_listing_names_with_spaces_included() -> None:
    # Arrange
    listing = (
        "Aman                en_IN    # Hello! My name is Aman.\n"
        "Bad News            en_US    # Hello! My name is Bad News.\n"
        "Eddy (English (UK)) en_GB    # Hello! My name is Eddy.\n"
        "not a voice line\n"
    )

    # Act
    names = parse_voices(listing)

    # Assert
    assert names == ["Aman", "Bad News", "Eddy (English (UK))"]
