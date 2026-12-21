"""Vosk: small offline models that recognize as you speak, light enough for a Pi."""

import json
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.errors import VoiceError
from groot.voice.audio import SAMPLE_RATE
from groot.voice.base import Transcriber, TranscriptStream
from groot.voice.models import vosk_model_path

if TYPE_CHECKING:
    import vosk


@cache
def load_model(path: Path) -> "vosk.Model":
    """One copy of a model per process, shared by the wake word and questions."""
    import vosk

    vosk.SetLogLevel(-1)
    return vosk.Model(str(path))


def model(path: Path) -> "vosk.Model":
    if find_spec("vosk") is None:
        raise VoiceError("vosk needs `uv sync --extra voice --extra vosk`")
    if not path.exists():
        raise VoiceError(
            f"the Vosk model {path.name} is not downloaded: restart voice to download it"
        )
    return load_model(path)


class VoskTranscriber(Transcriber):
    name = "vosk"
    streams_words = True

    def prepare(self) -> None:
        model(vosk_model_path(self.settings))

    def open(self) -> TranscriptStream:
        import vosk

        return _VoskStream(vosk.KaldiRecognizer(model(vosk_model_path(self.settings)), SAMPLE_RATE))


class _VoskStream(TranscriptStream):
    def __init__(self, recognizer: "vosk.KaldiRecognizer") -> None:
        self._recognizer = recognizer
        self._parts: list[str] = []
        self._partial = ""

    def feed(self, frame: bytes) -> bool:
        if self._recognizer.AcceptWaveform(frame):
            text = json.loads(self._recognizer.Result()).get("text", "")
            self._partial = ""
            if text:
                self._parts.append(text)
            return bool(text)
        partial = json.loads(self._recognizer.PartialResult()).get("partial", "")
        changed = partial != self._partial
        self._partial = partial
        return changed and bool(partial)

    def partial(self) -> str:
        return " ".join([*self._parts, self._partial]).strip()

    def finish(self) -> str:
        last = json.loads(self._recognizer.FinalResult()).get("text", "")
        return " ".join([*self._parts, last]).strip()

    def cancel(self) -> None:
        self._recognizer.Reset()
