"""Which speech models the settings call for, where they live, and fetching them.

Everything is kept in the data directory's `models/` folder. Missing models are
downloaded when voice starts (`groot voice`, on the Mac and the Pi alike) or by
`groot voice-setup`, with progress in bytes; the engines themselves never go
online. A download is written beside its target and moved into place only when
complete, so a model that is there is whole.
"""

import fnmatch
import shutil
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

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
# Kokoro-82M (Apache-2.0) as kokoro-onnx publishes it: one model in three
# precisions, and one file holding every voice.
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/{file}"
KOKORO_MODELS = {
    "fp32": "kokoro-v1.0.onnx",  # 326 MB: the best sound
    "fp16": "kokoro-v1.0.fp16.onnx",  # 164 MB
    "int8": "kokoro-v1.0.int8.onnx",  # 114 MB: the smallest
}
KOKORO_VOICES_FILE = "voices-v1.0.bin"
# The default voice per language: the best graded in Kokoro's VOICES.md.
KOKORO_VOICES = {"en": "af_heart", "hi": "hf_alpha"}
# Offered in Settings, best first; any other Kokoro voice name works too.
KOKORO_SUGGESTED = (
    "af_heart",
    "af_bella",
    "af_nicole",
    "bf_emma",
    "am_michael",
    "am_fenrir",
    "am_puck",
    "bm_george",
    "hf_alpha",
    "hf_beta",
    "hm_omega",
    "hm_psi",
)
# The Whisper sizes Groot offers; the .en ones are English only. Each is the
# CTranslate2 conversion faster-whisper itself uses, at Systran/faster-whisper-<size>.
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
WHISPER_REPO = "Systran/faster-whisper-{name}"
HF_TREE = "https://huggingface.co/api/models/{repo}/tree/main"
HF_FILE = "https://huggingface.co/{repo}/resolve/main/{path}"
# The files faster-whisper loads; the rest of each repository is not needed.
WHISPER_FILES = (
    "config.json",
    "preprocessor_config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.*",
)
# The settings that decide which models are needed.
MODEL_SETTINGS = frozenset(
    {
        "voice_stt",
        "voice_tts",
        "voice_tts_voice",
        "voice_wake",
        "voice_whisper_model",
        "voice_vosk_model",
        "voice_kokoro_model",
        "voice_locale",
    }
)
# Report a download at most this often, and always when it finishes.
REPORT_SECONDS = 0.25
CHUNK_BYTES = 1 << 16


@dataclass(frozen=True)
class Progress:
    """Where one model's setup stands."""

    model: str  # what is being set up, as a person would say it
    done: int = 0  # bytes downloaded so far
    total: int = 0  # bytes in all; 0 when not known
    ready: bool = False

    @property
    def percent(self) -> int | None:
        if self.ready:
            return 100
        return min(99, self.done * 100 // self.total) if self.total else None

    def describe(self) -> str:
        if self.ready:
            return f"{self.model[:1].upper()}{self.model[1:]} is ready."
        if not self.total:
            return f"Downloading {self.model}: {_megabytes(self.done)}…"
        return (
            f"Downloading {self.model}: {_megabytes(self.done)} of "
            f"{_megabytes(self.total)} ({self.percent}%)…"
        )

    def event(self) -> dict[str, Any]:
        """As the voice runtime sends it to a client."""
        return {
            "event": "setup",
            "model": self.model,
            "done": self.done,
            "total": self.total,
            "percent": self.percent,
            "ready": self.ready,
            "message": self.describe(),
        }


type Report = Callable[[Progress], None]


@dataclass(frozen=True)
class _File:
    url: str
    name: str  # where it goes, inside the folder being filled
    size: int | None = None


def _megabytes(count: int) -> str:
    return f"{count / 1_000_000:.0f} MB" if count >= 1_000_000 else f"{count / 1000:.0f} KB"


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


def kokoro_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    return KOKORO_VOICES.get(language(settings.voice_locale), KOKORO_VOICES["en"])


def kokoro_model_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "kokoro" / KOKORO_MODELS[settings.voice_kokoro_model]


def kokoro_voices_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "kokoro" / KOKORO_VOICES_FILE


def whisper_dir(settings: Settings) -> Path:
    return settings.voice_models_dir / "whisper"


def whisper_model_path(settings: Settings) -> Path:
    """The folder holding one Whisper model's files, loaded straight from disk."""
    return whisper_dir(settings) / settings.voice_whisper_model.replace("/", "--")


def whisper_ready(settings: Settings) -> bool:
    if (whisper_model_path(settings) / "model.bin").is_file():
        return True
    # Before Groot downloaded models itself, faster-whisper kept them in a
    # Hugging Face cache under the same folder: those still count.
    try:
        from faster_whisper.utils import download_model

        download_model(
            settings.voice_whisper_model,
            cache_dir=str(whisper_dir(settings)),
            local_files_only=True,
        )
    except (ImportError, OSError, ValueError, RuntimeError):
        return False
    return True


def setup(settings: Settings, report: Report, *, http: httpx2.Client | None = None) -> None:
    """Downloads every model the voice settings name that isn't here yet."""
    uses = {settings.voice_stt, settings.voice_tts, settings.voice_wake}
    try:
        with _client(http) as client:
            if "vosk" in uses:
                _vosk(settings, report, client)
            if "whisper" in uses:
                _whisper(settings, report, client)
            if "piper" in uses:
                _piper(settings, report, client)
            if "kokoro" in uses:
                _kokoro(settings, report, client)
    except ImportError as exc:
        raise VoiceError("install the requested voice extras with uv sync before setup") from exc
    except httpx2.HTTPError as exc:
        raise VoiceError(f"could not download the voice models: {exc}") from exc
    except (OSError, zipfile.BadZipFile) as exc:
        raise VoiceError(f"could not install the voice models: {exc}") from exc


@contextmanager
def _client(http: httpx2.Client | None) -> Iterator[httpx2.Client]:
    if http is not None:
        yield http
        return
    with httpx2.Client(follow_redirects=True, timeout=httpx2.Timeout(30.0)) as client:
        yield client


def _vosk(settings: Settings, report: Report, http: httpx2.Client) -> None:
    target = vosk_model_path(settings)
    label = f"the Vosk model {target.name}"
    if not target.exists():
        archive = _File(VOSK_URL.format(name=target.name), f"{target.name}.zip")
        with _staging(target.parent) as folder:
            _download(http, [archive], folder, label, report)
            _unzip(folder / archive.name, folder)
            extracted = folder / target.name
            if not extracted.is_dir():
                raise VoiceError(f"{archive.name} did not contain {target.name}")
            extracted.rename(target)
    report(Progress(label, ready=True))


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


def _whisper(settings: Settings, report: Report, http: httpx2.Client) -> None:
    name = settings.voice_whisper_model
    label = f"the Whisper model {name}"
    if not whisper_ready(settings):
        repo = name if "/" in name else WHISPER_REPO.format(name=name)
        files = _whisper_files(http, repo)
        with _staging(whisper_dir(settings)) as folder:
            model = folder / "model"
            model.mkdir()
            _download(http, files, model, label, report)
            model.rename(whisper_model_path(settings))
    report(Progress(label, ready=True))


def _whisper_files(http: httpx2.Client, repo: str) -> list[_File]:
    reply = http.get(HF_TREE.format(repo=repo))
    if reply.is_error:
        raise VoiceError(f"cannot find the Whisper model {repo}: HTTP {reply.status_code}")
    files = [
        _File(
            HF_FILE.format(repo=repo, path=entry["path"]),
            entry["path"],
            (entry.get("lfs") or {}).get("size") or entry.get("size"),
        )
        for entry in reply.json()
        if entry.get("type") == "file"
        and any(fnmatch.fnmatch(entry["path"], pattern) for pattern in WHISPER_FILES)
    ]
    if not any(f.name == "model.bin" for f in files):
        raise VoiceError(f"{repo} has no model.bin: is it a faster-whisper model?")
    return files


def _piper(settings: Settings, report: Report, http: httpx2.Client) -> None:
    target = piper_voice_path(settings)
    label = f"the Piper voice {target.stem}"
    config = target.with_suffix(".onnx.json")
    if not (target.is_file() and config.is_file()):
        from piper_tts.download_voices import URL_FORMAT, VOICE_PATTERN

        parts = VOICE_PATTERN.match(target.stem)
        if parts is None:
            raise VoiceError(f"{target.stem} is not a Piper voice name, like en_US-lessac-medium")
        fields = parts.groupdict()
        fields["lang_code"] = f"{fields['lang_family']}_{fields['lang_region']}"
        files = [
            _File(URL_FORMAT.format(**fields, extension=extension), target.stem + extension)
            for extension in (".onnx", ".onnx.json")
        ]
        with _staging(target.parent) as folder:
            _download(http, files, folder, label, report)
            for file in files:
                (folder / file.name).replace(target.parent / file.name)
    report(Progress(label, ready=True))


def _kokoro(settings: Settings, report: Report, http: httpx2.Client) -> None:
    label = f"the Kokoro voice model ({settings.voice_kokoro_model})"
    missing = [
        path
        for path in (kokoro_model_path(settings), kokoro_voices_path(settings))
        if not path.is_file()
    ]
    if missing:
        files = [_File(KOKORO_URL.format(file=path.name), path.name) for path in missing]
        with _staging(missing[0].parent) as folder:
            _download(http, files, folder, label, report)
            for path in missing:
                (folder / path.name).replace(path)
    report(Progress(label, ready=True))


@contextmanager
def _staging(parent: Path) -> Iterator[Path]:
    """A hidden folder beside the models to download into. Its files move into
    place only once all of them arrived; whatever is left is deleted."""
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent, prefix=".download-") as folder:
        yield Path(folder)


def _download(
    http: httpx2.Client, files: list[_File], folder: Path, label: str, report: Report
) -> None:
    """Fetches `files` into `folder`, reporting bytes across all of them."""
    sizes = [file.size if file.size is not None else _size(http, file.url) for file in files]
    total = sum(sizes)
    done = 0
    last = 0.0
    report(Progress(label, 0, total))
    for file in files:
        with http.stream("GET", file.url) as reply:
            if reply.is_error:
                raise VoiceError(f"cannot download {label}: HTTP {reply.status_code}")
            with (folder / file.name).open("wb") as out:
                for chunk in reply.iter_bytes(CHUNK_BYTES):
                    out.write(chunk)
                    done += len(chunk)
                    if time.monotonic() - last >= REPORT_SECONDS:
                        last = time.monotonic()
                        report(Progress(label, done, max(total, done)))
    report(Progress(label, done, max(total, done)))


def _size(http: httpx2.Client, url: str) -> int:
    """A file's size before downloading it; 0 when the server doesn't say."""
    reply = http.head(url)
    if reply.is_error:
        raise VoiceError(f"cannot download {url}: HTTP {reply.status_code}")
    return int(reply.headers.get("x-linked-size") or reply.headers.get("content-length") or 0)
