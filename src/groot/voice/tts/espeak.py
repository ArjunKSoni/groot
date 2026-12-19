"""eSpeak NG: small, robotic, in almost every language (`apt install espeak-ng`)."""

import io
import shutil
import wave

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer, language
from groot.voice.text import speakable
from groot.voice.tts.process import SpeakingProcess

COMMANDS = ("espeak-ng", "espeak")


class EspeakSynthesizer(Synthesizer):
    name = "espeak"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._process = SpeakingProcess()
        self._speakers = Speakers(settings.voice_output_device)

    def _command(self) -> str:
        for command in COMMANDS:
            if found := shutil.which(command):
                return found
        raise VoiceError("the espeak voice needs espeak-ng: `sudo apt install espeak-ng`")

    def prepare(self) -> None:
        self._command()

    def speak(self, text: str) -> None:
        voice = self.settings.voice_tts_voice or language(self.settings.voice_locale)
        # Written as a WAV to stdout and played here, so the speaker setting applies.
        out = self._process.run(
            [self._command(), "-v", voice, "--stdout", "--stdin"], speakable(text)
        )
        if not out:
            return
        with wave.open(io.BytesIO(out)) as audio:
            self._speakers.play(audio.readframes(audio.getnframes()), audio.getframerate())

    def stop(self) -> None:
        self._process.stop()
        self._speakers.stop()
