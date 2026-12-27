"""ReDimNet2-B3 mixed and its speech and duration policy."""

import time
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from groot.errors import VoiceError
from groot.voice.models import speaker_bytes
from groot.voice.speaker.profile import CLEAR, RECENT, Vector, unit

WINDOW = 320


def windows(pcm: bytes) -> NDArray[np.int16]:
    size = WINDOW * 2
    return np.frombuffer(pcm[: len(pcm) // size * size], dtype="<i2").reshape(-1, WINDOW)


def strong(frames: NDArray[np.int16]) -> tuple[NDArray[np.bool_], NDArray[np.float32]]:
    """Which 20 ms windows hold a voice, and how loud each is."""
    rms = np.sqrt(np.mean(frames.astype(np.float32) ** 2, axis=1))
    if not rms.size:
        return rms >= 0, rms
    quiet, peak = np.percentile(rms, [10, 95])
    return rms >= max(90, min(quiet * 2.5, peak * 0.45), peak * 0.065), rms


def speaks(pcm: bytes, start: int) -> bool:
    """Whether anybody speaks from this byte on."""
    active, _ = strong(windows(pcm))
    return bool(active[start // (WINDOW * 2) :].any())


def speech(pcm: bytes) -> bytes:
    """Include soft consonants within 100 ms of a strong frame. Drop longer pauses."""
    frames = windows(pcm)
    if not frames.size:
        return b""
    active, rms = strong(frames)
    nearby = np.convolve(active, np.ones(11), mode="full")[5:-5]
    keep = (nearby > 0) & (rms >= 90)
    return bytes(frames[keep][-200:])


def accepts(seconds: float, score: float, *, recent: bool) -> bool:
    return seconds >= 0.5 and score >= (RECENT if recent and seconds < 1.5 else CLEAR)


def foreign(seconds: float, score: float) -> bool:
    """Whether one stretch of an utterance is long enough to tell that it's
    somebody else. The model takes two people in one clip for either of them."""
    return seconds >= 1.5 and score < CLEAR


class History:
    """Only a clear, completed match starts a short follow-up window."""

    def __init__(self) -> None:
        self.last: dict[str, float] = {}

    def check(self, mic: str, seconds: float, score: float, *, at: float) -> bool:
        age = at - self.last.get(mic, float("-inf"))
        if not accepts(seconds, score, recent=0 <= age <= 30):
            return False
        if score >= CLEAR:
            self.last[mic] = at
        return True


class Model:
    def __init__(self, path: Path, *, benchmark: bool = False) -> None:
        import importlib

        data = speaker_bytes(path)
        try:
            ort = importlib.import_module("onnxruntime")
            ort.disable_telemetry_events()
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            self.session = ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])
        except Exception:
            raise VoiceError(
                "Voice ID cannot start. Install the voice-id extra and run groot voice-id learn."
            ) from None
        self.times: list[float] = []
        self.benchmark = benchmark

    def _embed(self, clip: bytes) -> Vector:
        from groot.voice.stt.batch import pcm_samples

        start = time.perf_counter()
        try:
            vector = self.session.run(["emb"], {"audio": pcm_samples(clip)[None]})[0][0]
        except Exception:
            raise VoiceError("Voice ID could not check this sample. Try again.") from None
        if self.benchmark:
            self.times.append((time.perf_counter() - start) * 1000)
        return unit(vector)

    def embed(self, pcm: bytes) -> Vector:
        clip = speech(pcm)
        if len(clip) < 48000:
            raise VoiceError("Not enough speech for enrollment")
        return self._embed(clip)

    def judge(self, pcm: bytes, profile: Vector, replay_bytes: int = 0) -> tuple[float, float]:
        clips = [speech(pcm)]
        if replay_bytes:
            clips.append(speech(pcm[replay_bytes:]))
        choices = [
            (float(self._embed(c) @ profile), len(c) / 32000) for c in clips if len(c) >= 16000
        ]
        score, length = max(choices, default=(-1.0, len(clips[0]) / 32000))
        return length, score
