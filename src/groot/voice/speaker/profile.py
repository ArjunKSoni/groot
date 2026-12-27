"""Local owner-only microphone averages. Never send these to the service."""

import json
import os
import stat
from dataclasses import asdict, dataclass, field
from datetime import date
from tempfile import NamedTemporaryFile

import numpy as np
import numpy.typing as npt

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.models import SPEAKER_MODEL

type Vector = npt.NDArray[np.float32]
CLEAR = 0.40
RECENT = 0.30
BROKEN = "Voiceprint missing or damaged. Forget your voice and run groot voice-id learn."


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
    if vector.shape != (192,) or not np.isfinite(norm) or norm <= 0:
        raise VoiceError(BROKEN)
    return vector / norm


@dataclass
class Profile:
    entries: list[Entry] = field(default_factory=list)

    @property
    def average(self) -> Vector:
        if not self.entries:
            raise VoiceError(BROKEN)
        return unit(np.mean([entry.vector for entry in self.entries], axis=0))

    def learn(self, mic: Mic, vector: Vector) -> None:
        vector = unit(vector)
        if self.entries and float(vector @ self.average) < CLEAR:
            raise VoiceError(
                "That voice differs from the one learned. Start over with your own voice."
            )
        self.entries = [entry for entry in self.entries if entry.mic != mic]
        self.entries.append(Entry(mic, date.today().isoformat(), vector))


def load(settings: Settings) -> Profile:
    path = settings.voice_id_path
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise VoiceError(BROKEN)
        data = json.loads(path.read_bytes())
        if data["model"] != SPEAKER_MODEL:
            raise VoiceError(BROKEN)
        entries = []
        seen = set()
        for row in data["entries"]:
            mic = Mic(**row["mic"])
            if (
                not all(isinstance(v, str) and v.strip() for v in (mic.name, mic.mode, mic.device))
                or mic in seen
            ):
                raise VoiceError(BROKEN)
            seen.add(mic)
            learned = date.fromisoformat(row["learned"]).isoformat()
            vector = np.asarray(row["vector"], dtype=np.float32)
            if not np.isclose(np.linalg.norm(vector), 1, atol=1e-4):
                raise VoiceError(BROKEN)
            entries.append(Entry(mic, learned, unit(vector)))
        profile = Profile(entries)
        _ = profile.average
        return profile
    except (KeyError, ValueError, TypeError, OverflowError, OSError, RecursionError):
        raise VoiceError(BROKEN) from None


def save(settings: Settings, profile: Profile) -> None:
    data = {
        "model": SPEAKER_MODEL,
        "entries": [
            {"mic": asdict(e.mic), "learned": e.learned, "vector": e.vector.tolist()}
            for e in profile.entries
        ],
    }
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with NamedTemporaryFile(dir=settings.data_dir, mode="w", delete_on_close=False) as out:
            json.dump(data, out, allow_nan=False)
            out.close()
            os.replace(out.name, settings.voice_id_path)
    except OSError:
        raise VoiceError("Could not save the voiceprint.") from None
