"""Local CLI and Settings actions. The service never sees a voiceprint."""

import argparse
import fcntl
import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Any

import numpy as np

from groot import client, settings_catalog
from groot.config import Settings
from groot.errors import GrootError, VoiceError
from groot.storage.files import exclusively
from groot.voice.audio import FrameSource, device, loudness, portaudio
from groot.voice.base import language
from groot.voice.link import voice_id_session
from groot.voice.models import setup_speaker, speaker_bytes, speaker_path
from groot.voice.registry import build_microphone
from groot.voice.speaker.model import Model, accepts, speech
from groot.voice.speaker.profile import CLEAR, Mic, Profile, Vector, load, save, unit
from groot.voice.speaker.prompts import LEARN, LEARN_HI

WARNING = "Anyone nearby can then use conversation mode."


# With several devices, forgetting reaches those that go on asking for a known voice.
OTHERS = "Your other devices forget it too: conversation mode waits there until you learn it again."


def forgetting(settings: Settings) -> str:
    """What the user should know before their voice is forgotten."""
    warning = "Voice ID turns off. " + WARNING
    return f"{warning} {OTHERS}" if settings.shared_settings_path.exists() else warning


@contextmanager
def changing(settings: Settings) -> Iterator[Profile]:
    """The voiceprint as it is right now, to be changed and saved. Another device's
    microphone may have come in while the user was speaking to this one."""
    with exclusively(settings.voice_id_path):
        profile = known(settings)
        yield profile
        save(settings, profile)


def known(settings: Settings) -> Profile:
    if settings.voice_id_path.exists():
        return load(settings)
    return Profile(here=client.device_id(settings))


def forget(settings: Settings) -> None:
    with exclusively(settings.voice_id_path):
        settings.voice_id_path.unlink(missing_ok=True)


def privacy(settings: Settings) -> dict[str, Any]:
    count: int | None = 0
    oldest = None
    if settings.voice_id_path.exists() or settings.voice_id_path.is_symlink():
        try:
            profile = load(settings)
            count = len(profile.entries)
            oldest = min(entry.learned for entry in profile.entries)
        except VoiceError:
            count = None
    return dict(
        id="voice_id",
        title="How your voice sounds",
        what="One set of numbers per microphone. No recordings.",
        where=str(settings.voice_id_path),
        kept_for="Until you forget your voice.",
        count=count,
        oldest=oldest,
        deleting=forgetting(settings) if count != 0 else "",
        bringing_back="",
        still_on=[],
    )


def key(mic: Mic) -> str:
    return hashlib.sha256(json.dumps(asdict(mic), sort_keys=True).encode()).hexdigest()


def status(settings: Settings) -> dict[str, Any]:
    error = ""
    profile = Profile()
    if settings.voice_id or settings.voice_id_path.exists():
        try:
            profile = load(settings)
            if settings.voice_id:
                speaker_bytes(speaker_path(settings))
        except VoiceError as exc:
            error = str(exc)
    try:
        chosen = device(settings.voice_input_device)
        name = str(portaudio().query_devices(chosen, "input")["name"])
    except Exception:
        name = settings.voice_input_device or "Default microphone"
    current = Mic(client.device_id(settings), name, settings.voice_mic)
    devices = _devices(settings, profile)
    apart = {e.mic for e in profile.apart}
    return dict(
        enabled=settings.voice_id,
        error=error,
        current=name,
        mode=current.mode,
        learned=any(e.mic == current for e in profile.entries),
        forgetting=forgetting(settings),
        inputs=[
            dict(
                id=key(e.mic),
                name=e.mic.name,
                mode=e.mic.mode,
                date=e.learned,
                # Empty for this one.
                device=devices[e.mic.device],
                # Whether it is somebody else's voice, going by what is known here.
                apart=e.mic in apart,
            )
            for e in profile.entries
        ],
    )


def _devices(settings: Settings, profile: Profile) -> dict[str, str]:
    """What the user calls each device that a microphone was learned on."""
    found = {e.mic.device: "another device" for e in profile.entries} | {profile.here: ""}
    if len(found) > 1:
        try:
            view = client.request(settings, "GET", "/devices")
        except GrootError:
            return found
        names = {d["here"]: d["name"] for d in view["devices"] if d["here"] in found}
        found |= names | {profile.here: ""}
    return found


def outlier(vectors: list[Vector]) -> int | None:
    """Ask for the sentence least like the others again."""
    if len(vectors) < 2:
        return None
    scores = [
        float(v @ unit(np.mean(vectors[:i] + vectors[i + 1 :], axis=0)))
        for i, v in enumerate(vectors)
    ]
    return scores.index(min(scores)) if min(scores) < CLEAR else None


def capture(source: FrameSource) -> bytes:
    frames = []
    quiet = 0
    started = False
    for _ in range(120):
        frame = source.read(3)
        if frame is None:
            raise VoiceError("The microphone stopped. Check its permission and try again.")
        frames.append(frame)
        if loudness(frame) >= 0.035:
            started = True
            quiet = 0
        elif started:
            quiet += 1
            if quiet >= 9:
                break
    return b"".join(frames)


def sample(model: Model, pcm: bytes) -> Vector:
    if len(speech(pcm)) < 48000:
        raise VoiceError("Please speak a little longer.")
    levels = [loudness(pcm[i : i + 3200]) for i in range(0, len(pcm), 3200)]
    low, high = np.percentile(levels, [10, 90])
    if (
        high < max(0.04, low * 3)
        or np.mean(np.abs(np.frombuffer(pcm, dtype=np.int16).astype(float)) > 32700) > 0.02
    ):
        raise VoiceError("Too much noise or clipping. Try again in a quieter place.")
    return model.embed(pcm)


def listen(settings: Settings, profile: Profile, *, testing: bool) -> str:
    model = Model(speaker_path(settings))
    microphone = build_microphone(settings)
    microphone.prepare()
    prompts = LEARN_HI if language(settings.voice_locale) == "hi" else LEARN
    vectors: list[Vector] = []
    index = 0
    name = ""
    retry = ""
    for _ in range(15):
        source = microphone.open()
        try:
            if source.read(4) is None or not source.device_name:
                raise VoiceError(
                    "Could not identify this microphone. Rebuild the Mac helper or select an input."
                )
            if name and source.device_name != name:
                raise VoiceError("The microphone changed. Start over.")
            name = source.device_name
            prompt = "Say a sentence normally." if testing else prompts[index]
            print(f"{retry}{name} · {index + 1} of {1 if testing else 5}\n{prompt}", flush=True)
            pcm = capture(source)
            if source.device_name != name:
                raise VoiceError("The microphone changed. Start over.")
        finally:
            source.close()
        if testing:
            duration, score = model.judge(pcm, profile.average)
            return (
                "That sounded like you."
                if accepts(duration, score, recent=False)
                else "That didn't sound like you."
            )
        try:
            vector = sample(model, pcm)
        except VoiceError as exc:
            retry = f"{exc} "
            continue
        retry = ""
        vectors[index : index + 1] = [vector]
        if len(vectors) < len(prompts):
            index = len(vectors)
            continue
        odd = outlier(vectors)
        if odd is None:
            break
        retry = "That sentence sounded different. Please try again. "
        index = odd
    else:
        raise VoiceError("Couldn't learn a consistent voice. Start over in a quiet place.")
    with changing(settings) as now:
        now.learn(
            Mic(client.device_id(settings), name, settings.voice_mic),
            unit(np.mean(vectors, axis=0)),
        )
    return "Voice learned."


def switch(settings: Settings, on: bool) -> None:
    if settings.voice_id != on:
        settings_catalog.change(settings_catalog.env_file(), "voice_id", str(on).lower())
        settings.voice_id = on


def change(settings: Settings, action: str, ref: str = "") -> str:
    try:
        settings.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (settings.data_dir / ".voice-id.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with voice_id_session(settings.voice_socket_path):
                if action == "forget":
                    switch(settings, False)
                    forget(settings)
                    return "Voice forgotten. " + WARNING
                if action == "off":
                    switch(settings, False)
                    return "Voice ID off. " + WARNING
                if action == "remove":
                    with changing(settings) as profile:
                        kept = [e for e in profile.entries if key(e.mic) != ref]
                        if not kept or len(kept) == len(profile.entries):
                            raise VoiceError("Use Forget my voice for the last microphone.")
                        profile.entries = kept
                    return "Microphone removed."
                profile = known(settings)
                if action == "test":
                    if not profile.entries:
                        raise VoiceError("Run groot voice-id learn first.")
                    return listen(settings, profile, testing=True)
                # A voice learned on another device comes without the model.
                setup_speaker(settings, lambda progress: print(progress.describe(), flush=True))
                if action == "on" and profile.entries:
                    Model(speaker_path(settings))
                    result = "Voice ID on."
                else:
                    result = listen(settings, profile, testing=False)
                switch(settings, True)
                return result
    except BlockingIOError:
        raise VoiceError("Voice ID setup is already running.") from None
    except OSError:
        raise VoiceError("Could not update Voice ID. Check local file permissions.") from None


def command(settings: Settings, args: argparse.Namespace) -> None:
    if args.action == "status":
        info = status(settings)
        if args.json:
            print(json.dumps(info))
        else:
            print("Voice ID on" if info["enabled"] else "Voice ID off")
            print("In use:", info["current"], info["mode"])
            for mic in info["inputs"]:
                on = f"on {mic['device']} " if mic["device"] else ""
                note = " (sounds like somebody else, so it isn't used)" if mic["apart"] else ""
                print(mic["name"], mic["mode"], f"learned {on}{mic['date']}{note}", mic["id"])
            if info["error"]:
                print(info["error"])
        return
    if args.action in ("forget", "remove", "off") and not args.yes:
        said = {"remove": "Remove this input?", "forget": f"{forgetting(settings)} Continue?"}
        warning = said.get(args.action, f"{WARNING} Continue?")
        if input(warning + " [y/N] ").strip().lower() not in ("y", "yes"):
            return
    print(change(settings, args.action, args.ref))
