import asyncio
import queue
import threading
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import AudioInput, FrameSource
from groot.voice.base import Synthesizer, Transcriber, TranscriptStream
from groot.voice.chimes import Chimes
from groot.voice.endpoint import Endpointer
from groot.voice.link import log_emitter, send, serve
from groot.voice.phrases import after_wake, phrases
from groot.voice.runtime import ClientAbilities, Engines, VoiceRuntime
from groot.voice.wake.phrase import PhraseWake


class Microphone(AudioInput, FrameSource):
    def __init__(self) -> None:
        self.frames: queue.Queue[bytes] = queue.Queue()
        self.opened = False

    def open(self) -> FrameSource:
        self.opened = True
        return self

    def close(self) -> None:
        self.opened = False

    def read(self, timeout: float) -> bytes | None:
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def say(self, text: str = "", silence: int = 15) -> None:
        if text:
            self.frames.put(text.encode())
        for _ in range(silence):
            self.frames.put(b"")


class Words(TranscriptStream):
    def __init__(self, batch: bool) -> None:
        self.batch = batch
        self.heard: list[str] = []

    def feed(self, frame: bytes) -> bool:
        if frame:
            self.heard.append(frame.decode())
        return bool(frame)

    def partial(self) -> str:
        return "" if self.batch else self.finish()

    def finish(self) -> str:
        return " ".join(self.heard)

    def cancel(self) -> None:
        self.heard.clear()


class Listener(Transcriber):
    batch = False

    def prepare(self) -> None:
        pass

    def open(self) -> TranscriptStream:
        return Words(self.batch)


class Speaker(Synthesizer):
    def __init__(self, settings: Settings, mic: Microphone) -> None:
        super().__init__(settings)
        self.mic = mic
        self.speech: list[tuple[str, bool]] = []

    def prepare(self) -> None:
        pass

    def speak(self, text: str) -> None:
        self.speech.append((text, self.mic.opened))

    def stop(self) -> None:
        pass


class Device:
    def __init__(self, settings: Settings, *, desktop: bool = False) -> None:
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.mic = Microphone()
        self.listener = Listener(settings)
        self.speaker = Speaker(settings, self.mic)
        self.requests: list[dict[str, object]] = []
        self.resets = 0
        self.delay = threading.Event()
        self.delay.set()
        self.sent = threading.Event()
        self.reply: dict[str, Any] = {"answer": "Done", "proposals": [{"id": "p"}]}
        self.runtime = VoiceRuntime(
            settings,
            Engines(
                self.listener, self.speaker, PhraseWake(settings, self.listener), self.mic, Chimes()
            ),
            self,
            self.events.put,
            ClientAbilities(can_fill=desktop, can_control=desktop),
        )

    def ask(self, event: dict[str, object]) -> dict[str, Any]:
        self.requests.append(event)
        self.sent.set()
        self.delay.wait(3)
        return self.reply

    def reset(self) -> None:
        self.resets += 1

    def command(self, command: str, **fields: object) -> None:
        self.runtime.handle({"command": command, **fields})

    def wait(self, kind: str) -> dict[str, Any]:
        while True:
            event = self.events.get(timeout=3)
            if kind in (event.get("state"), event["event"]):
                return event


@pytest.fixture
def device(settings: Settings) -> Iterator[Device]:
    device = Device(settings)
    yield device
    device.delay.set()
    device.runtime.close()


@pytest.mark.parametrize("batch", [False, True])
def test_only_the_question_after_wake_and_awake_followups_leave_the_device(
    device: Device, batch: bool
) -> None:
    # Arrange
    device.listener.batch = batch
    device.mic.say("unrelated speech")
    device.mic.say("Hey Groot, what is on tomorrow?")
    device.mic.say("And Friday?")
    device.mic.say("Thanks Groot.")
    device.mic.say("private background words")

    # Act
    device.command("arm")
    device.wait("armed")
    device.wait("armed")

    # Assert
    assert [request["text"] for request in device.requests] == [
        "what is on tomorrow?",
        "And Friday?",
    ]
    assert all(
        r["in_session"] and not r["can_fill"] and not r["can_control"] for r in device.requests
    )
    assert (
        device.speaker.speech == [("Done\nNothing has run yet: it waits for your OK.", False)] * 2
    )
    assert device.resets == 1


def test_silence_requires_wake_again_and_disarming_closes_the_mic(device: Device) -> None:
    # Arrange
    device.mic.say("hey groot")
    device.mic.say(silence=205)
    device.mic.say("ignored")
    device.mic.say("Hey Groot, hello")
    device.command("arm")
    device.wait("armed")
    device.wait("armed")
    device.wait("reply")

    # Act
    device.command("toggle")

    # Assert
    assert [request["text"] for request in device.requests] == ["hello"]
    assert not device.mic.opened
    assert not device.runtime.armed
    assert device.runtime.state == "idle"
    assert device.resets == 2


def test_short_hold_is_discarded(device: Device) -> None:
    # Arrange
    device.mic.say("not a question")
    device.command("hold_start")
    device.wait("level")

    # Act
    device.command("hold_cancel")
    device.wait("idle")

    # Assert
    assert not device.requests
    assert not device.mic.opened


def test_screen_hold_waits_for_the_helper_and_drops_the_capture(settings: Settings) -> None:
    # Arrange
    device = Device(settings, desktop=True)
    screen = settings.data_dir / "tmp" / "screen-test.json"
    screen.parent.mkdir()
    screen.write_text('{"app":"Editor","text":"from screen"}')
    device.mic.say("what is here?")
    device.command("hold_start")
    device.wait("level")

    # Act
    device.command("hold_end", screen=str(screen))
    heard = device.wait("heard")
    device.command("proceed", turn=heard["turn"], can_fill=False)
    device.wait("idle")
    device.runtime.close()

    # Assert
    assert not screen.exists()
    assert device.requests[0]["can_control"]
    assert not device.requests[0]["can_fill"]
    assert not device.requests[0]["in_session"]
    assert device.requests[0]["screen"] == {
        "app": "Editor",
        "text": "from screen",
        "title": "",
        "image_base64": None,
        "image_media_type": "image/jpeg",
    }


def hold_and_ask(device: Device, question: str) -> list[dict[str, Any]]:
    """Asks one held question and returns every event until the runtime is idle again."""
    device.mic.say(question)
    device.command("hold_start")
    device.wait("level")
    device.command("hold_end")
    events: list[dict[str, Any]] = []
    while not events or events[-1].get("state") != "idle":
        events.append(device.events.get(timeout=3))
    return events


def test_a_quiet_reply_is_shown_but_never_starts_speaking(device: Device) -> None:
    # Arrange
    device.reply = {"answer": "Opened Spotify.", "proposals": [], "speak": False}

    # Act
    events = hold_and_ask(device, "open spotify")

    # Assert
    assert {"event": "reply", "reply": device.reply} in events
    assert "speaking" not in [e.get("state") for e in events]
    assert device.speaker.speech == []


def test_a_reply_meant_to_be_heard_is_spoken(device: Device) -> None:
    # Arrange
    device.reply = {"answer": "No, design review 3 to 4.", "proposals": [], "speak": True}

    # Act
    events = hold_and_ask(device, "am I free at 3?")

    # Assert
    assert "speaking" in [e.get("state") for e in events]
    assert device.speaker.speech == [("No, design review 3 to 4.", False)]


def test_stop_suppresses_a_late_reply(device: Device) -> None:
    # Arrange
    device.delay.clear()
    device.mic.say("a question")
    device.command("hold_start")
    device.wait("level")
    device.command("hold_end")
    device.sent.wait(2)

    # Act
    device.command("stop")
    device.wait("stopped")
    device.delay.set()
    device.wait("idle")

    # Assert
    assert not device.speaker.speech


def test_confirmation_returns_only_to_the_requesting_card(device: Device) -> None:
    # Arrange
    device.mic.say("yes")

    # Act
    device.command("hear_one", id="card")
    event = device.wait("heard_one")

    # Assert
    assert event == {"event": "heard_one", "text": "yes", "id": "card"}
    assert not device.requests


def test_auto_arm_waits_for_runtime_readiness(settings: Settings) -> None:
    # Arrange
    settings.voice_arm_at_start = True
    device = Device(settings)

    # Act
    device.runtime.ready()
    ready = device.wait("ready")
    armed = device.wait("armed")
    device.runtime.close()

    # Assert
    assert not ready["armed"]
    assert armed["armed"]


@pytest.mark.parametrize(
    ("said", "question"),
    [
        ("Hey, Groot! What's next?", "What's next?"),
        ("Groot, hello", "hello"),
        ("hey groot", ""),
        ("unrelated words hey groot, update", "update"),
    ],
)
def test_wake_words_are_stripped(said: str, question: str) -> None:
    # Act
    result = after_wake(said, phrases("hey groot"))

    # Assert
    assert result == question


def test_endpointer_limits_uninterrupted_speech_to_thirty_seconds() -> None:
    # Arrange
    end = Endpointer(1.2)
    for second in range(31):
        end.heard(second)

    # Act
    finished = end.finished(30)

    # Assert
    assert finished


def test_journal_never_includes_spoken_text_or_error_details(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    emit = log_emitter()

    # Act
    for kind in ("heard", "reply", "error", "level"):
        emit({"event": kind, "text": "private", "message": "private"})

    # Assert
    assert "private" not in capsys.readouterr().err


@pytest.mark.anyio
async def test_socket_is_private_and_cannot_inject_helper_commands(device: Device) -> None:
    # Arrange
    with TemporaryDirectory(dir="/tmp") as folder:
        path = Path(folder) / "voice.sock"
        server = asyncio.create_task(serve(device.runtime, path, stdio=False))
        await asyncio.to_thread(device.wait, "ready")

        # Act
        try:
            status = await asyncio.to_thread(send, path, {"command": "status"})
            mode = await asyncio.to_thread(path.stat)
            with pytest.raises(VoiceError, match="voice-ctl"):
                await asyncio.to_thread(send, path, {"command": "hold_end", "screen": "other"})
        finally:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)

        # Assert
        assert mode.st_mode & 0o777 == 0o600
        assert status == {"armed": False, "state": "idle"}
