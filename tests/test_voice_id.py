import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import loudness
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


OWNER, GUEST = 4000, -4000


def sound(value: int, seconds: float) -> list[bytes]:
    """Frames of one speaker: the sign says who, the size how loud."""
    return [np.full(1600, value, dtype="<i2").tobytes()] * round(seconds * 10)


def hum(seconds: float, level: int = 130) -> list[bytes]:
    """A room with a steady noise, a fan say."""
    return [np.tile(np.array([level, -level], dtype="<i2"), 800).tobytes()] * round(seconds * 10)


class Ear:
    """Runs the live check with a model that knows the owner by the sign.
    As the real one does, it takes a mix with enough of the owner for them."""

    def __init__(self, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
        from groot.voice.models import speaker_path
        from groot.voice.speaker import engine
        from tests.test_voice_runtime import Room

        self.judged: list[float] = []
        ear = self

        class Recognizer:
            def __init__(self, path: Path) -> None:
                pass

            def judge(self, pcm: bytes, profile: object, replay: int = 0) -> tuple[float, float]:
                samples = np.frombuffer(pcm, dtype="<i2")
                owner, guest = int((samples > 300).sum()), int((samples < -300).sum())
                seconds = (owner + guest) / 16000
                ear.judged.append(round(seconds, 1))
                if replay:  # The real one judges what came after it as well.
                    ear.judged.append(round((len(pcm) - replay) / 32000, 1))
                return seconds, 0.9 if not guest else 0.6 if owner * 4 >= guest else 0.1

        monkeypatch.setattr(engine, "Model", Recognizer)
        profile = Profile()
        profile.learn(A, FIRST)
        save(settings, profile)
        path = speaker_path(settings)
        path.parent.mkdir()
        path.touch()
        mic = Room(settings)
        mic.device_name = "laptop"
        self.verifier = engine.Verifier(settings)
        self.check = self.verifier.begin(mic)

    def hear(self, *parts: list[bytes], waiting: bool = False, replay: bool = False) -> None:
        for frame in (frame for part in parts for frame in part):
            self.check.feed(frame, loudness(frame), replay=replay, waiting=waiting)

    def settle(self) -> None:
        """Until the worker has done all it was given."""
        self.verifier.worker.submit(lambda: None).result(timeout=5)


@pytest.fixture
def ear(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Ear]:
    heard = Ear(settings, monkeypatch)
    yield heard
    heard.verifier.close()


def test_speech_before_the_name_never_lends_its_match(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(OWNER, 2), hum(2.5, 0), sound(GUEST, 1), waiting=True)
    ear.hear(hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert not accepted
    assert ear.judged[-1] == 1.0


def test_a_pause_in_a_sentence_keeps_its_beginning(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(OWNER, 1), hum(1.5, 0), sound(OWNER, 0.4), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert accepted
    assert 1.4 in ear.judged


@pytest.mark.parametrize("pause", [0.8, 1.5])
@pytest.mark.parametrize("speakers", [(GUEST, OWNER), (OWNER, GUEST)])
def test_nobody_can_add_to_what_the_user_says(
    ear: Ear, speakers: tuple[int, int], pause: float
) -> None:
    # Arrange
    first, second = speakers
    ear.hear(sound(first, 2), hum(pause, 0), sound(second, 2), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert not accepted


@pytest.mark.parametrize("at_once", [True, False])
def test_talk_just_before_the_name_does_not_refuse_the_user(ear: Ear, at_once: bool) -> None:
    # Arrange
    pause = hum(0.0 if at_once else 0.6, 0)
    ear.hear(sound(GUEST, 2), hum(0.8, 0), sound(OWNER, 0.5), pause, waiting=True)
    ear.hear(sound(OWNER, 1.5), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert accepted


def test_a_guest_cannot_use_the_name_right_after_the_user_spoke(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(OWNER, 2), hum(0.8, 0), sound(GUEST, 2), hum(0.6, 0), waiting=True)

    # Act
    accepted = ear.check.finish()

    # Assert
    assert not accepted


def test_talk_nearby_is_not_judged_at_every_breath(ear: Ear) -> None:
    # Arrange
    talk = [*sound(GUEST, 1), *hum(0.3, 0)] * 3

    # Act
    ear.hear(talk, waiting=True)
    ear.settle()

    # Assert
    assert not ear.judged


@pytest.mark.parametrize(
    ("seconds", "score", "refused"),
    [(2.0, 0.35, True), (2.0, 0.45, False), (1.0, 0.1, False)],
    ids=["unlike", "alike", "too-short-to-tell"],
)
def test_a_long_stretch_must_sound_like_the_user(
    seconds: float, score: float, refused: bool
) -> None:
    # Arrange
    from groot.voice.speaker.model import foreign

    # Act
    result = foreign(seconds, score)

    # Assert
    assert result is refused


def test_groots_own_replayed_voice_does_not_refuse_the_user(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(GUEST, 2), replay=True)
    ear.hear(sound(OWNER, 0.4), hum(0.8, 0), sound(OWNER, 2), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert accepted


def test_a_guest_who_interrupts_cannot_be_covered_by_the_user(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(GUEST, 1), replay=True)
    ear.hear(sound(GUEST, 2), hum(0.8, 0), sound(OWNER, 2), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert not accepted


def test_an_interruption_is_judged_twice_at_most(ear: Ear) -> None:
    # Arrange
    ear.hear(sound(GUEST, 1), replay=True)
    ear.hear(sound(OWNER, 2), hum(0.4, 0))

    # Act
    accepted = ear.check.finish()

    # Assert
    assert accepted
    assert sorted(ear.judged) == [2.0, 3.0]


def test_a_steady_noise_does_not_delay_the_check(ear: Ear) -> None:
    # Arrange
    ear.hear(hum(0.5), sound(OWNER, 2), hum(0.4))
    ear.settle()
    before = list(ear.judged)

    # Act
    accepted = ear.check.finish()

    # Assert
    assert accepted
    assert before[-1] == 2.0
    assert ear.judged == before


def test_quiet_words_after_an_early_match_are_judged_too(ear: Ear) -> None:
    # Arrange: louder than the room, but not enough to be told from it while listening.
    ear.hear(hum(0.5), sound(OWNER, 2), hum(0.4), sound(-380, 2))

    # Act
    ear.check.finish()

    # Assert
    assert ear.judged[-1] == 4.0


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


def test_a_voice_learned_on_another_device_counts_while_this_one_listens(
    ear: Ear, settings: Settings
) -> None:
    # Arrange
    elsewhere = Mic("another-device", "Desk", "apple")
    profile = load(settings)
    profile.learn(elsewhere, unit(FIRST + OTHER * 0.2))
    before = ear.verifier.profile

    # Act
    save(settings, profile)
    ear.verifier.validate()

    # Assert
    assert elsewhere in ear.verifier.learned
    assert not np.array_equal(ear.verifier.profile, before)


def test_a_voice_forgotten_on_another_device_is_known_no_more_while_this_one_listens(
    ear: Ear, settings: Settings
) -> None:
    # Arrange
    ear.hear(sound(OWNER, 2), hum(0.4, 0))

    # Act
    settings.voice_id_path.unlink()

    # Assert
    with pytest.raises(VoiceError, match="learn"):
        ear.check.finish()


def test_a_damaged_voiceprint_from_elsewhere_lets_nobody_in(ear: Ear, settings: Settings) -> None:
    # Arrange
    settings.voice_id_path.write_text("{")

    # Act & Assert
    with pytest.raises(VoiceError):
        ear.verifier.validate()
