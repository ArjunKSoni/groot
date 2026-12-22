"""Whisper (faster-whisper): multilingual recognition on the CPU.

It transcribes once you stop speaking; while you speak, Silero voice activity
detection (bundled with faster-whisper) tells the runtime words are coming.
"""

from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.errors import VoiceError
from groot.voice.base import Transcriber, TranscriptStream, language
from groot.voice.models import whisper_dir, whisper_model_path
from groot.voice.stt.batch import BatchStream, pcm_samples

if TYPE_CHECKING:
    from faster_whisper import WhisperModel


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
        engine = self._model()

        def transcribe(pcm: bytes) -> str:
            segments, _ = engine.transcribe(
                pcm_samples(pcm),
                language=spoken,
                beam_size=1,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()

        return BatchStream(transcribe, early=self.settings.voice_early_transcription)
