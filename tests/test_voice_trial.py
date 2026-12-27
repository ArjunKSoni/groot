from pathlib import Path

import pytest

from benchmarks.voice_trial import rates, remaining, save_clip
from groot.errors import VoiceError
from groot.voice.speaker.model import History, accepts, speech


@pytest.mark.parametrize(
    ("long", "short", "guest", "passed"),
    [
        ([True] * 19 + [False], [True] * 17 + [False] * 3, [False] * 97 + [True] * 3, True),
        ([True] * 18 + [False], [True], [False], False),
        ([True], [True] * 5 + [False], [False], False),
        ([True], [True], [False] * 29 + [True], False),
        ([True], [True], [], None),
    ],
)
def test_trial_requires_all_three_targets(
    long: list[bool], short: list[bool], guest: list[bool], passed: bool | None
) -> None:
    # Act
    result = rates(long, short, guest)

    # Assert
    assert result.passed is passed


def test_only_last_four_seconds_of_speech_survive_pauses() -> None:
    # Arrange
    quiet = bytes(32000)
    first = b"\x00\x0a" * 16000
    last = b"\x00\x10" * 32000

    # Act
    clip = speech(quiet + first * 3 + quiet + last + quiet)

    # Assert
    assert clip == first * 2 + last


def test_trial_does_not_admit_very_short_clips_even_after_a_match() -> None:
    # Act
    decisions = [
        accepts(length, score, recent=True)
        for length, score in ((0.4, 0.9), (0.5, 0.3), (1.49, 0.31), (1.5, 0.39), (2, 0.4))
    ]

    # Assert
    assert decisions == [False, True, True, False, True]


def test_an_incomplete_session_cannot_pass_even_with_perfect_rates() -> None:
    # Arrange
    from benchmarks.voice_trial import verdict

    result = rates([True], [True], [False])

    # Act
    decision = verdict(result, complete=False, room="quiet")

    # Assert
    assert decision == "INCOMPLETE"


def test_loud_tv_does_not_decide_the_trial() -> None:
    # Arrange
    from benchmarks.voice_trial import verdict

    result = rates([False], [False], [True])

    # Act
    decision = verdict(result, complete=True, room="loud")

    # Assert
    assert decision == "INFORMATION ONLY"


def test_the_model_checks_the_same_speech_across_different_recordings() -> None:
    # Arrange
    import numpy as np

    from benchmarks.voice_trial import MODEL, memo
    from groot.voice.speaker.model import Model
    from groot.voice.speaker.profile import unit

    corpus = Path(".spike/libri/LibriSpeech/test-clean")
    clips = sorted((corpus / "1089").glob("*/*.flac"))
    guests = sorted((corpus / "121").glob("*/*.flac"))
    if not MODEL.exists() or len(clips) < 8 or not guests:
        pytest.skip("Local trial model or LibriSpeech unavailable")
    model = Model(MODEL)
    profile = unit(np.mean([model.embed(memo(p)) for p in clips[:5]], axis=0))

    # Act
    owner = model.judge(memo(clips[-1]), profile)
    guest = model.judge(memo(guests[0]), profile)

    # Assert
    assert accepts(*owner, recent=False)
    assert not accepts(*guest, recent=False)


def test_guided_trial_resumes_without_repeating_recorded_prompts(tmp_path: Path) -> None:
    # Arrange
    folder = tmp_path / "quiet" / "owner"
    folder.mkdir(parents=True)
    (folder / "00.pcm").write_bytes(bytes(32000))

    # Act
    sessions = list(remaining(tmp_path, hindi=True))

    # Assert
    assert [s.who for s in sessions] == [
        "learn",
        "owner",
        "guest",
        "owner",
        "guest",
        "owner",
        "guest",
    ]
    assert sessions[0].prompts[0].startswith("ग्रूट")
    assert sessions[1].indices[0] == 1
    assert len(sessions[1].indices) == 29
    assert sessions[-1].room == "loud"
    assert 29 in sessions[-1].indices


def test_short_clip_on_a_new_microphone_needs_a_clear_match() -> None:
    # Act
    decision = accepts(1, 0.39, recent=False)

    # Assert
    assert not decision


def test_recorded_trials_are_owner_only_even_with_a_permissive_umask(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "session" / "00.pcm"
    pcm = bytes(32000)

    # Act
    save_clip(path, pcm)

    # Assert
    assert path.read_bytes() == pcm
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_trial_does_not_replace_an_existing_clip(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "00.pcm"
    path.write_bytes(b"already recorded")

    # Act & Assert
    with pytest.raises(VoiceError):
        save_clip(path, bytes(32000))


def test_a_weak_match_cannot_extend_the_window_or_change_microphones() -> None:
    # Arrange
    history = History()
    history.check("apple", 2, 0.45, at=100)

    # Act
    decisions = [
        history.check("apple", 1, 0.35, at=110),
        history.check("portaudio", 1, 0.35, at=111),
        history.check("apple", 1, 0.35, at=135),
    ]

    # Assert
    assert decisions == [True, False, False]


def test_a_subsecond_voice_cannot_prime_the_trial_if_it_is_too_short() -> None:
    # Arrange
    history = History()
    history.check("apple", 0.4, 0.9, at=1)

    # Act
    accepted = history.check("apple", 1, 0.31, at=2)

    # Assert
    assert not accepted


def test_quieter_consonants_between_vowels_survive_speech_detection() -> None:
    # Arrange
    vowel = b"\x00\x20" * 6400
    consonant = b"\x90\x00" * 1920
    phrase = vowel + consonant + vowel

    # Act
    clip = speech(bytes(32000) + phrase + bytes(32000))

    # Assert
    assert clip == phrase


def test_a_damaged_model_fails_before_the_trial_collects_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    import sys

    from benchmarks import voice_trial

    model = tmp_path / "damaged.onnx"
    model.write_bytes(b"damaged")
    monkeypatch.setattr(voice_trial, "MODEL", model)
    monkeypatch.setattr(
        sys, "argv", ["trial", "record", "laptop", "--device", "Missing", "--mode", "portaudio"]
    )
    monkeypatch.setattr(voice_trial, "ROOT", tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("asked to start recording"))

    # Act & Assert
    with pytest.raises(VoiceError, match="checksum"):
        voice_trial.main()


def test_cleanup_leaves_phone_memos_and_unrelated_clips_alone(tmp_path: Path) -> None:
    # Arrange
    from benchmarks.voice_trial import recordings

    own = tmp_path / "mac-apple" / "quiet" / "learn" / "01.pcm"
    save_clip(own, bytes(32000))
    save_clip(own.with_name("memo.m4a"), bytes(60))
    save_clip(tmp_path / "other" / "folder" / "misc" / "01.pcm", bytes(60))

    # Act
    saved = recordings(tmp_path)

    # Assert
    assert saved == [own]
