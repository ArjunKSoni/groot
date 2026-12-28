"""One conversation on all of the user's devices (core/conversations.py)."""

from datetime import datetime, timedelta

import pytest

from groot.agent.loop import Conversation
from groot.config import Settings
from groot.core.conversations import Carried, Conversations, Talk
from groot.domain.permissions import RunState
from tests.conftest import IST, ScriptedProvider, ScriptedSession

NOW = datetime(2027, 1, 4, 9, 0, tzinfo=IST)
WINDOW = timedelta(minutes=5)


class Side:
    """The conversation as one device has it."""

    def __init__(self, settings: Settings, name: str, *, now: datetime = NOW) -> None:
        self._provider = ScriptedProvider(settings, [])
        self.now = now
        self.told = 0
        self.talks = Conversations(WINDOW, device=name, model="scripted", take_up=self._take_up)
        self.talks.changed = self._changed

    def _changed(self) -> None:
        self.told += 1

    def _take_up(self, carried: Carried) -> Conversation:
        state = RunState(read_untrusted=carried.read_untrusted, said=list(carried.said))
        return Conversation(
            ScriptedSession(self._provider),
            state,
            questions=carried.questions,
            past=list(carried.past),
        )

    def new(self) -> Conversation:
        return Conversation(ScriptedSession(self._provider))

    def later(self, **time: float) -> None:
        self.now += timedelta(**time)

    def ask(self, question: str) -> Conversation:
        """The user asks something, and the model starts on it."""
        self.talks.asks(question, self.now)
        talk = self.talks.take(self.now) or self.new()
        self.talks.tell(talk, self.now)
        talk.questions += 1
        return talk

    def answer(self, question: str, talk: Conversation, *, tainted: bool = False) -> None:
        talk.state.read_untrusted = talk.state.read_untrusted or tainted
        self.talks.add(talk, question, "Done.", self.now)
        self.talks.finish(talk, question, self.now)

    def says(self, question: str, *, tainted: bool = False) -> Conversation:
        talk = self.ask(question)
        self.answer(question, talk, tainted=tainted)
        return talk

    def hears(self, other: "Side") -> bool:
        talk = other.talks.talk(other.now)
        assert talk is not None
        # Over JSON, as between machines.
        return self.talks.hear(Talk.model_validate_json(talk.model_dump_json()))

    def goes_on_with(self) -> list[str]:
        """What the next question's conversation knows of, oldest first."""
        talk = self.talks.current(self.now)
        return [] if talk is None else [asked(note.text) for note in talk.past]

    def next_notes(self) -> list[str]:
        """What it would be told besides."""
        return self.ask("next?").notes


def asked(text: str) -> str:
    return text.partition("Asked: ")[2].partition(" Answered: ")[0]


@pytest.fixture
def mac(settings: Settings) -> Side:
    return Side(settings, "Mac")


@pytest.fixture
def pi(settings: Settings) -> Side:
    return Side(settings, "Pi")


def test_the_next_device_goes_on_with_the_conversation(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("three cases?", tainted=True)

    # Act
    whole = pi.hears(mac)

    # Assert
    assert whole
    talk = pi.talks.take(pi.now)
    assert talk is not None
    assert (talk.questions, talk.state.read_untrusted) == (1, True)
    assert [asked(note.text) for note in talk.past] == ["three cases?"]


def test_the_one_asked_last_is_gone_on_with_and_told_of_the_other(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    pi.hears(mac)
    on_mac = mac.ask("on the mac")
    pi.later(seconds=2)
    pi.says("on the pi")
    mac.answer("on the mac", on_mac)

    # Act
    pi.hears(mac)
    mac.hears(pi)

    # Assert
    for side in (mac, pi):
        assert side.goes_on_with() == ["first", "on the pi"]
        (note,) = side.next_notes()
        assert "on the mac" in note
        assert ("“Mac”" in note) == (side is pi)


def test_an_answer_that_comes_after_a_later_question_elsewhere_is_told(mac: Side, pi: Side) -> None:
    # Arrange
    on_mac = mac.ask("slow one")
    pi.later(seconds=2)
    pi.says("quick one")
    mac.hears(pi)

    # Act
    mac.answer("slow one", on_mac)

    # Assert
    assert mac.goes_on_with() == ["quick one"]
    pi.hears(mac)
    assert "slow one" in pi.next_notes()[0]


def test_two_questions_at_once_on_one_device_stay_apart(mac: Side) -> None:
    # Arrange
    slow = mac.ask("slow one")
    mac.later(seconds=1)
    mac.says("quick one")

    # Act
    mac.answer("slow one", slow)

    # Assert
    assert mac.goes_on_with() == ["quick one"]
    assert mac.next_notes() == []


def test_what_a_conversation_was_told_is_not_told_again(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    pi.hears(mac)
    mac.talks.note("The user said “open YouTube”; Groot did it.", mac.now)
    pi.hears(mac)
    pi.later(seconds=5)
    told = pi.says("second")

    # Act
    mac.hears(pi)

    # Assert
    assert "open YouTube" in told.notes[0]
    assert mac.next_notes() == []


def test_hearing_the_same_again_changes_nothing(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    mac.talks.note("Something was done.", mac.now)
    pi.hears(mac)

    # Act
    pi.hears(mac)
    mac.hears(pi)

    # Assert
    assert len(pi.next_notes()) == 1
    assert len(mac.next_notes()) == 1


def test_starting_fresh_on_one_device_is_fresh_on_all(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    pi.hears(mac)
    mac.talks.note("Something was done.", mac.now)
    pi.hears(mac)
    running = pi.ask("still running")

    # Act
    mac.talks.forget(mac.now + timedelta(seconds=1))
    pi.hears(mac)
    pi.answer("still running", running)

    # Assert
    assert pi.goes_on_with() == []
    assert pi.next_notes() == []


def test_a_question_after_a_fresh_start_goes_everywhere(mac: Side, pi: Side) -> None:
    # Arrange
    pi.says("old")
    mac.hears(pi)
    # Its clock is behind the other's.
    mac.now -= timedelta(seconds=30)
    mac.talks.forget(mac.now)
    mac.says("new")

    # Act
    pi.hears(mac)

    # Assert
    assert pi.goes_on_with() == ["new"]


def test_a_note_alone_leaves_the_conversation_out(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    pi.hears(mac)
    mac.talks.note("Something was done.", mac.now)
    short = mac.talks.talk(mac.now)
    assert short is not None

    # Act
    whole = pi.talks.hear(short.model_copy(update={"conversation": None}))

    # Assert
    assert whole
    assert pi.goes_on_with() == ["first"]
    assert "Something was done." in pi.next_notes()[0]


def test_one_that_lacks_the_conversation_says_so(mac: Side, pi: Side) -> None:
    # Arrange
    mac.says("first")
    short = mac.talks.talk(mac.now)
    assert short is not None

    # Act
    whole = pi.talks.hear(short.model_copy(update={"conversation": None}))

    # Assert
    assert not whole


@pytest.mark.parametrize("tainted", [True, False])
def test_what_it_is_told_from_elsewhere_makes_it_as_careful(
    mac: Side, pi: Side, tainted: bool
) -> None:
    # Arrange
    on_mac = mac.ask("what did they write?")
    pi.later(seconds=2)
    pi.says("on the pi")
    mac.answer("what did they write?", on_mac, tainted=tainted)
    pi.hears(mac)

    # Act
    talk = pi.ask("and now?")

    # Assert
    assert "what did they write?" in talk.notes[0]
    assert talk.state.read_untrusted is tainted


def test_what_it_was_on_here_is_told_to_the_one_gone_on_with(mac: Side, pi: Side) -> None:
    # Arrange
    pi.says("on the pi")
    mac.later(seconds=2)
    mac.says("on the mac")

    # Act
    pi.hears(mac)

    # Assert
    assert pi.goes_on_with() == ["on the mac"]
    (note,) = pi.next_notes()
    assert "on the pi" in note


def test_a_device_that_missed_the_fresh_start_brings_nothing_back(mac: Side, pi: Side) -> None:
    # Arrange
    pi.says("old")
    pi.talks.note("Something was done.", pi.now)
    mac.talks.forget(mac.now + timedelta(seconds=1))

    # Act
    mac.hears(pi)

    # Assert
    assert mac.goes_on_with() == []
    assert mac.next_notes() == []


def test_what_was_found_in_the_background_follows_the_user(mac: Side, pi: Side) -> None:
    # Arrange
    working = mac.ask("long work")
    before = mac.new()
    mac.talks.keep(before, mac.now)
    pi.hears(mac)
    mac.talks.add(working, "long work", "Found.", mac.now)

    # Act
    replaced = mac.talks.replace(before, working, mac.now)
    pi.hears(mac)

    # Assert
    assert replaced
    assert pi.goes_on_with() == ["long work"]


def test_an_old_conversation_is_not_passed_on(mac: Side) -> None:
    # Arrange
    mac.says("first")

    # Act
    mac.later(minutes=6)

    # Assert
    assert mac.talks.talk(mac.now) is None
    assert mac.talks.version(mac.now) == ""


def test_the_others_are_told_of_every_change(mac: Side) -> None:
    # Act
    mac.says("first")
    mac.talks.note("Something was done.", mac.now)
    mac.talks.forget(mac.now)

    # Assert
    assert mac.told == 3


def test_a_third_device_can_have_it_from_the_second(
    mac: Side, pi: Side, settings: Settings
) -> None:
    # Arrange
    mac.says("first")
    pi.hears(mac)
    desk = Side(settings, "Desk")

    # Act
    desk.hears(pi)

    # Assert
    assert desk.goes_on_with() == ["first"]


def test_taking_up_a_conversation_waits_until_it_is_needed(settings: Settings, mac: Side) -> None:
    # Arrange
    opened: list[Carried] = []

    def take_up(carried: Carried) -> Conversation:
        opened.append(carried)
        return Conversation(ScriptedSession(ScriptedProvider(settings, [])))

    pi = Conversations(WINDOW, device="Pi", model="scripted", take_up=take_up)
    mac.says("first")
    talk = mac.talks.talk(mac.now)
    assert talk is not None

    # Act
    pi.hear(talk)
    before = len(opened)
    pi.current(NOW)
    pi.take(NOW)

    # Assert
    assert (before, len(opened)) == (0, 1)
