import json
from pathlib import Path

import numpy as np
import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.speaker.profile import Mic, Profile, Vector, load, save, unit

A = Mic("mac", "Built-in", "apple")
B = Mic("mac", "Built-in", "portaudio")
FIRST: Vector = np.eye(192, dtype=np.float32)[0]
OTHER: Vector = np.eye(192, dtype=np.float32)[1]


def test_voiceprints_are_owner_only_and_each_input_counts_once(settings: Settings) -> None:
    # Arrange
    profile = Profile()
    profile.learn(A, FIRST)
    profile.learn(A, FIRST)
    profile.learn(B, unit(FIRST + OTHER))

    # Act
    save(settings, profile)
    read = load(settings)

    # Assert
    assert len(read.entries) == 2
    assert read.average[0] == pytest.approx(0.92388, abs=0.00001)
    assert settings.voice_id_path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("mic", [A, B])
def test_a_second_speaker_cannot_replace_or_add_an_input(mic: Mic) -> None:
    # Arrange
    profile = Profile()
    profile.learn(A, FIRST)

    # Act & Assert
    with pytest.raises(VoiceError):
        profile.learn(mic, OTHER)


@pytest.mark.parametrize("damage", ["model", "mode", "numbers", "empty"])
def test_unusable_voiceprints_are_refused(settings: Settings, damage: str) -> None:
    # Arrange
    profile = Profile()
    profile.learn(A, FIRST)
    save(settings, profile)
    path = settings.voice_id_path
    data = json.loads(path.read_text())
    if damage == "mode":
        path.chmod(0o644)
    elif damage == "numbers":
        data["entries"][0]["vector"] = [0] * 192
    elif damage == "empty":
        data["entries"] = []
    else:
        data["model"] = "old"
    path.write_text(json.dumps(data))

    # Act & Assert
    with pytest.raises(VoiceError):
        load(settings)


def test_a_missing_model_closes_conversation_but_a_key_still_works(settings: Settings) -> None:
    # Arrange
    from tests.test_voice_runtime import Device

    settings.voice_id = True
    device = Device(settings)

    # Act
    device.command("arm")
    status = device.runtime.handle({"command": "status"})
    device.command("talk")
    device.mic.say("open notes")
    device.wait("idle")
    device.runtime.close()

    # Assert
    assert not status["armed"]
    assert "voice-id learn" in status["voice_id_error"]
    assert device.requests[0]["text"] == "open notes"


def test_forgetting_a_local_voice_never_deletes_service_data(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    from groot import cli, settings_catalog

    env = tmp_path / ".env"
    env.write_text("GROOT_TIMEZONE=UTC\nGROOT_VOICE_ID=true\n")
    monkeypatch.setattr(settings_catalog, "env_file", lambda: env)
    settings.voice_id = True
    settings.service_url = "https://example.com"
    profile = Profile()
    profile.learn(A, FIRST)
    save(settings, profile)
    args = cli._parser().parse_args(["privacy", "delete", "voice_id", "--yes"])

    # Act
    cli.cmd_privacy(settings, args)

    # Assert
    assert not settings.voice_id_path.exists()
    assert not Settings(_env_file=env).voice_id


def test_one_sentence_cannot_change_the_learned_speaker() -> None:
    # Arrange
    from groot.voice.speaker.setup import outlier

    vectors = [FIRST, FIRST, OTHER, FIRST, FIRST]

    # Act
    index = outlier(vectors)

    # Assert
    assert index == 2


def test_a_corrupted_download_is_not_promoted(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    import httpx2

    from groot import config
    from groot.voice.models import setup_speaker

    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, content=bytes(19365639)))

    # Act & Assert
    with httpx2.Client(transport=transport) as http, pytest.raises(VoiceError, match="checksum"):
        setup_speaker(settings, lambda event: None, http=http)


@pytest.mark.anyio
async def test_forget_rearms_the_running_listener_without_voice_id(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    import asyncio
    from tempfile import TemporaryDirectory

    from groot import settings_catalog
    from groot.voice import registry
    from groot.voice.link import serve
    from groot.voice.speaker.setup import change
    from tests.test_voice_runtime import Device, Judge

    with TemporaryDirectory(dir="/tmp") as root:
        settings.data_dir = Path(root)
        settings.voice_id = True
        env = settings.data_dir / ".env"
        env.write_text("GROOT_TIMEZONE=UTC\nGROOT_VOICE_ID=true\n")
        monkeypatch.setattr(settings_catalog, "env_file", lambda: env)
        monkeypatch.setattr(registry, "build_speaker", lambda _: Judge(False))
        profile = Profile()
        profile.learn(A, FIRST)
        save(settings, profile)
        device = Device(settings.model_copy())
        server = asyncio.create_task(serve(device.runtime, settings.voice_socket_path, stdio=False))
        await asyncio.to_thread(device.wait, "ready")
        device.command("arm")
        await asyncio.to_thread(device.wait, "armed")

        # Act
        try:
            await asyncio.to_thread(change, settings, "forget")
            await asyncio.to_thread(device.wait, "armed")
            status = device.runtime.handle({"command": "status"})
        finally:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)

        # Assert
        assert status == {"state": "armed", "armed": True}
        assert not settings.voice_id_path.exists()


@pytest.mark.parametrize(
    ("pause", "level", "expected"),
    [([0.0] * 25, 0.6, b"guest"), ([0.02], 0.03, b"ownerguest")],
    ids=["after-wake", "quiet-continuation"],
)
def test_new_speech_invalidates_an_early_match(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    pause: list[float],
    level: float,
    expected: bytes,
) -> None:
    # Arrange
    from groot.voice.models import speaker_path
    from groot.voice.speaker import engine
    from tests.test_voice_runtime import Room

    judged: list[bytes] = []

    class Recognizer:
        def __init__(self, path: Path) -> None:
            pass

        def judge(self, pcm: bytes, profile: object, replay: int) -> tuple[float, float]:
            judged.append(pcm)
            return 2.0, 0.9 if pcm == b"owner" else 0.1

    monkeypatch.setattr(engine, "Model", Recognizer)
    profile = Profile()
    profile.learn(A, FIRST)
    save(settings, profile)
    path = speaker_path(settings)
    path.parent.mkdir()
    path.touch()
    mic = Room(settings)
    mic.device_name = "laptop"
    verifier = engine.Verifier(settings)
    check = verifier.begin(mic)

    # Act
    check.feed(b"owner", 0.5)
    for quiet in pause:
        check.feed(b"", quiet)
    check.feed(b"guest", level)
    accepted = check.finish()
    verifier.close()

    # Assert
    assert not accepted
    assert judged[-1] == expected


def test_a_model_link_cannot_hide_a_change_to_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    import hashlib

    from groot.voice import models

    model = tmp_path / "model"
    model.write_bytes(b"model")
    link = tmp_path / "linked"
    link.symlink_to(model)
    monkeypatch.setattr(models, "SPEAKER_SHA", hashlib.sha256(b"model").hexdigest())

    # Act & Assert
    with pytest.raises(VoiceError):
        models.speaker_bytes(link)


def test_a_failed_inference_keeps_engine_details_out_of_enrollment() -> None:
    # Arrange
    from groot.voice.speaker.model import Model

    class Broken:
        def run(self, *args: object) -> None:
            raise RuntimeError("engine details")

    model = Model.__new__(Model)
    model.session = Broken()

    # Act & Assert
    with pytest.raises(VoiceError, match="Voice ID"):
        model.embed(b"\x00\x20" * 32000)


def test_a_clean_interrupt_can_match_when_the_replay_is_mixed() -> None:
    # Arrange
    from groot.voice.speaker.model import Model

    class Mixed(Model):
        def __init__(self) -> None:
            pass

        def _embed(self, clip: bytes) -> Vector:
            return OTHER if len(clip) > 32000 else FIRST

    # Act
    length, score = Mixed().judge(b"\x00\x20" * 32000, FIRST, replay_bytes=32000)

    # Assert
    assert (length, score) == (1.0, 1.0)
