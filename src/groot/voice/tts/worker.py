"""Running a heavy TTS engine in its own isolated Python environment.

Each engine speaks JSON lines over stdin and stdout (never a network port):
- Parent sends: {"op": "load", ...}, {"op": "speak", "id": n, ...},
  {"op": "stop", "id": n}, {"op": "quit"}.
- Worker sends: {"event": "ready"}, {"event": "audio", "id": n, "rate": r,
  "pcm_b64": "..."}, {"event": "done", "id": n}, {"event": "error", "id": n,
  "message": "..."}.

Each runtime has its own dependencies and releases its model when it exits.
"""

import base64
import contextlib
import queue
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer
from groot.voice.text import speakable
from groot.voice.worker import SpeechWorker

READ_WAIT_SECONDS = 0.1
WORKERS_DIR = Path(__file__).parent / "workers"


class WorkerSynthesizer(SpeechWorker, Synthesizer):
    backend: str

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._stopped = threading.Event()
        self._next_id = 0
        self._speaking: int | None = None

    def _speak_payload(self, text: str) -> dict[str, Any]:
        raise NotImplementedError

    def speak(self, text: str) -> None:
        cleaned = speakable(text)
        if not cleaned:
            return
        with self._request_lock:
            self._stopped.clear()
            self._ensure_loaded()
            with self._lock:
                if self._stopped.is_set() or self._closed:
                    return
                self._next_id += 1
                request_id = self._next_id
                events = self._events
                self._send_locked({"op": "speak", "id": request_id, **self._speak_payload(cleaned)})
                self._speaking = request_id
            try:
                audio = self._audio(events, request_id)
                first = next(audio, None)
                if first is not None:
                    rate, pcm = first
                    self._speakers.play_chunks(self._chunks(pcm, rate, audio), rate, self._stopped)
                elif not self._stopped.is_set():
                    raise VoiceError(f"{self.name} generated no speech")
            finally:
                self.stop()

    def _chunks(
        self, first: bytes, rate: int, audio: Iterator[tuple[int, bytes]]
    ) -> Iterator[bytes]:
        yield first
        for next_rate, pcm in audio:
            if next_rate != rate:
                raise VoiceError(f"{self.name} changed sample rate mid-utterance")
            yield pcm

    def _audio(
        self, events: queue.Queue[dict[str, Any] | None], request_id: int
    ) -> Iterator[tuple[int, bytes]]:
        while not self._stopped.is_set():
            try:
                item = events.get(timeout=READ_WAIT_SECONDS)
            except queue.Empty:
                continue
            if item is None:
                if self._stopped.is_set():
                    return
                raise VoiceError(f"the {self.name} voice worker stopped unexpectedly")
            if item.get("id") != request_id:
                continue
            event = item.get("event")
            if event == "audio":
                try:
                    rate = int(item["rate"])
                    pcm = base64.b64decode(item["pcm_b64"], validate=True)
                except (KeyError, TypeError, ValueError) as exc:
                    raise VoiceError(f"{self.name} returned invalid audio") from exc
                if rate < 10 or len(pcm) % 2:
                    raise VoiceError(f"{self.name} returned invalid mono PCM audio")
                if pcm:
                    yield rate, pcm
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
            request_id = self._speaking
            self._speaking = None
            if request_id is not None:
                with contextlib.suppress(VoiceError):
                    self._send_locked({"op": "stop", "id": request_id})

    def close(self) -> None:
        self.stop()
        super().close()
