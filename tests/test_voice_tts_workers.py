import sys
import textwrap
import threading
from pathlib import Path
from typing import Any

import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.registry import SYNTHESIZERS
from groot.voice.tts.indic_parler import IndicParlerSynthesizer
from groot.voice.tts.maya import MayaSynthesizer
from groot.voice.tts.svara import SvaraSynthesizer
from groot.voice.tts.veena import VeenaSynthesizer
from groot.voice.tts.worker import WorkerSynthesizer


class FakeWorkerSynthesizer(WorkerSynthesizer):
    name = "fake_worker"
    backend = "fake"

    def __init__(self, settings: Settings, script: Path) -> None:
        super().__init__(settings)
        self._script = script

    def _python(self) -> Path:
        return Path(sys.executable)

    def _worker_script(self) -> Path:
        return self._script

    def _load_payload(self) -> dict[str, Any]:
        return {"backend": "fake"}

    def _speak_payload(self, text: str) -> dict[str, Any]:
        return {"text": text}


def test_new_indian_tts_engines_are_registered() -> None:
    # Assert
    assert SYNTHESIZERS["maya"] is MayaSynthesizer
    assert SYNTHESIZERS["svara"] is SvaraSynthesizer
    assert SYNTHESIZERS["veena"] is VeenaSynthesizer
    assert SYNTHESIZERS["indic_parler"] is IndicParlerSynthesizer


def test_worker_synthesizer_speaks_and_stops_process_completely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    script = tmp_path / "worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import base64, json, sys
            for line in sys.stdin:
                cmd = json.loads(line)
                if cmd["op"] == "load":
                    print(json.dumps({"event": "ready"}), flush=True)
                elif cmd["op"] == "speak":
                    pcm = base64.b64encode(b"\\x00\\x00" * 4).decode("ascii")
                    print(json.dumps({
                        "event": "audio", "id": cmd["id"], "rate": 24000, "pcm_b64": pcm
                    }), flush=True)
                    print(json.dumps({"event": "done", "id": cmd["id"]}), flush=True)
                elif cmd["op"] == "quit":
                    break
            """
        )
    )
    played: list[tuple[list[bytes], int]] = []
    settings = Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None)
    synth = FakeWorkerSynthesizer(settings, script)
    monkeypatch.setattr(
        synth._speakers,
        "play_chunks",
        lambda chunks, rate, stopped: played.append((list(chunks), rate)),
    )

    # Act
    synth.prepare()
    process = synth._process
    synth.speak("Namaste.")
    synth.close()

    # Assert
    assert played == [([b"\x00\x00" * 4], 24000)]
    assert process is not None
    assert process.poll() is not None
    assert synth._process is None


def test_stop_releases_the_caller_while_the_worker_is_still_generating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    script = tmp_path / "waiting_worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, sys
            for line in sys.stdin:
                cmd = json.loads(line)
                if cmd["op"] == "load":
                    print(json.dumps({"event": "ready"}), flush=True)
                elif cmd["op"] == "speak":
                    print(json.dumps({
                        "event": "audio", "id": cmd["id"], "rate": 24000, "pcm_b64": "AAA="
                    }), flush=True)
                elif cmd["op"] == "quit":
                    break
            """
        )
    )
    playing = threading.Event()

    def play(chunks: Any, rate: int, stopped: threading.Event) -> None:
        next(chunks)
        playing.set()
        list(chunks)

    settings = Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None)
    synth = FakeWorkerSynthesizer(settings, script)
    monkeypatch.setattr(synth._speakers, "play_chunks", play)
    synth.prepare()
    speaker = threading.Thread(target=synth.speak, args=("Namaste.",), daemon=True)
    speaker.start()
    playing.wait(2)
    try:
        # Act
        synth.stop()
        speaker.join(1)

        # Assert
        assert playing.is_set()
        assert not speaker.is_alive()
        assert synth._process is not None and synth._process.poll() is None
    finally:
        synth.close()


def test_worker_load_error_raises_voice_error_and_stops_process(tmp_path: Path) -> None:
    # Arrange
    script = tmp_path / "fail_worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, sys
            for line in sys.stdin:
                cmd = json.loads(line)
                if cmd["op"] == "load":
                    print(json.dumps({"event": "error", "message": "boom"}), flush=True)
                    break
            """
        )
    )
    settings = Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None)
    synth = FakeWorkerSynthesizer(settings, script)

    # Act & Assert
    with pytest.raises(VoiceError, match="boom"):
        synth.prepare()
    assert synth._process is None
