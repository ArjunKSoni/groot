"""Gemini Live, speech in and speech out: a one-turn trial (docs/realtime-voice.md).

`groot voice --realtime-wav PATH` streams a short recorded question to Gemini
Live, plays the spoken answer as it arrives and prints how long each step
took. It only measures: no tools, no actions, no Groot service, and nothing
but the file's audio and the key leaves the machine, both to Google.
"""

import base64
import contextlib
import json
import logging
import os
import queue
import socket
import threading
import time
import wave
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlsplit

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import FRAME_BYTES, SAMPLE_RATE, Speakers

if TYPE_CHECKING:
    from websockets.sync.client import ClientConnection

URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)
MODEL = "models/gemini-live-1"
KEY_VARIABLE = "GEMINI_API_KEY"
INPUT_MIME = f"audio/pcm;rate={SAMPLE_RATE}"
OUTPUT_RATE = 24_000
MAX_INPUT_SECONDS = 30
MAX_ANSWER_SECONDS = 60
CONNECT_SECONDS = 10.0
# The longest Gemini may stay quiet (for setup, the first audio and between
# messages), and the longest the whole answer may take to arrive.
REPLY_SECONDS = 15.0
TURN_SECONDS = 90.0
# websockets logs every handshake header, the key among them, at DEBUG.
WIRE_LOG = logging.getLogger("groot.voice.realtime.wire")
WIRE_LOG.setLevel(logging.WARNING)


class Transport(Protocol):
    """One Live session: JSON text out, JSON messages in."""

    def send(self, message: str) -> None: ...

    def recv(self, timeout: float) -> str | bytes:
        """The next message; TimeoutError if none came within `timeout` seconds."""

    def close(self) -> None: ...


@dataclass
class Timing:
    """When each step ended, on the monotonic clock."""

    started: float
    setup: float | None = None
    input_sent: float | None = None
    first_audio: float | None = None
    audio_bytes: int = 0
    interruptions: int = 0

    @property
    def audio_seconds(self) -> float:
        return self.audio_bytes / (OUTPUT_RATE * 2)

    def steps(self) -> str:
        done = [] if self.setup is None else [f"setup {_ms(self.started, self.setup)} ms"]
        if self.input_sent is None or self.first_audio is None:
            done.append("no audio")
        else:
            done.append(f"first audio {_ms(self.input_sent, self.first_audio)} ms after input")
            done.append(f"{self.audio_seconds:.1f} s of audio")
        if self.interruptions:
            done.append(f"interrupted {self.interruptions}x")
        return ", ".join(done)

    def total(self) -> str:
        return f"{_ms(self.started, time.monotonic())} ms"


def trial(settings: Settings, wav: Path) -> str:
    """Asks Gemini Live the question in `wav`, plays its answer and returns the
    timings. Failing or stopped (Ctrl-C), it raises VoiceError with the timings
    so far and a reason in Groot's words, never the server's."""
    timing = Timing(time.monotonic())
    pcm = _read_wav(wav)
    headers = {"x-goog-api-key": _api_key()}
    player = _Player(Speakers(settings.voice_output_device))
    transport: Transport | None = None
    try:
        transport = open_websocket(URL, headers)
        _set_up(transport, timing)
        _ask(transport, pcm, timing)
        _hear(transport, player, timing)
        transport.close()
        player.finish(timing.audio_seconds + REPLY_SECONDS)
    except KeyboardInterrupt:
        raise VoiceError(
            f"realtime trial stopped after {timing.total()} ({timing.steps()})"
        ) from None
    except VoiceError as exc:
        raise VoiceError(
            f"realtime trial failed after {timing.total()}: {exc} ({timing.steps()})"
        ) from None
    finally:
        player.stop()
        if transport is not None:
            transport.close()
    return f"realtime: {timing.steps()}, total {timing.total()}"


def open_websocket(url: str, headers: Mapping[str, str]) -> Transport:
    """A session that never follows a redirect: websockets would follow one with
    the key header still on it (it strips only Authorization and Cookie). Given
    a socket already connected to the host, it refuses every redirect."""
    try:
        from websockets.exceptions import InvalidStatus, WebSocketException
        from websockets.sync.client import connect
    except ImportError:
        raise VoiceError("the realtime trial needs websockets: uv pip install websockets") from None
    parts = urlsplit(url)
    address = (parts.hostname or "", parts.port or (443 if parts.scheme == "wss" else 80))
    try:
        sock = socket.create_connection(address, timeout=CONNECT_SECONDS)
    except OSError:
        raise VoiceError("cannot reach Gemini Live") from None
    sock.settimeout(None)  # as websockets leaves its own sockets: its deadlines apply
    try:
        connection = connect(
            url,
            sock=sock,
            additional_headers=headers,
            open_timeout=CONNECT_SECONDS,
            close_timeout=2,
            logger=WIRE_LOG,
            legacy=True,
        )
    except InvalidStatus as exc:
        reason = f"refused the connection (HTTP {exc.response.status_code})"
    except ValueError:
        reason = "asked to redirect, which is never followed"
    except (OSError, WebSocketException):
        reason = "did not open a session"
    else:
        return _WebSocket(connection)
    sock.close()
    raise VoiceError(f"Gemini Live {reason}")


class _WebSocket:
    """websockets' connection, failing in Groot's words: a close code, never
    what the server said."""

    def __init__(self, connection: "ClientConnection") -> None:
        self._connection = connection

    def send(self, message: str) -> None:
        with _lost_connection():
            self._connection.send(message)

    def recv(self, timeout: float) -> str | bytes:
        with _lost_connection():
            message = self._connection.recv(timeout)
        return message

    def close(self) -> None:
        self._connection.close()


@contextlib.contextmanager
def _lost_connection() -> Iterator[None]:
    from websockets.exceptions import ConnectionClosed, WebSocketException

    try:
        yield
    except TimeoutError:
        raise
    except ConnectionClosed as exc:
        if exc.rcvd is None:
            raise VoiceError("the connection to Gemini Live was lost") from None
        raise VoiceError(f"Gemini Live closed the session (code {exc.rcvd.code})") from None
    except (OSError, WebSocketException):
        raise VoiceError("the connection to Gemini Live was lost") from None


class _Player:
    """Plays the answer as it arrives, on its own thread, from a queue that an
    interruption empties."""

    def __init__(self, speakers: Speakers) -> None:
        self._speakers = speakers
        self._pieces: queue.Queue[bytes | None] = queue.Queue()
        self._stopped = threading.Event()
        self._failure: VoiceError | None = None
        self._thread = threading.Thread(target=self._play, daemon=True)
        self._thread.start()

    def add(self, pcm: bytes) -> None:
        self._check()
        self._pieces.put(pcm)

    def drop_queued(self) -> None:
        with contextlib.suppress(queue.Empty):
            while True:
                self._pieces.get_nowait()

    def finish(self, seconds: float) -> None:
        """Returns once everything queued has played."""
        self._pieces.put(None)
        self._thread.join(seconds)
        if self._thread.is_alive():
            raise VoiceError("the speakers did not finish playing")
        self._check()

    def stop(self) -> None:
        self._stopped.set()
        self._pieces.put(None)
        self._thread.join(1)

    def _check(self) -> None:
        if self._failure is not None:
            raise self._failure

    def _play(self) -> None:
        try:
            self._speakers.play_chunks(self._chunks(), OUTPUT_RATE, self._stopped)
        except VoiceError as exc:
            self._failure = exc

    def _chunks(self) -> Iterator[bytes]:
        while (pcm := self._pieces.get()) is not None:
            yield pcm


def _set_up(transport: Transport, timing: Timing) -> None:
    """No tools and no instructions: the model can only talk."""
    config = {"model": MODEL, "generationConfig": {"responseModalities": ["AUDIO"]}}
    transport.send(json.dumps({"setup": config}))
    deadline = time.monotonic() + REPLY_SECONDS
    while "setupComplete" not in _receive(transport, deadline):
        continue
    timing.setup = time.monotonic()


def _ask(transport: Transport, pcm: bytes, timing: Timing) -> None:
    for start in range(0, len(pcm), FRAME_BYTES):
        data = base64.b64encode(pcm[start : start + FRAME_BYTES]).decode("ascii")
        audio = {"audio": {"mimeType": INPUT_MIME, "data": data}}
        transport.send(json.dumps({"realtimeInput": audio}))
    transport.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
    timing.input_sent = time.monotonic()


def _hear(transport: Transport, player: _Player, timing: Timing) -> None:
    """Plays the answer until the turn completes. Anything else Gemini sends
    (a tool call among them) is ignored."""
    deadline = time.monotonic() + TURN_SECONDS
    while True:
        content = _object(_receive(transport, deadline).get("serverContent"))
        if content.get("interrupted"):
            timing.interruptions += 1
            player.drop_queued()
        for pcm in _audio(content):
            if timing.first_audio is None:
                timing.first_audio = time.monotonic()
            timing.audio_bytes += len(pcm)
            if timing.audio_seconds > MAX_ANSWER_SECONDS:
                raise VoiceError(f"the answer ran past {MAX_ANSWER_SECONDS} s")
            player.add(pcm)
        if content.get("turnComplete"):
            break
    if not timing.audio_bytes:
        raise VoiceError("Gemini Live finished its turn without speaking")


def _receive(transport: Transport, deadline: float) -> dict[str, Any]:
    wait = min(REPLY_SECONDS, deadline - time.monotonic())
    if wait <= 0:
        raise VoiceError("Gemini Live ran out of time")
    try:
        raw = transport.recv(wait)
    except TimeoutError:
        raise VoiceError(f"Gemini Live sent nothing for {wait:.0f} s") from None
    try:
        message = json.loads(raw)
    except ValueError:
        raise VoiceError("Gemini Live sent a message that is not JSON") from None
    return _object(message)


def _audio(content: dict[str, Any]) -> Iterator[bytes]:
    """The answer's audio in a serverContent: 16-bit mono PCM at 24 kHz."""
    parts = _object(content.get("modelTurn")).get("parts")
    for part in parts if isinstance(parts, list) else []:
        inline = _object(_object(part).get("inlineData"))
        mime = str(inline.get("mimeType", "audio/pcm"))
        if "data" not in inline or not mime.startswith("audio/pcm"):
            continue
        if "rate=" in mime and f"rate={OUTPUT_RATE}" not in mime:
            raise VoiceError("Gemini Live answered at a sample rate other than 24 kHz")
        try:
            pcm = base64.b64decode(inline["data"], validate=True)
        except (TypeError, ValueError):
            raise VoiceError("Gemini Live sent audio that is not base64") from None
        if len(pcm) % 2:
            raise VoiceError("Gemini Live sent audio that is not 16-bit PCM")
        if pcm:
            yield pcm


def _read_wav(path: Path) -> bytes:
    """The question: 16 kHz mono 16-bit PCM, at most MAX_INPUT_SECONDS long."""
    try:
        with wave.open(str(path), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE):
                raise VoiceError(f"{path} must be 16 kHz mono 16-bit PCM")
            if wav.getnframes() > MAX_INPUT_SECONDS * SAMPLE_RATE:
                raise VoiceError(f"{path} is longer than {MAX_INPUT_SECONDS} s")
            pcm = wav.readframes(wav.getnframes())
    except (OSError, EOFError, wave.Error):
        raise VoiceError(f"cannot read {path} as a 16-bit PCM WAV file") from None
    if not pcm:
        raise VoiceError(f"{path} holds no audio")
    return pcm


def _api_key() -> str:
    """From the environment only: never a URL, an argument or a log line."""
    key = os.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        raise VoiceError(f"set {KEY_VARIABLE} for the realtime trial")
    if not (key.isascii() and key.isprintable()):
        raise VoiceError(f"{KEY_VARIABLE} is not a valid key")
    return key


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _ms(start: float, end: float) -> int:
    return round((end - start) * 1000)
