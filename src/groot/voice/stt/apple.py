"""Apple's on-device recognizer, on a Mac, through the helper's own binary.

The runtime streams microphone audio into `Groot.app/Contents/MacOS/Groot
--listen <locale>`, which answers with JSON lines: `{"partial": ...}` as words
come and `{"text": ...}` once its input ends. The voice never leaves the Mac.
"""

import contextlib
import json
import subprocess
import sys
import threading

from groot.config import REPO_ROOT
from groot.errors import VoiceError
from groot.voice.base import Transcriber, TranscriptStream, language
from groot.voice.phrases import phrases

HELPER = REPO_ROOT / "clients" / "macos" / "build" / "Groot.app" / "Contents" / "MacOS" / "Groot"
FINISH_SECONDS = 15


class AppleTranscriber(Transcriber):
    name = "apple"
    streams_words = True

    def prepare(self) -> None:
        if sys.platform != "darwin":
            raise VoiceError("apple speech needs macOS; set GROOT_VOICE_STT to whisper or vosk")
        if not HELPER.exists():
            raise VoiceError("apple speech needs the Mac helper: run clients/macos/build.sh")

    def open(self) -> TranscriptStream:
        return _AppleStream([str(HELPER), "--listen", self.settings.voice_locale])

    def open_wake(self) -> TranscriptStream:
        # English dictation with name hints recognizes Groot earlier than
        # general transcription. Leave other locales and custom names alone.
        locale = self.settings.voice_locale
        wake = phrases(self.settings.voice_wake_phrases)
        if language(locale) == "en" and all(p in (["groot"], ["hey", "groot"]) for p in wake):
            return _AppleStream([str(HELPER), "--listen", locale, "--wake"])
        return self.open()


class _AppleStream(TranscriptStream):
    def __init__(self, args: list[str]) -> None:
        try:
            self._process = subprocess.Popen(
                args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            )
        except OSError as exc:
            raise VoiceError(f"cannot start Apple speech: {exc.strerror}") from exc
        self._heard = threading.Event()
        self._partial = ""
        self._text: str | None = None
        self._error = ""
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "partial" in message:
                self._partial = str(message["partial"])
                if self._partial.strip():
                    self._heard.set()
            elif "text" in message:
                self._text = str(message["text"])
            elif "error" in message:
                self._error = str(message["error"])

    def feed(self, frame: bytes) -> bool:
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(frame)
            self._process.stdin.flush()
        except (BrokenPipeError, ValueError):
            raise VoiceError(self._error or "Apple speech stopped") from None
        heard = self._heard.is_set()
        self._heard.clear()
        return heard

    def partial(self) -> str:
        return self._partial

    def finish(self) -> str:
        assert self._process.stdin is not None
        with contextlib.suppress(BrokenPipeError):
            self._process.stdin.close()

        try:
            self._process.wait(FINISH_SECONDS)
        except subprocess.TimeoutExpired:
            self.cancel()
            raise VoiceError("Apple speech did not finish") from None
        self._reader.join()
        if self._text is None:
            raise VoiceError(self._error or "Apple speech gave no text")
        return self._text.strip()

    def cancel(self) -> None:
        self._process.kill()
        self._process.wait()
        self._reader.join()
        if self._process.stdin is not None:
            with contextlib.suppress(BrokenPipeError):
                self._process.stdin.close()
