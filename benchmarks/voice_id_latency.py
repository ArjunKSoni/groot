"""Time the open microphone check including the wait after a 400 ms pause.

Run on a Mac or Pi with a local ONNX file. Uses synthetic PCM in a temporary
data directory. This measures timing only, never speaker accuracy.
"""

import argparse
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from groot.config import Settings
from groot.voice.audio import FRAME_SAMPLES, FrameSource, loudness
from groot.voice.models import speaker_path
from groot.voice.speaker.engine import Verifier
from groot.voice.speaker.profile import Mic, Profile, save


class Input(FrameSource):
    device_name = "synthetic"

    def read(self, timeout: float) -> None:
        return None

    def close(self) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--count", type=int, default=20)
    args = parser.parse_args()
    rng = np.random.default_rng(42)
    with TemporaryDirectory() as folder:
        settings = Settings(_env_file=None, timezone="UTC", data_dir=Path(folder))
        settings.voice_models_dir.mkdir()
        shutil.copyfile(args.model, speaker_path(settings))
        profile = Profile()
        profile.learn(Mic("local", "synthetic", "portaudio"), np.ones(192, dtype=np.float32))
        save(settings, profile)
        verifier = Verifier(settings)
        try:
            for frames, replay, noise in (
                (10, 0, 0),
                (20, 0, 0),
                (40, 0, 0),
                (50, 20, 0),
                (20, 0, 130),
                (40, 0, 130),
            ):
                room = rng.normal(0, noise, FRAME_SAMPLES).astype("<i2").tobytes()
                waits = []
                for _ in range(args.count):
                    check = verifier.begin(Input())
                    for i in range(frames):
                        frame = rng.normal(0, 2100, FRAME_SAMPLES).astype("<i2").tobytes()
                        check.feed(frame, loudness(frame), replay=i < replay)
                    # 100 ms have already elapsed when the first quiet frame arrives.
                    check.feed(room, loudness(room))
                    for _ in range(3):
                        time.sleep(0.1)
                        check.feed(room, loudness(room))
                    start = time.perf_counter()
                    check.finish()
                    waits.append((time.perf_counter() - start) * 1000)
                p50, p95 = np.percentile(waits, [50, 95])
                label = "interruption" if replay else f"{frames / 10:g} s"
                if noise:
                    label += " in a noisy room"
                print(f"{label} · median {p50:.1f} ms · p95 {p95:.1f} ms", flush=True)
        finally:
            verifier.close()


if __name__ == "__main__":
    main()
