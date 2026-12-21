"""Indic Parler-TTS (0.9B): 21 Indian languages and English on PyTorch MPS/CPU.

Runs in its own `<models_dir>/envs/indic_parler` venv because parler-tts pins
transformers 4.46.x. The Hugging Face repo is gated, so accept its license and
sign in (`hf auth login` or set HF_TOKEN) before selecting it.
"""

from typing import Any

from groot.voice.models import (
    INDIC_PARLER_REPO,
    hf_snapshot_dir,
    indic_parler_python,
    indic_parler_voice,
)
from groot.voice.text import speakable
from groot.voice.tts.worker import WORKERS_DIR, WorkerSynthesizer


class IndicParlerSynthesizer(WorkerSynthesizer):
    name = "indic_parler"
    backend = "indic_parler"

    def _python(self) -> Any:
        return indic_parler_python(self.settings)

    def _worker_script(self) -> Any:
        return WORKERS_DIR / "indic_parler_worker.py"

    def _load_payload(self) -> dict[str, Any]:
        return {
            "model_path": str(hf_snapshot_dir(self.settings, INDIC_PARLER_REPO)),
        }

    def _speak_payload(self, text: str) -> dict[str, Any]:
        return {
            "text": speakable(text),
            "voice": indic_parler_voice(self.settings),
        }
