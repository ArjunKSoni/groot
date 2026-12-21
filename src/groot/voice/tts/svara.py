"""Svara-TTS v1 (8-bit MLX): 19 Indian languages including Indian English.

Runs on Apple Silicon via mlx-audio inside `<models_dir>/envs/mlx`, sharing the
runtime with Maya and Veena while downloading weights only when selected.
"""

from typing import Any

from groot.voice.models import SVARA_REPO, hf_snapshot_dir, mlx_python, svara_voice
from groot.voice.text import speakable
from groot.voice.tts.worker import WORKERS_DIR, WorkerSynthesizer


class SvaraSynthesizer(WorkerSynthesizer):
    name = "svara"
    backend = "svara"

    def _python(self) -> Any:
        return mlx_python(self.settings)

    def _worker_script(self) -> Any:
        return WORKERS_DIR / "mlx_worker.py"

    def _load_payload(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model_path": str(hf_snapshot_dir(self.settings, SVARA_REPO)),
        }

    def _speak_payload(self, text: str) -> dict[str, Any]:
        return {
            "text": speakable(text),
            "voice": svara_voice(self.settings),
            "lang": "en",
        }
