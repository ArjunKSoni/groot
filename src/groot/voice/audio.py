"""The microphone and the speakers, through PortAudio (`sounddevice`), on a Mac
and on Linux alike. Everything is 16 kHz mono 16-bit PCM in 100 ms frames."""

import math
import queue
import threading
from abc import ABC, abstractmethod
from array import array
from types import ModuleType
from typing import Any, Literal

from groot.errors import VoiceError

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 1_600
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
FRAME_BYTES = FRAME_SAMPLES * 2


def _sounddevice() -> ModuleType:
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        raise VoiceError("install PortAudio and run uv sync --extra voice") from exc
    return sounddevice


def loudness(frame: bytes) -> float:
    """Root-mean-square of a frame, scaled so speech fills most of 0 to 1."""
    samples = array("h", frame[: len(frame) - len(frame) % 2])
    if not samples:
        return 0.0
    mean = sum(sample * sample for sample in samples) / len(samples)
    return min(1.0, math.sqrt(mean) / 32768 * 8)


def device(setting: str) -> int | str | None:
    """A device setting: empty is the default device, a number its index, else its name."""
    setting = setting.strip()
    if not setting:
        return None
    return int(setting) if setting.isdigit() else setting


class FrameSource(ABC):
    """An open microphone."""

    @abstractmethod
    def read(self, timeout: float) -> bytes | None:
        """The next frame, or None if none came within `timeout` seconds."""

    @abstractmethod
    def close(self) -> None: ...


class AudioInput(ABC):
    @abstractmethod
    def open(self) -> FrameSource: ...


class AudioOutput(ABC):
    @abstractmethod
    def play(self, pcm: bytes, rate: int) -> None:
        """Plays mono 16-bit audio, returning when it has played or `stop` was called."""

    @abstractmethod
    def stop(self) -> None: ...


class Microphone(AudioInput):
    def __init__(self, device_setting: str = "") -> None:
        self._device = device(device_setting)

    def open(self) -> FrameSource:
        return _MicStream(self._device)


class _MicStream(FrameSource):
    def __init__(self, chosen: int | str | None) -> None:
        sounddevice = _sounddevice()

        self._frames: queue.Queue[bytes] = queue.Queue()

        def captured(data: Any, frames: int, time: Any, status: object) -> None:
            self._frames.put(bytes(data))

        try:
            self._stream = sounddevice.RawInputStream(
                samplerate=SAMPLE_RATE,
                blocksize=FRAME_SAMPLES,
                device=chosen,
                channels=1,
                dtype="int16",
                callback=captured,
            )
            self._stream.start()
        except (sounddevice.PortAudioError, ValueError) as exc:
            raise VoiceError(f"cannot open the microphone: {exc}") from exc

    def read(self, timeout: float) -> bytes | None:
        try:
            return self._frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


class Speakers(AudioOutput):
    """Plays in small pieces so `stop` takes effect within a tenth of a second."""

    def __init__(self, device_setting: str = "") -> None:
        self._device = device(device_setting)
        self._stopped = threading.Event()

    def play(self, pcm: bytes, rate: int) -> None:
        sounddevice = _sounddevice()

        self._stopped.clear()
        piece = rate // 10 * 2
        try:
            stream = sounddevice.RawOutputStream(
                samplerate=rate, device=self._device, channels=1, dtype="int16"
            )
            stream.start()
        except (sounddevice.PortAudioError, ValueError) as exc:
            raise VoiceError(f"cannot open the speaker: {exc}") from exc
        try:
            for start in range(0, len(pcm), piece):
                if self._stopped.is_set():
                    stream.abort()
                    return
                stream.write(pcm[start : start + piece])
            stream.stop()
        finally:
            stream.close()

    def stop(self) -> None:
        self._stopped.set()


def _devices() -> list[tuple[int, str, list[str]]]:
    """Each audio device: its number, its name, and whether it records ("in") or plays ("out")."""
    sounddevice = _sounddevice()
    devices = []
    for index, info in enumerate(sounddevice.query_devices()):
        kinds = [
            kind
            for kind, channels in (("in", "max_input_channels"), ("out", "max_output_channels"))
            if info.get(channels, 0)
        ]
        devices.append((index, str(info["name"]), kinds))
    return devices


def list_devices() -> list[str]:
    """Every audio device, for `groot voice-devices`."""
    return [f"{index:>3}  {name}  ({'/'.join(kinds)})" for index, name, kinds in _devices()]


def device_names(kind: Literal["in", "out"]) -> list[str]:
    """The names of the microphones ("in") or speakers ("out"), for Settings' menus."""
    return [name for _, name, kinds in _devices() if kind in kinds]
