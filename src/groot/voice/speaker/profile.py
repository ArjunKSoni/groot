"""Local owner-only microphone averages, of all of the user's devices. No model, tool or log
ever sees them: the service only passes the file on to the other devices (`file.py`)."""

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import TypeAlias

import numpy as np
import numpy.typing as npt

from groot import client
from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.speaker.file import BROKEN, SIZE, read_rows, write_rows

Vector: TypeAlias = npt.NDArray[np.float32]
CLEAR = 0.40
RECENT = 0.30
MISSING = "No voice is learned. Run groot voice-id learn, or turn Voice ID off."


@dataclass(frozen=True)
class Mic:
    device: str
    name: str
    mode: str


@dataclass
class Entry:
    mic: Mic
    learned: str
    vector: Vector


def unit(vector: Vector) -> Vector:
    norm = np.linalg.norm(vector)
    if vector.shape != (SIZE,) or not np.isfinite(norm) or norm <= 0:
        raise VoiceError(BROKEN)
    return vector / norm


@dataclass
class Profile:
    entries: list[Entry] = field(default_factory=list)
    # The device this is, by the name its data goes by.
    here: str = ""

    @property
    def average(self) -> Vector:
        if not self.entries:
            raise VoiceError(BROKEN)
        return _average(self._alike())

    @property
    def apart(self) -> list[Entry]:
        """Those that sound like somebody else, and count for nothing here."""
        alike = {entry.mic for entry in self._alike()}
        return [entry for entry in self.entries if entry.mic not in alike]

    def _alike(self) -> list[Entry]:
        """A device never learns a second voice (`learn`), but two that learned before they
        knew each other may each know another person. What was learned here counts, else what
        has been known longest, and of the other devices those that sound like it."""
        by_device: dict[str, list[Entry]] = {}
        for entry in self.entries:
            by_device.setdefault(entry.mic.device, []).append(entry)

        def place(device: str) -> tuple[bool, str, str]:
            return device != self.here, min(e.learned for e in by_device[device]), device

        alike: list[Entry] = []
        for device in sorted(by_device, key=place):
            theirs = by_device[device]
            if not alike or float(_average(theirs) @ _average(alike)) >= CLEAR:
                alike += theirs
        return alike

    def learn(self, mic: Mic, vector: Vector) -> None:
        vector = unit(vector)
        if self.entries and float(vector @ self.average) < CLEAR:
            raise VoiceError(
                "That voice differs from the one learned. Start over with your own voice."
            )
        self.entries = [entry for entry in self.entries if entry.mic != mic]
        self.entries.append(Entry(mic, date.today().isoformat(), vector))


def _average(entries: list[Entry]) -> Vector:
    return unit(np.mean([entry.vector for entry in entries], axis=0))


def load(settings: Settings) -> Profile:
    try:
        rows = read_rows(settings.voice_id_path)
    except FileNotFoundError:
        raise VoiceError(MISSING) from None
    if not rows:
        raise VoiceError(BROKEN)
    entries = [
        Entry(Mic(**row["mic"]), row["learned"], unit(np.asarray(row["vector"], np.float32)))
        for row in rows
    ]
    profile = Profile(entries, client.device_id(settings))
    _ = profile.average
    return profile


def save(settings: Settings, profile: Profile) -> None:
    rows = [
        {"mic": asdict(e.mic), "learned": e.learned, "vector": e.vector.tolist()}
        for e in profile.entries
    ]
    try:
        write_rows(settings.voice_id_path, rows)
    except OSError:
        raise VoiceError("Could not save the voiceprint.") from None
