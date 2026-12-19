from typing import Any

import pytest

from groot.client import spoken_reply
from groot.voice.text import speakable


@pytest.mark.parametrize(
    ("answer", "spoken"),
    [
        (
            "You have two things tomorrow:\n- 15:00: **Design review**\n- 23:30: Call",
            "You have two things tomorrow. 15:00: Design review. 23:30: Call.",
        ),
        ("See [link removed] for `details`.", "See for details."),
        ("", ""),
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
