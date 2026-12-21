"""Running a heavy TTS engine in its own isolated Python environment.

Each engine speaks JSON lines over stdin and stdout (never a network port):
- Parent sends: {"op": "load", ...}, {"op": "speak", "id": n, ...},
  {"op": "stop"}, {"op": "quit"}.
- Worker sends: {"event": "ready"}, {"event": "audio", "id": n, "rate": r,
  "pcm_b64": "..."}, {"event": "done", "id": n}, {"event": "error", "id": n,
  "message": "..."}.

Keeping each runtime in a separate process guarantees zero dependency conflicts
with Groot and 100% memory release the instant the user switches voice models.
"""

import atexit
import base64
import contextlib
import json
import os
import queue
import subprocess
import threading
from collections import deque
from pathlib import Path
from typing import Any

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer

STOP_WAIT_SECONDS = 3.0
READY_WAIT_SECONDS = 180.0
WORKERS_DIR = Path(__file__).parent / "workers"


class WorkerSynthesizer(Synthesizer):
    """Base synthesizer backed by a long-lived worker subprocess while selected."""

    backend: str

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._events: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=8)
        self._stopped = threading.Event()
        self._loaded = False
        self._next_id = 0
        self._atexit_registered = False

    def _python(self) -> Path:
        raise NotImplementedError

    def _worker_script(self) -> Path:
        raise NotImplementedError

    def _load_payload(self) -> dict[str, Any]:
        raise NotImplementedError

    def _speak_payload(self, text: str) -> dict[str, Any]:
        raise NotImplementedError

    def _worker_env(self) -> dict[str, str]:
        hf_home = self.settings.voice_models_dir / "hf"
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", str(Path.home())),
            "HF_HOME": str(hf_home),
            "HF_HUB_CACHE": str(hf_home / "hub"),
            "TRANSFORMERS_CACHE": str(hf_home / "hub"),
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "PYTORCH_ENABLE_MPS_FALLBACK": "1",
        }
        return env

    def _start_locked(self) -> None:
        python = self._python()
        if not python.is_file():
            raise VoiceError(
                f"the {self.name} voice runtime is not installed yet: restart voice to download it"
            )
        script = self._worker_script()
        try:
            process = subprocess.Popen(
                [str(python), "-u", str(script)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=self._worker_env(),
                bufsize=1,
            )
        except OSError as exc:
            raise VoiceError(f"cannot start {self.name} worker: {exc.strerror}") from exc

        self._process = process
        self._events = queue.Queue()
        self._stderr = deque(maxlen=8)
        self._loaded = False
        if not self._atexit_registered:
            atexit.register(self.close)
            self._atexit_registered = True

        threading.Thread(
            target=self._read_stdout, args=(process, self._events), daemon=True
        ).start()
        threading.Thread(
            target=self._drain_stderr, args=(process, self._stderr), daemon=True
        ).start()

    @staticmethod
    def _read_stdout(
        process: subprocess.Popen[str],
        events: queue.Queue[dict[str, Any] | None],
    ) -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict):
                    events.put(data)
        finally:
            events.put(None)

    @staticmethod
    def _drain_stderr(process: subprocess.Popen[str], sink: deque[str]) -> None:
        assert process.stderr is not None
        for line in process.stderr:
            text = line.strip()
            if text:
                sink.append(text)

    def _send_locked(self, payload: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.poll() is not None or process.stdin is None:
            raise VoiceError(f"the {self.name} voice worker is not running")
        try:
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()
        except OSError as exc:
            raise VoiceError(f"lost connection to {self.name} worker: {exc}") from exc

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                self._start_locked()
            if self._loaded:
                return
            events = self._events
            self._send_locked({"op": "load", **self._load_payload()})

        try:
            reply = events.get(timeout=READY_WAIT_SECONDS)
        except queue.Empty:
            self.close()
            raise VoiceError(f"timed out loading {self.name} voice model") from None
        if reply is None:
            detail = self._stderr[-1] if self._stderr else ""
            self.close()
            suffix = f": {detail[:200]}" if detail else ""
            raise VoiceError(f"the {self.name} voice worker exited while loading{suffix}")
        if reply.get("event") == "error":
            message = str(reply.get("message") or "unknown error")
            self.close()
            raise VoiceError(f"{self.name} could not load: {message}")
        if reply.get("event") != "ready":
            self.close()
            raise VoiceError(f"unexpected response from {self.name} worker")
        with self._lock:
            self._loaded = True

    def prepare(self) -> None:
        self._ensure_loaded()

    def speak(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self._stopped.clear()
        self._ensure_loaded()

        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            events = self._events
            self._send_locked({"op": "speak", "id": request_id, **self._speak_payload(cleaned)})

        while True:
            item = events.get()
            if item is None:
                if self._stopped.is_set():
                    return
                self.close()
                raise VoiceError(f"the {self.name} voice worker stopped unexpectedly")
            if item.get("id") not in (None, request_id):
                continue
            event = item.get("event")
            if event == "audio":
                if self._stopped.is_set():
                    continue
                rate = int(item["rate"])
                pcm = base64.b64decode(item["pcm_b64"])
                if pcm:
                    self._speakers.play(pcm, rate)
            elif event == "done":
                return
            elif event == "error":
                if self._stopped.is_set():
                    return
                raise VoiceError(f"{self.name} could not speak: {item.get('message', 'error')}")

    def stop(self) -> None:
        self._stopped.set()
        self._speakers.stop()
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                with contextlib.suppress(VoiceError):
                    self._send_locked({"op": "stop"})

    def close(self) -> None:
        self._stopped.set()
        self._speakers.stop()
        with self._lock:
            process = self._process
            self._process = None
            self._loaded = False
            if self._atexit_registered:
                atexit.unregister(self.close)
                self._atexit_registered = False
        if process is None:
            return
        if process.poll() is None:
            try:
                if process.stdin is not None:
                    process.stdin.write(json.dumps({"op": "quit"}) + "\n")
                    process.stdin.flush()
                    process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=STOP_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=STOP_WAIT_SECONDS)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=STOP_WAIT_SECONDS)
