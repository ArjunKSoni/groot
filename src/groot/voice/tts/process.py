"""Speaking through a command (`say`, `espeak-ng`), stoppable from another thread."""

import subprocess
import threading

from groot.errors import VoiceError


class SpeakingProcess:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._stopped = False

    def run(self, args: list[str], text: str) -> bytes:
        """Runs the command with the text on stdin (never as an argument, so
        nothing in it can be read as an option) and returns its output."""
        with self._lock:
            self._stopped = False
            try:
                process = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise VoiceError(f"cannot run {args[0]}: {exc.strerror}") from exc
            self._process = process
        out, err = process.communicate(text.encode())
        with self._lock:
            self._process = None
            if self._stopped:
                return b""
        if process.returncode != 0:
            raise VoiceError(f"{args[0]} failed: {err.decode().strip()[:200]}")
        return out

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._process is not None:
                self._process.terminate()
