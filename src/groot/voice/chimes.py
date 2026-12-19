"""The short sounds that say what Groot is doing, so a device with no screen
still tells you when it listens."""

import math
import subprocess
import sys
import threading
from array import array
from enum import StrEnum

from groot.config import Settings
from groot.errors import ConfigError
from groot.voice.audio import SAMPLE_RATE, AudioOutput, Speakers


class Cue(StrEnum):
    LISTEN = "listen"  # it is listening: speak now
    HEARD = "heard"  # it heard you and is working on it
    ARMED = "armed"  # waiting for the wake phrase
    DISARMED = "disarmed"  # no longer listening for it
    ASLEEP = "asleep"  # back to waiting for the wake phrase
    ERROR = "error"


SYSTEM_SOUNDS = {
    Cue.LISTEN: "Tink",
    Cue.HEARD: "Pop",
    Cue.ARMED: "Glass",
    Cue.DISARMED: "Bottle",
    Cue.ASLEEP: "Purr",
    Cue.ERROR: "Basso",
}

# Each cue as notes: (frequency in Hz, milliseconds).
TONES: dict[Cue, list[tuple[float, int]]] = {
    Cue.LISTEN: [(1320, 70)],
    Cue.HEARD: [(880, 60)],
    Cue.ARMED: [(660, 90), (990, 120)],
    Cue.DISARMED: [(990, 90), (660, 120)],
    Cue.ASLEEP: [(520, 140)],
    Cue.ERROR: [(220, 260)],
}


class Chimes:
    def play(self, cue: Cue) -> None:
        """Starts the sound and returns at once."""


class SystemChimes(Chimes):
    """macOS's own sounds, as the helper always used."""

    def play(self, cue: Cue) -> None:
        sound = f"/System/Library/Sounds/{SYSTEM_SOUNDS[cue]}.aiff"
        subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class ToneChimes(Chimes):
    """Short synthesised tones, for any machine with a speaker."""

    def __init__(self, output: AudioOutput) -> None:
        self._output = output

    def play(self, cue: Cue) -> None:
        threading.Thread(
            target=self._output.play, args=(tone(cue), SAMPLE_RATE), daemon=True
        ).start()


def tone(cue: Cue) -> bytes:
    samples = array("h")
    for frequency, millis in TONES[cue]:
        count = SAMPLE_RATE * millis // 1000
        for index in range(count):
            fade = min(1.0, index / 80, (count - index) / 80)
            value = 0.25 * fade * math.sin(2 * math.pi * frequency * index / SAMPLE_RATE)
            samples.append(int(value * 32767))
    return samples.tobytes()


def build_chimes(settings: Settings) -> Chimes:
    match settings.voice_chimes:
        case "system":
            if sys.platform != "darwin":
                raise ConfigError("system chimes are macOS sounds; set GROOT_VOICE_CHIMES to tones")
            return SystemChimes()
        case "tones":
            return ToneChimes(Speakers(settings.voice_output_device))
        case "off":
            return Chimes()
