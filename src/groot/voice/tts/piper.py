"""Piper: natural neural voices that run well on a Raspberry Pi, all on the device.

Voices are downloaded into the models directory when voice starts (voice/models.py).
"""

import threading
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer
from groot.voice.models import piper_voice, piper_voice_path
from groot.voice.text import speakable

if TYPE_CHECKING:
    from piper_tts import PiperVoice


@cache
def _load(path: Path) -> "PiperVoice":
    from piper_tts import PiperVoice

    return PiperVoice.load(path)


class PiperSynthesizer(Synthesizer):
    name = "piper"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._stopped = threading.Event()

    def _voice(self) -> "PiperVoice":
        if find_spec("piper_tts") is None:
            raise VoiceError("the piper voice needs `uv sync --extra voice --extra piper`")
        path = piper_voice_path(self.settings)
        if not path.is_file() or not path.with_suffix(".onnx.json").is_file():
            name = piper_voice(self.settings)
            raise VoiceError(
                f"the Piper voice {name} is not downloaded: restart voice to download it"
            )
        return _load(path)

    def prepare(self) -> None:
        self._voice()

    def speak(self, text: str) -> None:
        self._stopped.clear()
        for chunk in self._voice().synthesize(speakable(text)):
            if self._stopped.is_set():
                return
            self._speakers.play(chunk.audio_int16_bytes, chunk.sample_rate)

    def stop(self) -> None:
        self._stopped.set()
        self._speakers.stop()
