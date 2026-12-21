"""Standalone worker running Indic Parler-TTS via PyTorch (MPS or CPU).

Executed inside <models_dir>/envs/indic_parler by WorkerSynthesizer because
parler-tts pins transformers 4.46.x, which conflicts with mlx-audio.
"""

import base64
import importlib
import json
import os
import queue
import re
import sys
import threading
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

_OUTPUT = sys.stdout
_cancelled_through = 0
_COMMANDS: queue.Queue[dict[str, Any]] = queue.Queue()
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _emit(payload: dict[str, Any]) -> None:
    _OUTPUT.write(json.dumps(payload) + "\n")
    _OUTPUT.flush()


def _reader() -> None:
    global _cancelled_through

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            command = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(command, dict):
            continue
        op = command.get("op")
        if op == "stop":
            _cancelled_through = max(_cancelled_through, int(command["id"]))
            continue
        if op == "quit":
            os._exit(0)
        _COMMANDS.put(command)
    os._exit(0)


def _pcm16_b64(samples: Any) -> str:
    np: Any = importlib.import_module("numpy")
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
    return base64.b64encode(pcm).decode("ascii")


def _load(model_path: str) -> tuple[Any, Any, Any, str, int]:
    torch: Any = importlib.import_module("torch")
    parler: Any = importlib.import_module("parler_tts")
    transformers: Any = importlib.import_module("transformers")

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model: Any = parler.ParlerTTSForConditionalGeneration.from_pretrained(model_path).to(device)
    model.eval()
    prompt_tokenizer: Any = transformers.AutoTokenizer.from_pretrained(model_path)
    desc_name = getattr(getattr(model.config, "text_encoder", None), "_name_or_path", "")
    description_tokenizer: Any = transformers.AutoTokenizer.from_pretrained(desc_name or model_path)
    rate = int(getattr(model.config, "sampling_rate", 44100))
    return model, prompt_tokenizer, description_tokenizer, device, rate


def _description_for(voice: str) -> str:
    speaker = voice.strip() or "Mary"
    return (
        f"{speaker}'s voice is clear, natural, and moderately paced with a pleasant "
        "pitch. The recording is of very high quality, with the speaker's voice sounding "
        "clear and very close up with no background noise."
    )


def _speak(
    model: Any,
    prompt_tokenizer: Any,
    description_tokenizer: Any,
    device: str,
    rate: int,
    request_id: int,
    text: str,
    voice: str,
) -> None:
    torch: Any = importlib.import_module("torch")
    transformers: Any = importlib.import_module("transformers")
    stopping_criteria_cls: Any = transformers.StoppingCriteria
    stopping_criteria_list: Any = transformers.StoppingCriteriaList

    def should_stop(self: Any, input_ids: Any, scores: Any, **kwargs: Any) -> bool:
        return request_id <= _cancelled_through

    stop_signal = type("StopSignal", (stopping_criteria_cls,), {"__call__": should_stop})()

    description = _description_for(voice)
    desc_inputs = description_tokenizer(description, return_tensors="pt").to(device)
    parts = [part.strip() for part in _SENTENCE_END.split(text) if part.strip()] or [text]
    criteria = stopping_criteria_list([stop_signal])

    for part in parts:
        if request_id <= _cancelled_through:
            break
        prompt_inputs = prompt_tokenizer(part, return_tensors="pt").to(device)
        with torch.no_grad():
            generation = model.generate(
                input_ids=desc_inputs.input_ids,
                attention_mask=desc_inputs.attention_mask,
                prompt_input_ids=prompt_inputs.input_ids,
                prompt_attention_mask=prompt_inputs.attention_mask,
                stopping_criteria=criteria,
            )
        if request_id <= _cancelled_through:
            break
        audio = generation.cpu().float().numpy().squeeze()
        if audio.size > 0:
            _emit(
                {
                    "event": "audio",
                    "id": request_id,
                    "rate": rate,
                    "pcm_b64": _pcm16_b64(audio),
                }
            )
    if device == "mps":
        torch.mps.empty_cache()
    _emit({"event": "done", "id": request_id})


def main() -> None:
    sys.stdout = sys.stderr
    threading.Thread(target=_reader, daemon=True).start()
    loaded: tuple[Any, Any, Any, str, int] | None = None

    while True:
        cmd = _COMMANDS.get()
        op = cmd.get("op")
        if op == "load":
            try:
                loaded = _load(str(cmd["model_path"]))
                _emit({"event": "ready"})
            except Exception as exc:
                _emit({"event": "error", "message": str(exc)})
        elif op == "speak":
            req_id = int(cmd["id"])
            if req_id <= _cancelled_through:
                continue
            if loaded is None:
                _emit({"event": "error", "id": req_id, "message": "model not loaded"})
                continue
            try:
                _speak(*loaded, req_id, str(cmd.get("text", "")), str(cmd.get("voice", "")))
            except Exception as exc:
                _emit({"event": "error", "id": req_id, "message": str(exc)})


if __name__ == "__main__":
    main()
