"""Standalone MLX recognizer. Audio and transcripts travel only over private pipes."""

import base64
import importlib
import json
import sys
from typing import Any


def main() -> None:
    output = sys.stdout
    sys.stdout = sys.stderr

    def emit(**fields: Any) -> None:
        print(json.dumps(fields), file=output, flush=True)

    try:
        request = json.loads(sys.stdin.readline())
        stt = importlib.import_module("mlx_audio.stt")
        np = importlib.import_module("numpy")
        mx = importlib.import_module("mlx.core")
        model = stt.load(request["model_path"])
        options = {
            "language": request["language"],
            "verbose": None,
            "temperature": 0.0,
            "hotwords": request["hotwords"],
        }
        if hasattr(model, "get_tokenizer"):
            model.get_tokenizer(language=request["language"])
            options.update(condition_on_previous_text=False, return_timestamps=False)
    except Exception as exc:
        emit(event="error", message=str(exc))
        return

    def transcribe(encoded: str) -> str:
        pcm = base64.b64decode(encoded, validate=True)
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        text: str = model.generate(samples, **options).text
        return text

    emit(event="ready")
    for command in map(json.loads, sys.stdin):
        if command["op"] == "quit":
            break
        try:
            emit(event="transcript", text=transcribe(command.pop("pcm_b64")))
        except Exception:
            # Third-party exception messages may contain recognized text.
            emit(event="error")
        finally:
            mx.clear_cache()


if __name__ == "__main__":
    main()
