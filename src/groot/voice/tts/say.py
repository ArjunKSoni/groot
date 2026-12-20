"""macOS's built-in `say`."""

import re
import shutil
import subprocess

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import Synthesizer
from groot.voice.text import speakable
from groot.voice.tts.process import SpeakingProcess

# `say -v ?` lists one voice a line: "Bad News   en_US    # Hello! ...".
_VOICE_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<locale>[a-z]{2,3}_[A-Za-z0-9]+)\s+#")


def parse_voices(listing: str) -> list[str]:
    """The voice names in `say -v ?` output."""
    return [match["name"] for line in listing.splitlines() if (match := _VOICE_LINE.match(line))]


def voices() -> list[str]:
    """The voices `say` can speak in on this Mac; empty off a Mac."""
    if shutil.which("say") is None:
        return []
    listing = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10)
    return parse_voices(listing.stdout)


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
