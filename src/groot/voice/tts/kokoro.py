"""Kokoro-82M: the most natural of the on-device voices, on a Mac or a Pi.

The model is downloaded into the models directory when voice starts
(voice/models.py). An answer is spoken a sentence at a time: the next sentence
is synthesized while the one before it plays, so speech starts after the first
sentence rather than after the whole answer.
"""

import queue
import re
import threading
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer, language
from groot.voice.models import kokoro_model_path, kokoro_voice, kokoro_voices_path
from groot.voice.text import speakable

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt
    from kokoro_onnx import Kokoro

# Kokoro names its voices by accent: a… American, b… British, h… Indian. How a
# word is pronounced follows the language spoken, not the voice: an Indian voice
# reads an English answer with English pronunciation, in its own accent.
ENGLISH = {"a": "en-us", "b": "en-gb"}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_DONE = None


@cache
def _load(model: Path, voices: Path) -> "Kokoro":
    from kokoro_onnx import Kokoro

    engine = Kokoro(str(model), str(voices))
    # The first synthesis builds the inference session's state: done once here,
    # not on the first answer.
    engine.create("Ready.", voice=next(iter(engine.get_voices())))
    return engine


def sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(speakable(text)) if part.strip()]


def pronunciation(voice: str, locale: str) -> str:
    """The phoneme language for answers in `locale` read by `voice`."""
    if language(locale) == "hi":
        return "hi"
    return ENGLISH.get(voice[:1], "en-us")


def pcm16(samples: "npt.NDArray[np.float32]") -> bytes:
    """Kokoro's float samples as the 16-bit audio the speakers play."""
    import numpy as np

    return (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class KokoroSynthesizer(Synthesizer):
    name = "kokoro"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._stopped = threading.Event()

    def _engine(self) -> "Kokoro":
        if find_spec("kokoro_onnx") is None:
            raise VoiceError("the kokoro voice needs `uv sync --extra voice --extra kokoro`")
        model, voices = kokoro_model_path(self.settings), kokoro_voices_path(self.settings)
        if not model.is_file() or not voices.is_file():
            raise VoiceError("the Kokoro voice is not downloaded: restart voice to download it")
        return _load(model, voices)

    def prepare(self) -> None:
        engine = self._engine()
        voice = kokoro_voice(self.settings)
        if voice not in engine.get_voices():
            raise VoiceError(f"Kokoro has no voice {voice!r}: try af_heart, bf_emma or am_michael")

    def speak(self, text: str) -> None:
        self._stopped.clear()
        engine = self._engine()
        voice = kokoro_voice(self.settings)
        lang = pronunciation(voice, self.settings.voice_locale)
        ready: queue.Queue[tuple[bytes, int] | None] = queue.Queue(maxsize=2)
        failure: list[Exception] = []

        def synthesize() -> None:
            try:
                for sentence in sentences(text):
                    if self._stopped.is_set():
                        break
                    samples, rate = engine.create(sentence, voice=voice, lang=lang)
                    ready.put((pcm16(samples), rate))
            except (ValueError, RuntimeError) as exc:
                failure.append(exc)
            finally:
                ready.put(_DONE)

        worker = threading.Thread(target=synthesize, daemon=True)
        worker.start()
        while (piece := ready.get()) is not _DONE:
            if not self._stopped.is_set():
                self._speakers.play(*piece)
        worker.join()
        if failure:
            raise VoiceError(f"Kokoro could not speak: {failure[0]}")

    def stop(self) -> None:
        self._stopped.set()
        self._speakers.stop()
