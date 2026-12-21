"""Standalone worker running Maya 2 Native, Svara, or Veena via mlx-audio.

Executed inside <models_dir>/envs/mlx by WorkerSynthesizer. Communicates only
over stdin/stdout JSON lines with offline Hugging Face caches.
"""

import base64
import importlib
import json
import os
import queue
import sys
import threading
import types
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

_OUTPUT = sys.stdout
_cancelled_through = 0
_COMMANDS: queue.Queue[dict[str, Any]] = queue.Queue()

_VEENA_SOH = 128259
_VEENA_EOH = 128260
_VEENA_SOA = 128261
_VEENA_SOS = 128257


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


def _patch_veena_prompt(model: Any) -> None:
    """Veena uses `<spk_{voice}> {text}` without Orpheus's EOT token."""
    mx: Any = importlib.import_module("mlx.core")

    def prepare_input_ids(
        self: Any,
        prompt: str | list[str],
        voice: str | None = None,
        zeroprompt: Any = None,
        ref_audio: Any = None,
        ref_text: Any = None,
    ) -> Any:
        prompts = [prompt] if isinstance(prompt, str) else list(prompt)
        speaker = (voice or "kavya").strip().lower()
        chunks = []
        for text in prompts:
            formatted = f"<spk_{speaker}> {text}"
            encoded = self.tokenizer.encode(formatted, add_special_tokens=False)
            ids = [_VEENA_SOH, *encoded, _VEENA_EOH, _VEENA_SOA, _VEENA_SOS]
            chunks.append(mx.array([ids], dtype=mx.int64))
        return chunks[0] if len(chunks) == 1 else mx.concatenate(chunks, axis=0)

    model.prepare_input_ids = types.MethodType(prepare_input_ids, model)


def _load(backend: str, model_path: str) -> tuple[Any, int]:
    tts_utils: Any = importlib.import_module("mlx_audio.tts.utils")
    load_model = tts_utils.load_model

    path = Path(model_path)
    if backend == "maya":
        model: Any = load_model(path)
        model._load_codec()
        return model, int(getattr(model, "sample_rate", 24000))

    model = load_model(path, tokenizer_name=str(path))
    if backend == "veena":
        mx: Any = importlib.import_module("mlx.core")
        nn: Any = importlib.import_module("mlx.nn")

        if hasattr(nn, "quantize"):
            nn.quantize(model, group_size=64, bits=8)
            mx.eval(model.parameters())
            mx.clear_cache()
        _patch_veena_prompt(model)
    return model, int(getattr(model, "sample_rate", 24000))


def _speak(
    backend: str,
    model: Any,
    default_rate: int,
    request_id: int,
    text: str,
    voice: str,
    lang: str,
) -> None:
    mx: Any = importlib.import_module("mlx.core")

    if backend == "maya":
        results = model.generate(
            text=text,
            voice=voice,
            lang_code=lang,
            stream=True,
            streaming_interval=0.32,
            normalize=True,
        )
    elif backend == "svara":
        results = model.generate(
            text=text,
            voice=voice,
            temperature=0.75,
            top_p=0.9,
            top_k=40,
            repetition_penalty=1.1,
            stream=True,
            streaming_interval=0.6,
        )
    else:
        results = model.generate(
            text=text,
            voice=voice,
            temperature=0.4,
            top_p=0.9,
            repetition_penalty=1.05,
            stream=True,
            streaming_interval=0.6,
        )

    for result in results:
        if request_id <= _cancelled_through:
            break
        audio = getattr(result, "audio", None)
        if audio is None or getattr(audio, "size", 0) == 0:
            continue
        rate = int(getattr(result, "sample_rate", default_rate) or default_rate)
        _emit(
            {
                "event": "audio",
                "id": request_id,
                "rate": rate,
                "pcm_b64": _pcm16_b64(audio),
            }
        )
    mx.clear_cache()
    _emit({"event": "done", "id": request_id})


def main() -> None:
    sys.stdout = sys.stderr
    threading.Thread(target=_reader, daemon=True).start()
    model: Any = None
    backend = ""
    sample_rate = 24000

    while True:
        cmd = _COMMANDS.get()
        op = cmd.get("op")
        if op == "load":
            try:
                backend = str(cmd["backend"])
                model, sample_rate = _load(backend, str(cmd["model_path"]))
                _emit({"event": "ready"})
            except Exception as exc:
                _emit({"event": "error", "message": str(exc)})
        elif op == "speak":
            req_id = int(cmd["id"])
            if req_id <= _cancelled_through:
                continue
            if model is None:
                _emit({"event": "error", "id": req_id, "message": "model not loaded"})
                continue
            try:
                _speak(
                    backend,
                    model,
                    sample_rate,
                    req_id,
                    str(cmd.get("text", "")),
                    str(cmd.get("voice", "")),
                    str(cmd.get("lang", "en")),
                )
            except Exception as exc:
                _emit({"event": "error", "id": req_id, "message": str(exc)})


if __name__ == "__main__":
    main()
