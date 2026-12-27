"""Local Voice ID trial. Run with python -m benchmarks.voice_trial --help."""

import argparse
import contextlib
import os
import re
import select
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

import numpy as np

from groot.config import REPO_ROOT, Settings
from groot.errors import VoiceError
from groot.voice.audio import FRAME_BYTES, device_names
from groot.voice.base import Microphone
from groot.voice.registry import build_microphone, build_synthesizer
from groot.voice.speaker.model import History, Model, accepts, speech
from groot.voice.speaker.profile import Vector, unit
from groot.voice.speaker.prompts import LEARN, LEARN_HI

ROOT = REPO_ROOT / ".spike" / "voice-trial"
ROOMS = ("quiet", "normal", "loud")
QUESTIONS = (
    "Hey Groot, what time is my first meeting tomorrow?",
    "Scroll down.",
    "Read the latest messages from this afternoon.",
    "Open Notes.",
    "Show me everything I need to finish by Friday.",
    "Next one.",
    "Remind me to pick up the package on my way home.",
    "Go back.",
    "How much time do I have before lunch today?",
    "Zoom in.",
    "Could you move the team meeting to next Tuesday?",
    "Keep going.",
    "Which days are free for a visit to Mumbai?",
    "Try again.",
    "What's the most important thing on my list today?",
    "After lunch.",
    "Make a shopping list with milk, rice and vegetables.",
    "Tomorrow.",
    "Please find the notes from yesterday's design review.",
    "The other one.",
    "Check whether I have anything planned for the weekend.",
    "Set a timer for about fifteen minutes from now.",
    "What did we decide to work on after the holidays?",
    "Tell me about my next appointment in a little more detail.",
    "Remind me to call the dentist before five this evening.",
    "Please show me the last three things I asked about.",
    "Who else will be at the meeting on Wednesday afternoon?",
    "Wait, what about Friday instead of Thursday?",
    "Hold on, could you show me the whole week?",
    "Groot, how about the following Monday morning?",
)
OVER = len(QUESTIONS) - 3


@dataclass(frozen=True)
class Result:
    passed: bool | None
    summary: str


def rates(long: list[bool], short: list[bool], guest: list[bool]) -> Result:
    groups = (long, short, guest)
    passed = None
    if all(groups):
        passed = mean(long) >= 0.95 and mean(short) >= 0.85 and mean(guest) <= 0.03
    summary = "  ".join(
        f"{label} {sum(group)}/{len(group)} ({mean(group):.1%})" if group else f"{label} missing"
        for label, group in zip(("owner long", "owner short", "guest long"), groups, strict=True)
    )
    return Result(passed, summary)


def record(mic: Microphone, prompt: str, *, interrupt: bool) -> bytes:
    """Start and stop by hand so TV speech cannot end a trial early."""
    from concurrent.futures import ThreadPoolExecutor

    with contextlib.closing(mic.open()) as source, ThreadPoolExecutor(1) as pool:
        frames: list[bytes] = []
        if source.read(5) is None:
            raise VoiceError("Microphone did not start")
        speaker = None
        if interrupt:
            speaker = build_synthesizer(mic.settings)
            speaker.prepare()
            job = pool.submit(speaker.speak, "Your next appointment is on Thursday at three.")
        try:
            print(f"Speak now — {prompt}", flush=True)
            while len(frames) < 120:
                frame = source.read(2)
                if frame is None:
                    raise VoiceError("Microphone stopped")
                frames.append(frame)
                if interrupt and speaker and len(frames) == 15:
                    speaker.stop()
                    job.result()
                if len(frames) >= 5 and select.select([sys.stdin], [], [], 0)[0]:
                    input()
                    break
        finally:
            if speaker:
                speaker.close()
    return b"".join(frames)


@dataclass(frozen=True)
class Session:
    room: str
    who: str
    prompts: Sequence[str]
    indices: list[int]


def schedule(room: str, who: str) -> range | tuple[int, ...]:
    if who == "learn":
        return range(len(LEARN))
    if room == "loud":
        return (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 27, 28, 29)
    return range(len(QUESTIONS))


def remaining(device: Path, *, hindi: bool, second_guest: bool = False) -> Iterator[Session]:
    for room in ROOMS:
        people = ["learn"] if room == "quiet" else []
        people.extend(["owner", "guest"])
        if second_guest:
            people.append("guest2")
        for who in people:
            folder = device / room / who
            todo = [i for i in schedule(room, who) if not (folder / f"{i:02}.pcm").is_file()]
            if todo:
                prompts = (LEARN_HI if hindi else LEARN) if who == "learn" else QUESTIONS
                yield Session(room, who, prompts, todo)


def save_clip(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise VoiceError("A recording already exists for this prompt") from None
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(pcm)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def collect(mic: Microphone, device: Path, session: Session) -> None:
    folder = device / session.room / session.who
    print(f"\n{device.name} · {session.who} · {session.room} · {len(session.indices)} left")
    print(
        {
            "quiet": "Turn the TV off.",
            "normal": "Set the TV to normal volume.",
            "loud": "Turn the TV up. This session is for information only.",
        }[session.room]
    )
    print("Press Enter to start and again to finish speaking. Ctrl-C pauses the trial.")
    for position, index in enumerate(session.indices, 1):
        prompt = session.prompts[index]
        while True:
            print(f"\n{position}/{len(session.indices)}  {prompt}")
            if index >= OVER:
                print("Talk over the answer as soon as it starts.")
            input("Ready? ")
            pcm = record(mic, prompt, interrupt=index >= OVER)
            if len(speech(pcm)) < (48000 if session.who == "learn" else 3200):
                print("Too little speech, please try again.")
                continue
            if input("Enter to keep, r to retry. ").strip().lower() != "r":
                save_clip(folder / f"{index:02}.pcm", pcm)
                break


def trial_path(root: Path, label: str, mode: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", label):
        raise VoiceError("Use a short device label with letters, digits, underscores or hyphens")
    return root / f"{label}-{mode}"


def recordings(root: Path) -> list[Path]:
    files = []
    for path in root.glob("*/*/*/[0-9][0-9].pcm"):
        device, room, who, _ = path.relative_to(root).parts
        if (
            device.endswith(("-apple", "-portaudio"))
            and room in ROOMS
            and who in ("learn", "owner", "guest", "guest2")
            and int(path.stem) in schedule(room, who)
            and path.resolve() == path.absolute()
            and path.is_file()
        ):
            files.append(path)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    capture = commands.add_parser("record", help="start or resume a guided trial")
    capture.add_argument("label", help="a distinct short label for this microphone")
    capture.add_argument("--mode", choices=("portaudio", "apple"), help="only use this mode")
    capture.add_argument("--device", help="input name from groot voice-devices")
    capture.add_argument("--hindi", action="store_true", help="Hindi enrollment prompts")
    capture.add_argument("--second-guest", action="store_true", help="include another guest")
    report = commands.add_parser("report", help="score recorded trials")
    report.add_argument(
        "--memo", action="append", type=Path, default=[], help="one phone voice memo"
    )
    commands.add_parser("clear", help="delete only the trial's own recordings")
    args = parser.parse_args()
    if args.action == "record":
        model = Model(MODEL, benchmark=True)
        print(f"Private trial recordings stay in {ROOT} until you run clear.")
        print("Disarm Groot first so it cannot hear the trial. Only record willing speakers.")
        modes = ["portaudio", "apple"] if sys.platform == "darwin" else ["portaudio"]
        if args.mode:
            modes = [args.mode]
        chosen = args.device
        if not chosen:
            devices = device_names("in")
            for i, name in enumerate(devices, 1):
                print(f"{i}. {name}")
            choice = input("Microphone number for this trial? ").strip()
            if not choice.isdecimal() or not 1 <= int(choice) <= len(devices):
                parser.error("Choose a listed input device")
            chosen = devices[int(choice) - 1]
        for mode in modes:
            device = trial_path(ROOT, args.label, mode)
            sessions = list(remaining(device, hindi=args.hindi, second_guest=args.second_guest))
            if not sessions:
                continue
            settings = Settings(
                timezone="UTC",
                voice_input_device=chosen,
                voice_mic=mode,
                voice_tts="say" if sys.platform == "darwin" else "espeak",
                voice_tts_voice="",
            )
            mic = build_microphone(settings)
            mic.prepare()
            for session in sessions:
                collect(mic, device, session)
        run_report(ROOT, [], model)
    elif args.action == "clear":
        paths = recordings(ROOT)
        if paths and input(f"Delete {len(paths)} recordings permanently? [y/N] ") == "y":
            for path in paths:
                path.unlink()
    else:
        run_report(ROOT, args.memo, Model(MODEL, benchmark=True))


MODEL = ROOT.parent / "voice-id-release" / "redimnet2-b3-mix.onnx"


def memo(path: Path) -> bytes:
    """Decode a local memo without writing a converted copy."""
    import av

    with path.open("rb") as source, av.open(source, mode="r") as audio:
        converter = av.AudioResampler(format="s16", layout="mono", rate=16000)
        pcm = bytearray()
        for frame in audio.decode(audio=0):
            for chunk in converter.resample(frame):
                pcm.extend(chunk.to_ndarray().tobytes())
            if len(pcm) > 32000 * 120:
                raise VoiceError("Please use a short voice memo (two minutes at most)")
        for chunk in converter.resample(None):
            pcm.extend(chunk.to_ndarray().tobytes())
    return bytes(pcm)


def verdict(result: Result, *, complete: bool, room: str) -> str:
    if room == "loud":
        return "INFORMATION ONLY"
    if not complete or result.passed is None:
        return "INCOMPLETE"
    return "PASS" if result.passed else "FAIL"


def measure(model: Model, profile: Vector, folder: Path) -> str:
    long: list[bool] = []
    short: list[bool] = []
    guest: list[bool] = []
    complete = True
    for who in ("owner", "guest", "guest2"):
        if who == "guest2" and not any((folder / who).glob("*.pcm")):
            continue
        history = History()
        at = 0.0
        for i in schedule(folder.name, who):
            path = folder / who / f"{i:02}.pcm"
            if not path.exists():
                complete = False
                continue
            pcm = path.read_bytes()
            at += len(pcm) / 32000 + 1.0
            length, score = model.judge(pcm, profile, 15 * FRAME_BYTES if i >= OVER else 0)
            passed = history.check(folder.parent.name, length, score, at=at)
            if who == "owner":
                (long if length >= 1.5 else short).append(passed)
            elif length >= 1.5:
                guest.append(passed)
    result = rates(long, short, guest)
    return f"{verdict(result, complete=complete, room=folder.name)}  {result.summary}"


def run_report(root: Path, memos: Sequence[Path], model: Model) -> None:
    learned = sorted({p.parents[2] for p in recordings(root)})
    if not learned:
        raise VoiceError("No trial recordings. Start with record LABEL.")
    profiles = []
    for device in learned:
        enrollment = device / "quiet" / "learn"
        files = [enrollment / f"{i:02}.pcm" for i in range(5)]
        if not all(p.is_file() for p in files):
            raise VoiceError(f"Finish enrollment for {device.name} first")
        vectors = [model.embed(path.read_bytes()) for path in files]
        profiles.append(unit(np.mean(vectors, axis=0)))
    profile = unit(np.mean(profiles, axis=0))
    for device in learned:
        for room in ROOMS:
            print(device.name, room, measure(model, profile, device / room), flush=True)
    for index, path in enumerate(memos, 1):
        seconds, score = model.judge(memo(path), profile)
        match = accepts(seconds, score, recent=False)
        print(f"Phone memo {index} — {'recognized' if match else 'unrecognized'}")
    median, tail = np.percentile(model.times, [50, 95])
    print(f"Single-core inference median {median:.0f} ms, p95 {tail:.0f} ms.")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (VoiceError, OSError, EOFError, KeyboardInterrupt) as error:
        sys.exit(str(error) or "Trial stopped")
