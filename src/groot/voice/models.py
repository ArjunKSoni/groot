"""Which speech models the settings call for, where they live, and fetching them.

Everything is kept in the data directory's `models/` folder. Only
`groot voice-setup` downloads; the runtime never goes online for a model.
"""

import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import language

VOSK_URL = "https://alphacephei.com/vosk/models/{name}.zip"
# The small model for each language: about 40 MB, fast enough to run all the time on a Pi.
VOSK_MODELS = {
    "en-in": "vosk-model-small-en-in-0.4",
    "en": "vosk-model-small-en-us-0.15",
    "hi": "vosk-model-small-hi-0.22",
}
PIPER_VOICES = {"en": "en_US-lessac-medium", "hi": "hi_IN-pratham-medium"}
# The Whisper sizes faster-whisper downloads by name; the .en ones are English only.
WHISPER_MODELS = (
    "tiny",
    "tiny.en",
    "base",
    "base.en",
    "small",
    "small.en",
    "medium",
    "medium.en",
    "large-v3",
)


def _locale_key(settings: Settings) -> str:
    return settings.voice_locale.replace("_", "-").lower()


def vosk_model(settings: Settings) -> str:
    if settings.voice_vosk_model:
        return settings.voice_vosk_model
    key = _locale_key(settings)
    name = VOSK_MODELS.get(key) or VOSK_MODELS.get(language(key))
    if name is None:
        raise VoiceError(
            f"no small Vosk model is known for {settings.voice_locale}: set GROOT_VOICE_VOSK_MODEL "
            "to one from https://alphacephei.com/vosk/models"
        )
    return name


def vosk_model_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "vosk" / vosk_model(settings)


def piper_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    return PIPER_VOICES.get(language(settings.voice_locale), PIPER_VOICES["en"])


def piper_voice_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "piper" / f"{piper_voice(settings)}.onnx"


def whisper_dir(settings: Settings) -> Path:
    return settings.voice_models_dir / "whisper"


def setup(settings: Settings, report: Callable[[str], None]) -> None:
    """Downloads every model the voice settings name and that isn't here yet."""
    try:
        _setup(settings, report)
    except ImportError as exc:
        raise VoiceError("install the requested voice extras with uv sync before setup") from exc
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        raise VoiceError(f"could not install the voice models: {exc}") from exc


def _setup(settings: Settings, report: Callable[[str], None]) -> None:
    uses = {settings.voice_stt, settings.voice_tts, settings.voice_wake}
    if "vosk" in uses:
        _vosk(settings, report)
    if "whisper" in uses:
        _whisper(settings, report)
    if "piper" in uses:
        _piper(settings, report)


def _vosk(settings: Settings, report: Callable[[str], None]) -> None:
    target = vosk_model_path(settings)
    if target.exists():
        report(f"Vosk model {target.name} is ready.")
        return
    report(f"Downloading the Vosk model {target.name}...")
    archive = target.parent / f"{target.name}.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx2.stream(
            "GET", VOSK_URL.format(name=target.name), follow_redirects=True
        ) as reply:
            if reply.is_error:
                raise VoiceError(f"cannot download {target.name}: HTTP {reply.status_code}")
            with archive.open("wb") as out:
                for chunk in reply.iter_bytes():
                    out.write(chunk)
        with TemporaryDirectory(dir=target.parent) as folder:
            _unzip(archive, Path(folder))
            extracted = Path(folder) / target.name
            if not extracted.is_dir():
                raise VoiceError(f"{archive.name} did not contain {target.name}")
            extracted.rename(target)
    except httpx2.HTTPError as exc:
        raise VoiceError(f"cannot download {target.name}: {exc}") from exc
    finally:
        archive.unlink(missing_ok=True)
    report(f"Vosk model {target.name} is ready.")


def _unzip(archive: Path, into: Path) -> None:
    """Extracts only into `into`: a member that would land outside it is refused."""
    root = into.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            destination = (root / member.filename).resolve()
            if not destination.is_relative_to(root):
                raise VoiceError(f"{archive.name} has a file outside its folder: {member.filename}")
            if member.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source, destination.open("wb") as out:
                shutil.copyfileobj(source, out)


def _whisper(settings: Settings, report: Callable[[str], None]) -> None:
    from faster_whisper import WhisperModel

    report(f"Fetching the Whisper model {settings.voice_whisper_model}...")
    WhisperModel(
        settings.voice_whisper_model,
        device="cpu",
        compute_type="int8",
        download_root=str(whisper_dir(settings)),
    )
    report(f"Whisper model {settings.voice_whisper_model} is ready.")


def _piper(settings: Settings, report: Callable[[str], None]) -> None:
    from piper_tts.download_voices import download_voice

    target = piper_voice_path(settings)
    if target.is_file() and target.with_suffix(".onnx.json").is_file():
        report(f"Piper voice {target.stem} is ready.")
        return
    report(f"Downloading the Piper voice {target.stem}...")
    target.parent.mkdir(parents=True, exist_ok=True)
    download_voice(target.stem, target.parent)
    report(f"Piper voice {target.stem} is ready.")
