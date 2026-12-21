"""Veena (3B): Hindi, English, and code-mixed speech from Maya Research.

Runs on Apple Silicon via mlx-audio (quantized to 8-bit on load) inside
`<models_dir>/envs/mlx`. Weights are downloaded only when selected.
"""

from typing import Any

from groot.voice.models import VEENA_REPO, hf_snapshot_dir, mlx_python, veena_voice
from groot.voice.text import speakable
from groot.voice.tts.worker import WORKERS_DIR, WorkerSynthesizer


class VeenaSynthesizer(WorkerSynthesizer):
    name = "veena"
    backend = "veena"

    def _python(self) -> Any:
        return mlx_python(self.settings)

    def _worker_script(self) -> Any:
        return WORKERS_DIR / "mlx_worker.py"

    def _load_payload(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model_path": str(hf_snapshot_dir(self.settings, VEENA_REPO)),
        }

    def _speak_payload(self, text: str) -> dict[str, Any]:
        return {
            "text": speakable(text),
            "voice": veena_voice(self.settings),
            "lang": "en",
        }
