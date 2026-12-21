from pathlib import Path

import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.registry import SYNTHESIZERS
from groot.voice.tts.kokoro import KokoroSynthesizer, pronunciation, sentences


def kokoro_settings(tmp_path: Path) -> Settings:
    return Settings(timezone="Asia/Kolkata", data_dir=tmp_path, voice_tts="kokoro", _env_file=None)


def test_an_answer_is_spoken_a_sentence_at_a_time() -> None:
    # Arrange
    answer = "You have two meetings. The first is at **3 pm**!  Shall I remind you?"

    # Act
    parts = sentences(answer)

    # Assert
    assert parts == ["You have two meetings.", "The first is at 3 pm!", "Shall I remind you?"]


@pytest.mark.parametrize(
    ("voice", "locale", "lang"),
    [
        ("hf_alpha", "en-IN", "en-us"),
        ("hm_omega", "hi-IN", "hi"),
        ("bf_emma", "en-GB", "en-gb"),
        ("af_heart", "en-US", "en-us"),
    ],
)
def test_words_are_pronounced_in_the_language_spoken(voice: str, locale: str, lang: str) -> None:
    # Act
    chosen = pronunciation(voice, locale)

    # Assert
    assert chosen == lang


def test_samples_become_clipped_16_bit_audio() -> None:
    # Arrange
    np = pytest.importorskip("numpy")
    from groot.voice.tts.kokoro import pcm16

    samples = np.array([0.0, 0.5, -1.0, 2.0], dtype=np.float32)

    # Act
    audio = pcm16(samples)

    # Assert
    assert np.frombuffer(audio, dtype=np.int16).tolist() == [0, 16383, -32767, 32767]


def test_kokoro_is_a_voice_engine() -> None:
    # Act
    engine = SYNTHESIZERS.get("kokoro")

    # Assert
    assert engine is KokoroSynthesizer


def test_kokoro_without_its_model_says_voice_will_download_it(tmp_path: Path) -> None:
    # Arrange
    pytest.importorskip("kokoro_onnx")
    pytest.importorskip("sounddevice")
    synthesizer = KokoroSynthesizer(kokoro_settings(tmp_path))

    # Act & Assert
    with pytest.raises(VoiceError, match="restart voice to download it"):
        synthesizer.prepare()
