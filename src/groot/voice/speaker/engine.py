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
from groot.voice.endpoint import VOICE_OVER_QUIET
from groot.voice.models import speaker_path
from groot.voice.speaker.model import History, Model, foreign, speaks
from groot.voice.speaker.profile import MISSING, Mic, load

# Matches the minimum energy kept by speech(), scaled as audio.loudness.
MIN_LEVEL = 90 * 8 / 32768
# The most frames a check keeps: 38 seconds.
FRAMES = 380
# After a pause this long somebody else may be speaking, so what follows is
# judged by itself too.
STRETCH_PAUSE = 0.5

# Seconds of speech and the score, for the whole utterance and for its last stretch.
Judged = tuple[tuple[float, float], tuple[float, float]]


def sounds(level: float, quietest: float) -> bool:
    """Whether a frame this loud may hold a voice in a room this quiet. Lower
    than `endpoint.voiced`: here a missed word would go unjudged."""
    return level >= max(MIN_LEVEL, quietest * VOICE_OVER_QUIET)


def stamp(
    path: Path, missing: str = "Voice ID file unavailable. Run groot voice-id learn."
) -> tuple[int, int, int]:
    try:
        info = path.lstat()
        return info.st_ino, info.st_ctime_ns, info.st_size
    except OSError:
        raise VoiceError(missing) from None


class Verifier(Speaker):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.device = client.device_id(settings)
        self._follow()
        self.version = stamp(speaker_path(settings))
        self.model = Model(speaker_path(settings))
        self.history = History()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="groot-speaker")
        self.validate()

    def validate(self) -> None:
        if self.version != stamp(speaker_path(self.settings)):
            raise VoiceError("Voice ID files changed. Run groot voice-id learn or rearm Groot.")
        if self.heard_as != stamp(self.settings.voice_id_path, MISSING):
            self._follow()

    def _follow(self) -> None:
        """Goes by the voiceprint as it is now. Another of the user's devices may have
        learned or removed a microphone while this one listens."""
        path = self.settings.voice_id_path
        self.heard_as = stamp(path, MISSING)
        profile = load(self.settings)
        self.profile = profile.average
        self.learned = {e.mic for e in profile.entries}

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
        self.frames: deque[tuple[bytes, bool]] = deque(maxlen=FRAMES)
        # What was said since the last pause, and the results for what came before it.
        self.stretch: deque[bytes] = deque(maxlen=FRAMES)
        self.earlier: list[Future[Judged]] = []
        self.pending: Future[Judged] | None = None
        # Frames that came after `pending` was started.
        self.later = 0
        self.levels: deque[float] = deque(maxlen=FRAMES)
        self.sounding = False
        self.changed = False
        self.silent = 0

    def feed(
        self, frame: bytes, level: float, *, replay: bool = False, waiting: bool = False
    ) -> None:
        if self.mic and self.mic != self.source.device_name:
            self.changed = True
        self.mic = self.source.device_name
        before = min(self.levels, default=0.0)
        self.levels.append(level)
        if sounds(before, level):
            # Even the quietest frame so far was a voice next to this one.
            self.sounding, self.silent = True, 0
        voice = sounds(level, min(self.levels))
        if voice and not replay:
            self._resumed(self.silent * FRAME_SECONDS, waiting)
        self.silent = 0 if voice else self.silent + 1
        self.frames.append((frame, replay))
        self.later += 1
        if not replay:
            self.stretch.append(frame)
        if voice:
            self.sounding = True
            if self.pending:
                self.pending.cancel()
                self.pending = None
        elif (
            self.sounding
            and not replay
            # Most talk nearby never says the name: don't judge it at every breath.
            and (not waiting or self.silent * FRAME_SECONDS >= STRETCH_PAUSE)
        ):
            self.sounding = False
            self._start()

    def _resumed(self, pause: float, waiting: bool) -> None:
        """Somebody speaks again after a pause: maybe somebody else."""
        if waiting and pause >= self.verifier.settings.voice_pause_seconds:
            # A recognizer can listen for minutes before detecting a wake.
            # A previous utterance may never lend its match to the next one.
            self.frames.clear()
            self.changed = False
        if pause >= STRETCH_PAUSE:
            if not waiting:
                self.earlier.append(self._latest())
                self.pending = None
            self.stretch.clear()

    def _start(self) -> Future[Judged]:
        """Judge all of it, and the last stretch by itself."""
        audio = b"".join(frame for frame, _ in self.frames)
        replay = sum(len(frame) for frame, over in self.frames if over)
        last = b"".join(self.stretch)
        self.pending = self.verifier.worker.submit(self._judge, audio, replay, last)
        self.later = 0
        return self.pending

    def _judge(self, audio: bytes, replay: int, last: bytes) -> Judged:
        model, profile = self.verifier.model, self.verifier.profile
        stretch = model.judge(last, profile)
        if len(last) == len(audio):
            return stretch, stretch
        if replay + len(last) == len(audio):
            # The stretch is all there is without the replay: don't judge it twice.
            return max(model.judge(audio, profile), stretch, key=lambda each: each[1]), stretch
        return model.judge(audio, profile, replay), stretch

    def _latest(self) -> Future[Judged]:
        """The result for all that was heard: the early one, unless somebody
        spoke after it was started, too quietly to be noticed then."""
        if self.pending:
            audio = b"".join(frame for frame, _ in self.frames)
            after = sum(len(frame) for frame, _ in list(self.frames)[-self.later :])
            if not self.later or not speaks(audio, len(audio) - after):
                return self.pending
        return self._start()

    def finish(self) -> bool:
        if not self.mic or self.changed or self.source.device_name != self.mic:
            return False
        try:
            results = [each.result(timeout=3) for each in (*self.earlier, self._latest())]
        except Exception:
            return False
        self.verifier.validate()
        if self.source.device_name != self.mic:
            return False
        if any(foreign(*stretch) for _, stretch in results):
            return False
        (seconds, score), _ = results[-1]
        return self.verifier.history.check(self.mic, seconds, score, at=time.monotonic())
