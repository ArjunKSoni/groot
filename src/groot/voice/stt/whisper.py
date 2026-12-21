"""Whisper (faster-whisper): the most accurate on-device option, in many languages.

It transcribes once you stop speaking; while you speak, Silero voice activity
detection (bundled with faster-whisper) tells the runtime words are coming.
"""

from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.errors import VoiceError
from groot.voice.audio import FRAME_SAMPLES, SAMPLE_RATE
from groot.voice.base import Transcriber, TranscriptStream, language
from groot.voice.models import whisper_dir, whisper_model_path

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt
    from faster_whisper import WhisperModel

# Speech detection looks at the last half second each time a frame comes in.
VAD_WINDOW = SAMPLE_RATE // 2


@cache
def _load(name: str, root: str, folder: str) -> "WhisperModel":
    """From the model's own folder, or the Hugging Face cache older setups used."""
    from faster_whisper import WhisperModel

    found = (Path(folder) / "model.bin").is_file()
    try:
        return WhisperModel(
            folder if found else name,
            device="cpu",
            compute_type="int8",
            download_root=root,
            local_files_only=True,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise VoiceError(
            f"the Whisper model {name} is not downloaded: restart voice to download it"
        ) from exc


class WhisperTranscriber(Transcriber):
    name = "whisper"

    def _model(self) -> "WhisperModel":
        if find_spec("faster_whisper") is None:
            raise VoiceError("whisper needs `uv sync --extra voice --extra whisper`")
        return _load(
            self.settings.voice_whisper_model,
            str(whisper_dir(self.settings)),
            str(whisper_model_path(self.settings)),
        )

    def prepare(self) -> None:
        self._model()

    def open(self) -> TranscriptStream:
        model = self.settings.voice_whisper_model
        spoken = "en" if model.endswith(".en") else language(self.settings.voice_locale)
        return _WhisperStream(self._model(), spoken)


class _WhisperStream(TranscriptStream):
    def __init__(self, model: "WhisperModel", spoken: str) -> None:
        self._model = model
        self._language = spoken
        self._audio: list[bytes] = []

    def _samples(self, pcm: bytes) -> "npt.NDArray[np.float32]":
        import numpy as np

        return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) * np.float32(1 / 32768)

    def feed(self, frame: bytes) -> bool:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        self._audio.append(frame)
        window = self._samples(b"".join(self._audio[-(VAD_WINDOW // FRAME_SAMPLES) :]))
        options = VadOptions(min_speech_duration_ms=100, min_silence_duration_ms=0, speech_pad_ms=0)
        speech = get_speech_timestamps(window, options)
        return any(span["end"] > len(window) - FRAME_SAMPLES for span in speech)

    def finish(self) -> str:
        if not self._audio:
            return ""
        segments, _ = self._model.transcribe(
            self._samples(b"".join(self._audio)),
            language=self._language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    def cancel(self) -> None:
        self._audio.clear()
