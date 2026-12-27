"""One worker per runtime. Discard speculative checks when speech resumes."""

import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from groot import client
from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import FRAME_SECONDS, FrameSource
from groot.voice.base import Speaker, VoiceCheck
from groot.voice.models import speaker_path
from groot.voice.speaker.model import History, Model
from groot.voice.speaker.profile import Mic, load

# Matches the minimum energy kept by speech(), scaled as audio.loudness.
MIN_LEVEL = 90 * 8 / 32768


def stamp(path: Path) -> tuple[int, int, int]:
    try:
        info = path.lstat()
        return info.st_ino, info.st_ctime_ns, info.st_size
    except OSError:
        raise VoiceError("Voice ID file unavailable. Run groot voice-id learn.") from None


class Verifier(Speaker):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.version = (stamp(settings.voice_id_path), stamp(speaker_path(settings)))
        profile = load(settings)
        self.profile = profile.average
        self.learned = {e.mic for e in profile.entries}
        self.device = client.device_id(settings)
        self.model = Model(speaker_path(settings))
        self.history = History()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="groot-speaker")
        self.validate()

    def validate(self) -> None:
        if self.version != (stamp(self.settings.voice_id_path), stamp(speaker_path(self.settings))):
            raise VoiceError("Voice ID files changed. Run groot voice-id learn or rearm Groot.")

    def begin(self, source: FrameSource) -> VoiceCheck:
        return Check(self, source)

    def known(self, name: str) -> bool:
        return Mic(self.device, name, self.settings.voice_mic) in self.learned

    def close(self) -> None:
        self.worker.shutdown(wait=False, cancel_futures=True)


class Check(VoiceCheck):
    def __init__(self, verifier: Verifier, source: FrameSource) -> None:
        self.verifier = verifier
        self.source = source
        self.mic = source.device_name
        self.frames: deque[tuple[bytes, bool]] = deque(maxlen=380)
        self.pending: Future[tuple[float, float]] | None = None
        self.sounding = False
        self.changed = False
        self.silent = 0

    def feed(self, frame: bytes, level: float, *, replay: bool = False) -> None:
        if self.mic and self.mic != self.source.device_name:
            self.changed = True
        self.mic = self.source.device_name
        # A recognizer can listen for minutes before detecting a wake.
        # A previous utterance may never lend its match to the next one.
        if (
            level >= MIN_LEVEL
            and self.silent * FRAME_SECONDS >= self.verifier.settings.voice_pause_seconds
            and not replay
        ):
            self.frames.clear()
            self.changed = False
            if self.pending:
                self.pending.cancel()
                self.pending = None
        self.silent = self.silent + 1 if level < MIN_LEVEL else 0
        self.frames.append((frame, replay))
        if level >= MIN_LEVEL:
            self.sounding = True
            if self.pending:
                self.pending.cancel()
                self.pending = None
        elif self.sounding and not replay:
            self.sounding = False
            self._start()

    def _start(self) -> None:
        audio = b"".join(frame for frame, _ in self.frames)
        replay = sum(len(frame) for frame, over in self.frames if over)
        self.pending = self.verifier.worker.submit(
            self.verifier.model.judge, audio, self.verifier.profile, replay
        )

    def finish(self) -> bool:
        if not self.mic or self.changed or self.source.device_name != self.mic:
            return False
        try:
            if self.pending is None:
                self._start()
            assert self.pending is not None
            seconds, score = self.pending.result(timeout=3)
        except Exception:
            return False
        self.verifier.validate()
        if self.source.device_name != self.mic:
            return False
        return self.verifier.history.check(self.mic, seconds, score, at=time.monotonic())
