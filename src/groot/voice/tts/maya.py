"""Maya 2 Native (2.5B): Hindi-English code-mixed speech with 20 Indian voices.

Runs on Apple Silicon via mlx-audio inside `<models_dir>/envs/mlx`, installed
and downloaded only when selected. Switching to another engine terminates the
worker so its unified memory is released immediately.
"""

from pathlib import Path
from typing import Any

from groot.voice.base import language
from groot.voice.models import MAYA_REPO, hf_snapshot_dir, maya_voice, mlx_python
from groot.voice.tts.worker import WORKERS_DIR, WorkerSynthesizer

MAYA_LANGUAGES = frozenset({"as", "bn", "en", "gu", "hi", "kn", "ml", "mr", "or", "pa", "ta", "te"})


class MayaSynthesizer(WorkerSynthesizer):
    name = "maya"
    backend = "maya"

    def _python(self) -> Path:
        return mlx_python(self.settings)

    def _worker_script(self) -> Path:
        return WORKERS_DIR / "mlx_worker.py"

    def _load_payload(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model_path": str(hf_snapshot_dir(self.settings, MAYA_REPO)),
        }

    def _speak_payload(self, text: str) -> dict[str, Any]:
        lang = language(self.settings.voice_locale)
        return {
            "text": text,
            "voice": maya_voice(self.settings),
            "lang": lang if lang in MAYA_LANGUAGES else "en",
        }
