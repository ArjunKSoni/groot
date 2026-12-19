"""macOS's built-in `say`."""

import shutil

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import Synthesizer
from groot.voice.text import speakable
from groot.voice.tts.process import SpeakingProcess


class SaySynthesizer(Synthesizer):
    name = "say"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._process = SpeakingProcess()

    def prepare(self) -> None:
        if shutil.which("say") is None:
            raise VoiceError("the say voice needs macOS; set GROOT_VOICE_TTS to piper or espeak")

    def speak(self, text: str) -> None:
        args = ["say"]
        if self.settings.voice_tts_voice:
            args += ["-v", self.settings.voice_tts_voice]
        if self.settings.voice_output_device:
            args += ["-a", self.settings.voice_output_device]
        self._process.run(args, speakable(text))

    def stop(self) -> None:
        self._process.stop()
