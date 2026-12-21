"""Frame buffering and speech detection for local batch recognizers."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from groot.voice.audio import FRAME_SAMPLES, SAMPLE_RATE
from groot.voice.base import TranscriptStream

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

# Speech detection looks at the last half second each time a frame comes in.
VAD_WINDOW = SAMPLE_RATE // 2


def pcm_samples(pcm: bytes) -> "npt.NDArray[np.float32]":
    import numpy as np

    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) * np.float32(1 / 32768)


class BatchStream(TranscriptStream):
    """Use Silero to detect speech, then send one complete utterance to a local model."""

    def __init__(self, transcribe: Callable[[bytes], str]) -> None:
        self._transcribe = transcribe
        self._audio: list[bytes] = []

    def feed(self, frame: bytes) -> bool:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        self._audio.append(frame)
        window = pcm_samples(b"".join(self._audio[-(VAD_WINDOW // FRAME_SAMPLES) :]))
        options = VadOptions(min_speech_duration_ms=100, min_silence_duration_ms=0, speech_pad_ms=0)
        speech = get_speech_timestamps(window, options)
        return any(span["end"] > len(window) - FRAME_SAMPLES for span in speech)

    def finish(self) -> str:
        if not self._audio:
            return ""
        pcm = b"".join(self._audio)
        self._audio.clear()
        return self._transcribe(pcm)

    def cancel(self) -> None:
        self._audio.clear()
