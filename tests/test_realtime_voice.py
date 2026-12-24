"""The Gemini Live trial through `groot voice --realtime-wav`, with Gemini's end
of the session and the speakers faked: no network, no microphone, no sound."""

import base64
import contextlib
import hashlib
import json
import logging
import re
import socket
import sys
import threading
import wave
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest

from groot import cli
from groot.config import Settings
from groot.errors import VoiceError
from groot.voice import realtime

KEY = "test-key-not-a-real-one"
SETUP_COMPLETE: dict[str, Any] = {"setupComplete": {}}
INTERRUPTED: dict[str, Any] = {"serverContent": {"interrupted": True}}
TURN_COMPLETE: dict[str, Any] = {"serverContent": {"turnComplete": True}}
REDIRECT = b"HTTP/1.1 302 Found\r\nLocation: wss://elsewhere.example/\r\nContent-Length: 0\r\n\r\n"


def answer(pcm: bytes) -> dict[str, Any]:
    """A piece of the spoken answer, as Gemini Live sends it."""
    data = base64.b64encode(pcm).decode("ascii")
    part = {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": data}}
    return {"serverContent": {"modelTurn": {"parts": [part]}}}


def question(path: Path, *, rate: int = 16_000, channels: int = 1, frames: int = 4_000) -> bytes:
    """Writes a synthetic WAV question and returns its PCM."""
    pcm = bytes(i % 251 for i in range(frames * channels * 2))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return pcm


class FakeGemini:
    """Gemini Live's end of one session, scripted; it records what it is sent."""

    def __init__(self, *replies: dict[str, Any] | BaseException) -> None:
        self.replies = list(replies)
        self.url = ""
        self.headers: dict[str, str] = {}
        self.sent: list[dict[str, Any]] = []
        self.closed = False
        self.done = threading.Event()

    def connect(self, url: str, headers: Mapping[str, str]) -> "FakeGemini":
        self.url, self.headers = url, dict(headers)
        return self

    def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def recv(self, timeout: float) -> bytes:
        if not self.replies:
            raise TimeoutError
        reply = self.replies.pop(0)
        if not self.replies:
            self.done.set()
        if isinstance(reply, BaseException):
            raise reply
        return json.dumps(reply).encode()  # Live sends its JSON in binary frames

    def close(self) -> None:
        self.closed = True


class FakeSpeakers:
    """Stands in for the Speakers class and records what would have played."""

    def __init__(self) -> None:
        self.played = bytearray()
        self.rates: list[int] = []
        self.aborted = False
        self.wait_for: threading.Event | None = None

    def __call__(self, device_setting: str) -> "FakeSpeakers":
        return self

    def play_chunks(self, chunks: Iterable[bytes], rate: int, stopped: threading.Event) -> None:
        if self.wait_for is not None:
            self.wait_for.wait(5)
        self.rates.append(rate)
        for chunk in chunks:
            self.played += chunk
        self.aborted = stopped.is_set()


class Google:
    """Google's end of one TCP connection, on a socket pair: it answers the
    opening handshake with `reply` and records what it was asked."""

    def __init__(self, reply: Callable[[bytes], bytes]) -> None:
        self.dialed: list[tuple[str, int]] = []
        self.request = b""
        self._ours, self._theirs = socket.socketpair()
        self._reply = reply
        threading.Thread(target=self._serve, daemon=True).start()

    def create_connection(self, address: tuple[str, int], timeout: float) -> socket.socket:
        self.dialed.append(address)
        return self._ours

    def _serve(self) -> None:
        while b"\r\n\r\n" not in self.request and (data := self._theirs.recv(4096)):
            self.request += data
        self._theirs.sendall(self._reply(self.request))
        self._theirs.shutdown(socket.SHUT_WR)
        with contextlib.suppress(OSError):
            while self._theirs.recv(4096):
                continue
        self._theirs.close()


def accept(request: bytes) -> bytes:
    """The 101 answer to a WebSocket opening handshake."""
    key = re.search(rb"sec-websocket-key: (\S+)", request, re.IGNORECASE)
    token = key[1] if key else b""
    digest = hashlib.sha1(token + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
    return (
        b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        b"Sec-WebSocket-Accept: " + base64.b64encode(digest) + b"\r\n\r\n"
    )


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(realtime.KEY_VARIABLE, KEY)


@pytest.fixture
def speakers(monkeypatch: pytest.MonkeyPatch) -> FakeSpeakers:
    fake = FakeSpeakers()
    monkeypatch.setattr(realtime, "Speakers", fake)
    return fake


def gemini(monkeypatch: pytest.MonkeyPatch, *replies: dict[str, Any] | BaseException) -> FakeGemini:
    fake = FakeGemini(*replies)
    monkeypatch.setattr(realtime, "open_websocket", fake.connect)
    return fake


def groot_voice(monkeypatch: pytest.MonkeyPatch, settings: Settings, *args: str) -> None:
    """`groot voice ARGS` as the command line runs it, with these settings."""
    monkeypatch.setattr(cli, "Settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["groot", "voice", *args])
    cli.main()


def test_the_question_is_streamed_and_the_answer_played(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    pcm = question(tmp_path / "q.wav")
    live = gemini(
        monkeypatch, SETUP_COMPLETE, answer(b"\x01\x02" * 6), answer(b"\x03\x04" * 3), TURN_COMPLETE
    )

    # Act
    groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    setup, *chunks, end = live.sent
    printed = capsys.readouterr()
    assert live.url == realtime.URL
    assert live.headers == {"x-goog-api-key": KEY}
    assert setup == {
        "setup": {
            "model": "models/gemini-live-1",
            "generationConfig": {"responseModalities": ["AUDIO"]},
        }
    }
    assert [c["realtimeInput"]["audio"]["mimeType"] for c in chunks] == ["audio/pcm;rate=16000"] * 3
    assert b"".join(base64.b64decode(c["realtimeInput"]["audio"]["data"]) for c in chunks) == pcm
    assert end == {"realtimeInput": {"audioStreamEnd": True}}
    assert speakers.played == b"\x01\x02" * 6 + b"\x03\x04" * 3
    assert speakers.rates == [24_000]
    assert not speakers.aborted
    assert live.closed
    assert re.fullmatch(
        r"realtime: setup \d+ ms, first audio \d+ ms after input, 0\.0 s of audio, total \d+ ms\n",
        printed.out,
    )
    assert KEY not in printed.out + printed.err


def test_an_interruption_drops_the_answer_still_waiting_to_play(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    question(tmp_path / "q.wav")
    live = gemini(
        monkeypatch,
        SETUP_COMPLETE,
        answer(b"\x01\x01"),
        INTERRUPTED,
        answer(b"\x02\x02"),
        TURN_COMPLETE,
    )
    speakers.wait_for = live.done

    # Act
    groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    assert speakers.played == b"\x02\x02"
    assert "interrupted 1x" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--stdio", "--fill", "--control"])
def test_the_trial_refuses_the_helpers_flags(
    flag: str,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    question(tmp_path / "q.wav")
    live = gemini(monkeypatch)

    # Act
    with pytest.raises(SystemExit) as exited:
        groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"), flag)

    # Assert
    assert exited.value.code == 1
    assert "one-turn trial" in capsys.readouterr().err
    assert live.url == ""


def test_without_a_key_nothing_leaves_the_machine(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    monkeypatch.delenv(realtime.KEY_VARIABLE)
    question(tmp_path / "q.wav")
    live = gemini(monkeypatch)

    # Act
    with pytest.raises(SystemExit):
        groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    assert "set GEMINI_API_KEY" in capsys.readouterr().err
    assert live.url == ""


@pytest.mark.parametrize(
    ("wav", "problem"),
    [
        ({"rate": 44_100}, "must be 16 kHz mono 16-bit PCM"),
        ({"channels": 2}, "must be 16 kHz mono 16-bit PCM"),
        ({"frames": realtime.MAX_INPUT_SECONDS * 16_000 + 1}, "is longer than 30 s"),
        ({"frames": 0}, "holds no audio"),
    ],
)
def test_only_a_short_16k_mono_wav_is_sent(
    wav: dict[str, int],
    problem: str,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    question(tmp_path / "q.wav", **wav)
    live = gemini(monkeypatch)

    # Act
    with pytest.raises(SystemExit):
        groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    assert problem in capsys.readouterr().err
    assert live.url == ""


def test_a_silent_gemini_fails_with_the_timings_so_far(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    question(tmp_path / "q.wav")
    live = gemini(monkeypatch, SETUP_COMPLETE)

    # Act
    with pytest.raises(SystemExit) as exited:
        groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    assert exited.value.code == 1
    assert re.fullmatch(
        r"groot: realtime trial failed after \d+ ms: Gemini Live sent nothing for 15 s "
        r"\(setup \d+ ms, no audio\)\n",
        capsys.readouterr().err,
    )
    assert live.closed
    assert speakers.aborted


def test_ctrl_c_stops_playing_and_closes_the_session(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    speakers: FakeSpeakers,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    question(tmp_path / "q.wav")
    live = gemini(monkeypatch, SETUP_COMPLETE, answer(b"\x01\x01"), KeyboardInterrupt())

    # Act
    with pytest.raises(SystemExit):
        groot_voice(monkeypatch, settings, "--realtime-wav", str(tmp_path / "q.wav"))

    # Assert
    assert re.match(
        r"groot: realtime trial stopped after \d+ ms \(setup \d+ ms, first audio \d+ ms",
        capsys.readouterr().err,
    )
    assert live.closed
    assert speakers.aborted


def test_a_redirect_is_refused_so_the_key_goes_nowhere_else(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    caplog.set_level(logging.DEBUG)
    google = Google(lambda _: REDIRECT)
    monkeypatch.setattr(socket, "create_connection", google.create_connection)

    # Act
    with pytest.raises(VoiceError, match=r"^Gemini Live asked to redirect, which is never"):
        realtime.open_websocket("ws://gemini.test/live", {"x-goog-api-key": KEY})

    # Assert
    assert google.dialed == [("gemini.test", 80)]
    assert f"x-goog-api-key: {KEY}".encode() in google.request
    assert KEY not in caplog.text


def test_gemini_closing_the_session_shows_its_code_never_its_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    reason = f"API key not valid. Please pass a valid API key. {KEY}".encode()
    close = b"\x88" + bytes([2 + len(reason)]) + (1008).to_bytes(2, "big") + reason
    google = Google(lambda request: accept(request) + close)
    monkeypatch.setattr(socket, "create_connection", google.create_connection)
    session = realtime.open_websocket("ws://gemini.test/live", {"x-goog-api-key": KEY})

    # Act & Assert
    with pytest.raises(VoiceError, match=r"^Gemini Live closed the session \(code 1008\)$"):
        session.recv(5)
