"""Apple Silicon recognizers using Groot's isolated MLX Audio environment."""

import base64
import queue
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from groot.errors import VoiceError
from groot.voice.base import Transcriber, TranscriptStream, language
from groot.voice.models import MLX_RECOGNIZERS, hf_snapshot_dir, mlx_python
from groot.voice.stt.batch import BatchStream, pcm_samples
from groot.voice.worker import SpeechWorker

TRANSCRIBE_SECONDS = 45


class MLXTranscriber(SpeechWorker, Transcriber):
    def _python(self) -> Path:
        return mlx_python(self.settings)

    def _worker_script(self) -> Path:
        return Path(__file__).parent / "workers" / "mlx_worker.py"

    def _load_payload(self) -> dict[str, Any]:
        model = hf_snapshot_dir(self.settings, MLX_RECOGNIZERS[self.name])
        wake = [
            part.strip() for part in self.settings.voice_wake_phrases.split(",") if part.strip()
        ]
        return {
            "model_path": str(model),
            "language": language(self.settings.voice_locale),
            "hotwords": [phrase.title() for phrase in wake],
        }

    def prepare(self) -> None:
        if find_spec("faster_whisper") is None:
            raise VoiceError("MLX speech detection needs uv sync --extra voice --extra whisper")
        super().prepare()

    def open(self) -> TranscriptStream:
        return BatchStream(self._transcribe, early=self.settings.voice_early_transcription)

    def _transcribe(self, pcm: bytes) -> str:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        # Held questions can contain silence only. Keep it out of generative recognizers.
        spans = get_speech_timestamps(pcm_samples(pcm), VadOptions(min_speech_duration_ms=100))
        if not spans:
            return ""
        speech = pcm[2 * spans[0]["start"] : 2 * spans[-1]["end"]]
        with self._request_lock:
            self._ensure_loaded()
            with self._lock:
                events = self._events
                self._send_locked(
                    {"op": "transcribe", "pcm_b64": base64.b64encode(speech).decode("ascii")}
                )
            try:
                reply = events.get(timeout=TRANSCRIBE_SECONDS)
            except queue.Empty:
                self._discard_worker()
                raise VoiceError(f"{self.name} timed out transcribing speech") from None
            if reply is None:
                raise VoiceError(f"{self.name} exited while transcribing speech")
            text = reply.get("text")
            if reply.get("event") != "transcript" or not isinstance(text, str):
                raise VoiceError(f"{self.name} could not transcribe speech")
            return text.strip()


class MLXWhisperTranscriber(MLXTranscriber):
    name = "mlx_whisper"


class VaaniTranscriber(MLXTranscriber):
    name = "vaani"


class QwenTranscriber(MLXTranscriber):
    name = "qwen3_asr"
