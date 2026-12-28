"""Which speech models the settings call for, where they live, and fetching them.

Everything is kept in the data directory's `models/` folder. Missing models are
downloaded when voice starts (`groot voice`, on the Mac and the Pi alike) or by
`groot voice-setup`, with progress in bytes; the engines themselves never go
online. A download is written beside its target and moved into place only when
complete, so a model that is there is whole.
"""

import fcntl
import fnmatch
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, TypeAlias

import httpx2

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import language
from groot.voice.speaker.file import SPEAKER_MODEL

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
KOKORO_SIZES = {"fp32": "326 MB", "fp16": "164 MB", "int8": "114 MB"}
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
PIPER_SUGGESTED = ("en_US-lessac-medium", "hi_IN-pratham-medium")

# Indian-language TTS models run inside isolated venvs in `<models_dir>/envs/`
# so they add zero bloat to Groot's .venv and release all memory on switch.
MAYA_REPO = "maya-research/maya2-native"
MAYA_CODEC_REPO = "kyutai/moshiko-pytorch-bf16"
MAYA_CODEC_FILE = "tokenizer-e351c8d8-checkpoint125.safetensors"
MAYA_VOICES = (
    "Ahana",
    "Vaidehi",
    "Malini",
    "Charvi",
    "Jahnavi",
    "Anirban",
    "Nakul",
    "Vasant",
    "Siddhant",
    "Satvik",
    "Abhay",
    "Nivedita",
    "Ishwari",
    "Ritvik",
    "Vrinda",
    "Sreekar",
    "Kayal",
    "Shaunak",
    "Akshat",
    "Tanushree",
)
MAYA_DEFAULT_VOICE = "Ahana"
MAYA_EXCLUDE_SUFFIXES = (".mp4", ".png", ".wav", ".md")

SVARA_REPO = "mlx-community/svara-tts-v1-8bit"
SNAC_REPO = "mlx-community/snac_24khz"
SVARA_LANGUAGES = {
    "en": "English (Indian)",
    "hi": "Hindi",
    "bn": "Bengali",
    "mr": "Marathi",
    "te": "Telugu",
    "kn": "Kannada",
    "ta": "Tamil",
    "ml": "Malayalam",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "as": "Assamese",
    "bho": "Bhojpuri",
    "mag": "Magahi",
    "mai": "Maithili",
    "hne": "Chhattisgarhi",
    "brx": "Bodo",
    "doi": "Dogri",
    "ne": "Nepali",
    "sa": "Sanskrit",
}
SVARA_VOICES = tuple(
    f"{name} ({gender})" for name in SVARA_LANGUAGES.values() for gender in ("Female", "Male")
)

VEENA_REPO = "maya-research/Veena"
VEENA_DEFAULT_VOICE = "kavya"
VEENA_VOICES = ("kavya", "agastya", "maitri", "vinaya")

INDIC_PARLER_REPO = "ai4bharat/indic-parler-tts"
INDIC_PARLER_DEFAULT_VOICES = {"en": "Mary", "hi": "Divya"}
INDIC_PARLER_VOICES = (
    "Mary",
    "Thoma",
    "Divya",
    "Rohit",
    "Aman",
    "Rani",
    "Swapna",
    "Dinesh",
    "Meera",
    "Jatin",
    "Aakash",
    "Sneha",
    "Kabir",
    "Tisha",
    "Chingkhei",
    "Thoiba",
    "Priya",
    "Tarun",
    "Gauri",
    "Nisha",
    "Raghav",
    "Kavya",
    "Ravi",
    "Vikas",
    "Riya",
)
TOKENIZER_FILES = (
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "spiece.model",
    "tokenizer.model",
)
MLX_ENGINES = frozenset({"maya", "svara", "veena"})
MLX_RECOGNIZERS = {
    "mlx_whisper": "mlx-community/whisper-large-v3-turbo-asr-fp16",
    "vaani": "sorika-labs/vaani-1-asr",
    "qwen3_asr": "mlx-community/Qwen3-ASR-0.6B-8bit",
}
MLX_STT_LABELS = {
    "mlx_whisper": "Whisper Large V3 Turbo (MLX)",
    "vaani": "Vaani-1 (Indian English & Hindi, MLX)",
    "qwen3_asr": "Qwen3 ASR 0.6B (8-bit MLX)",
}
MLX_PACKAGES = ("mlx-audio>=0.6.12,<0.7",)
INDIC_PARLER_PACKAGES = (
    "parler-tts @ git+https://github.com/huggingface/parler-tts@d108732cd57788ec86bc857d99a6cabd66663d68",
    # The audio codec still uses torch.jit.script and needs matching torchaudio.
    "torch==2.8.0",
    "torchaudio==2.8.0",
)
# Human-readable labels and approximate download sizes for Settings.
TTS_LABELS = {
    "say": "macOS Say (Built-in)",
    "kokoro": "Kokoro-82M (Fast, natural)",
    "maya": "Maya 2 Native (Hinglish, 2.5B)",
    "svara": "Svara-TTS v1 (19 langs, 8-bit)",
    "veena": "Veena (Hindi & English, 3B)",
    "indic_parler": "Indic Parler-TTS (21 langs, gated)",
    "piper": "Piper (Lightweight)",
    "espeak": "eSpeak NG (Minimal)",
}
TTS_APPROX_SIZE = {
    "maya": "~5.4 GB",
    "svara": "~3.6 GB",
    "veena": "~7.6 GB",
    "indic_parler": "~3.8 GB (requires HF_TOKEN)",
    "piper": "~60 MB",
}
# CTranslate2 models for faster-whisper on CPU. The .en variants are English only.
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
    "large-v3-turbo",
)
WHISPER_REPO = "Systran/faster-whisper-{name}"
WHISPER_TURBO_REPO = "dropbox-dash/faster-whisper-large-v3-turbo"
HF_TREE = "https://huggingface.co/api/models/{repo}/tree/main"
HF_TREE_RECURSIVE = "https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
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


Report: TypeAlias = Callable[[Progress], None]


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


def hf_cache_dir(settings: Settings) -> Path:
    return settings.voice_models_dir / "hf" / "hub"


def hf_repo_dir(settings: Settings, repo: str) -> Path:
    return hf_cache_dir(settings) / f"models--{repo.replace('/', '--')}"


def hf_snapshot_dir(settings: Settings, repo: str) -> Path:
    return hf_repo_dir(settings, repo) / "snapshots" / "main"


def _hf_ready(settings: Settings, repo: str, marker: str) -> bool:
    return (hf_snapshot_dir(settings, repo) / marker).is_file() and (
        hf_repo_dir(settings, repo) / "refs" / "main"
    ).is_file()


def mlx_supported() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def mlx_python(settings: Settings) -> Path:
    return settings.voice_models_dir / "envs" / "mlx" / "bin" / "python"


def indic_parler_python(settings: Settings) -> Path:
    return settings.voice_models_dir / "envs" / "indic_parler" / "bin" / "python"


def maya_voice(settings: Settings) -> str:
    return settings.voice_tts_voice or MAYA_DEFAULT_VOICE


def svara_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    name = SVARA_LANGUAGES.get(language(settings.voice_locale), SVARA_LANGUAGES["en"])
    return f"{name} (Female)"


def veena_voice(settings: Settings) -> str:
    return (settings.voice_tts_voice or VEENA_DEFAULT_VOICE).lower()


def indic_parler_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    return INDIC_PARLER_DEFAULT_VOICES.get(
        language(settings.voice_locale), INDIC_PARLER_DEFAULT_VOICES["en"]
    )


def tts_model_ready(settings: Settings, engine: str) -> bool:
    """Whether `engine` is already downloaded and ready on disk (never downloads)."""
    match engine:
        case "say" | "espeak":
            return True
        case "piper":
            path = piper_voice_path(settings)
            return path.is_file() and path.with_suffix(".onnx.json").is_file()
        case "kokoro":
            return kokoro_model_path(settings).is_file() and kokoro_voices_path(settings).is_file()
        case "maya":
            return (
                mlx_python(settings).is_file()
                and _hf_ready(settings, MAYA_REPO, "model.safetensors.index.json")
                and _hf_ready(settings, MAYA_CODEC_REPO, MAYA_CODEC_FILE)
            )
        case "svara":
            return (
                mlx_python(settings).is_file()
                and _hf_ready(settings, SVARA_REPO, "model.safetensors")
                and _hf_ready(settings, SNAC_REPO, "model.safetensors")
            )
        case "veena":
            return (
                mlx_python(settings).is_file()
                and _hf_ready(settings, VEENA_REPO, "model.safetensors.index.json")
                and _hf_ready(settings, SNAC_REPO, "model.safetensors")
            )
        case "indic_parler":
            if not indic_parler_python(settings).is_file() or not _hf_ready(
                settings, INDIC_PARLER_REPO, "model.safetensors"
            ):
                return False
            try:
                repo = _indic_description_repo(hf_snapshot_dir(settings, INDIC_PARLER_REPO))
            except (OSError, VoiceError):
                return False
            return _hf_ready(settings, repo, "tokenizer.json")
        case _:
            return False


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
    """Downloads only the models the current voice settings name that aren't here yet."""
    uses = {settings.voice_stt, settings.voice_tts, settings.voice_wake}
    mlx_stt = settings.voice_stt in MLX_RECOGNIZERS
    needs_mlx = mlx_stt or settings.voice_tts in MLX_ENGINES
    if needs_mlx and not mlx_supported():
        raise VoiceError("MLX speech engines need an Apple Silicon Mac")
    if not needs_mlx and uses.isdisjoint({"vosk", "whisper", "piper", "kokoro", "indic_parler"}):
        return
    try:
        with _setup_lock(settings.voice_models_dir), _client(http) as client:
            if needs_mlx:
                _ensure_venv(
                    settings, "mlx", "3.13", MLX_PACKAGES, "the MLX speech runtime", report
                )
            if mlx_stt:
                _hf_download_repo(
                    settings,
                    client,
                    MLX_RECOGNIZERS[settings.voice_stt],
                    MLX_STT_LABELS[settings.voice_stt],
                    report,
                    marker="model.safetensors",
                    include=("*.json", "merges.txt", "model.safetensors"),
                )
            if "vosk" in uses:
                _vosk(settings, report, client)
            if "whisper" in uses:
                _whisper(settings, report, client)
            if "piper" in uses:
                _piper(settings, report, client)
            if "kokoro" in uses:
                _kokoro(settings, report, client)
            if settings.voice_tts == "maya":
                _maya(settings, report, client)
            elif settings.voice_tts == "svara":
                _svara(settings, report, client)
            elif settings.voice_tts == "veena":
                _veena(settings, report, client)
            elif settings.voice_tts == "indic_parler":
                _indic_parler(settings, report, client)
    except ImportError as exc:
        raise VoiceError("install the requested voice extras with uv sync before setup") from exc
    except httpx2.HTTPError as exc:
        raise VoiceError(f"could not download the voice models: {exc}") from exc
    except (OSError, zipfile.BadZipFile) as exc:
        raise VoiceError(f"could not install the voice models: {exc}") from exc


@contextmanager
def _setup_lock(models_dir: Path) -> Iterator[None]:
    # Keep voice startup and voice-setup from clearing each other's staging folders.
    models_dir.mkdir(parents=True, exist_ok=True)
    with (models_dir / ".setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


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
        if name in ("large-v3-turbo", "turbo"):
            repo = WHISPER_TURBO_REPO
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


def _hf_token() -> str | None:
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if token:
        return token.strip()
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    hf_home = Path(os.environ.get("HF_HOME", cache / "huggingface"))
    token_file = Path(os.environ.get("HF_TOKEN_PATH", hf_home / "token"))
    if token_file.is_file():
        saved = token_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    return None


def _hf_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def _find_uv() -> str:
    found = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    if Path(found).is_file():
        return found
    raise VoiceError("uv is needed to install this voice runtime: install it from astral.sh/uv")


def _run_uv(command: list[str], env: dict[str, str], label: str) -> None:
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        start_new_session=True,
    ) as process:
        try:
            _, stderr = process.communicate()
        except BaseException:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            raise
    if process.returncode != 0:
        raise VoiceError(f"could not install {label}: {stderr.strip()[:200]}")


def _ensure_venv(
    settings: Settings,
    env_name: str,
    python_version: str,
    packages: tuple[str, ...],
    label: str,
    report: Report,
) -> Path:
    env_dir = settings.voice_models_dir / "envs" / env_name
    python = env_dir / "bin" / "python"
    if python.is_file():
        return python
    uv = _find_uv()
    report(Progress(label, 0, 0))
    env = {
        **{key: value for key, value in os.environ.items() if not key.startswith("GROOT_")},
        "UV_CACHE_DIR": str(settings.voice_models_dir / "uv-cache"),
        "UV_PYTHON_INSTALL_DIR": str(settings.voice_models_dir / "python"),
    }
    with _staging(env_dir.parent) as folder:
        staged = folder / env_name
        _run_uv(
            [uv, "venv", "--quiet", "--relocatable", "--python", python_version, str(staged)],
            env,
            label,
        )
        _run_uv(
            [
                uv,
                "pip",
                "install",
                "--quiet",
                "--python",
                str(staged / "bin" / "python"),
                *packages,
            ],
            env,
            label,
        )
        staged.rename(env_dir)
    report(Progress(label, ready=True))
    return python


def _hf_download_repo(
    settings: Settings,
    http: httpx2.Client,
    repo: str,
    label: str,
    report: Report,
    *,
    marker: str,
    include: tuple[str, ...] | None = None,
    exclude_suffixes: tuple[str, ...] = (),
    only_files: tuple[str, ...] | None = None,
    recursive: bool = False,
    token: str | None = None,
) -> Path:
    snapshot = hf_snapshot_dir(settings, repo)
    refs = hf_repo_dir(settings, repo) / "refs"
    if (snapshot / marker).is_file():
        # A previous startup may have stopped between publishing the snapshot and its ref.
        refs.mkdir(parents=True, exist_ok=True)
        if not (refs / "main").is_file():
            (refs / "main").write_text("main", encoding="utf-8")
        report(Progress(label, ready=True))
        return snapshot

    headers = _hf_headers(token)
    if only_files is not None:
        files = [_File(HF_FILE.format(repo=repo, path=name), name) for name in only_files]
    else:
        tree_url = (HF_TREE_RECURSIVE if recursive else HF_TREE).format(repo=repo)
        reply = http.get(tree_url, headers=headers)
        if reply.status_code in (401, 403):
            raise VoiceError(
                f"{repo} requires Hugging Face access: accept its terms at "
                f"https://huggingface.co/{repo} and set HF_TOKEN or run `hf auth login`"
            )
        if reply.is_error:
            raise VoiceError(f"cannot find {repo}: HTTP {reply.status_code}")
        files = []
        for entry in reply.json():
            if entry.get("type") != "file":
                continue
            path = str(entry["path"])
            if include is not None and not any(fnmatch.fnmatch(path, pat) for pat in include):
                continue
            if exclude_suffixes and path.endswith(exclude_suffixes):
                continue
            size = (entry.get("lfs") or {}).get("size") or entry.get("size")
            files.append(_File(HF_FILE.format(repo=repo, path=path), path, size))
    if not any(f.name == marker for f in files):
        raise VoiceError(f"{repo} is missing expected file {marker}")

    with _staging(snapshot.parent) as folder:
        staged = folder / "main"
        staged.mkdir(parents=True, exist_ok=True)
        _download(http, files, staged, label, report, headers=headers)
        if snapshot.exists():
            shutil.rmtree(snapshot)
        staged.rename(snapshot)
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "main").write_text("main", encoding="utf-8")
    report(Progress(label, ready=True))
    return snapshot


def _maya(settings: Settings, report: Report, http: httpx2.Client) -> None:
    _hf_download_repo(
        settings,
        http,
        MAYA_CODEC_REPO,
        "the Mimi audio codec",
        report,
        marker=MAYA_CODEC_FILE,
        only_files=(MAYA_CODEC_FILE,),
    )
    _hf_download_repo(
        settings,
        http,
        MAYA_REPO,
        "the Maya 2 Native voice model",
        report,
        marker="model.safetensors.index.json",
        exclude_suffixes=MAYA_EXCLUDE_SUFFIXES,
        recursive=True,
    )


def _svara(settings: Settings, report: Report, http: httpx2.Client) -> None:
    _hf_download_repo(
        settings,
        http,
        SNAC_REPO,
        "the SNAC audio codec",
        report,
        marker="model.safetensors",
        only_files=("config.json", "model.safetensors"),
    )
    _hf_download_repo(
        settings,
        http,
        SVARA_REPO,
        "the Svara-TTS v1 voice model",
        report,
        marker="model.safetensors",
        exclude_suffixes=(".md",),
    )


def _veena(settings: Settings, report: Report, http: httpx2.Client) -> None:
    _hf_download_repo(
        settings,
        http,
        SNAC_REPO,
        "the SNAC audio codec",
        report,
        marker="model.safetensors",
        only_files=("config.json", "model.safetensors"),
    )
    _hf_download_repo(
        settings,
        http,
        VEENA_REPO,
        "the Veena voice model",
        report,
        marker="model.safetensors.index.json",
        exclude_suffixes=(".md",),
    )


def _indic_parler(settings: Settings, report: Report, http: httpx2.Client) -> None:
    snapshot = _hf_download_repo(
        settings,
        http,
        INDIC_PARLER_REPO,
        "the Indic Parler-TTS voice model",
        report,
        marker="model.safetensors",
        include=("*.json", "*.model", "model.safetensors"),
        token=_hf_token(),
    )
    encoder_repo = _indic_description_repo(snapshot)
    _hf_download_repo(
        settings,
        http,
        encoder_repo,
        f"the tokenizer for {encoder_repo}",
        report,
        marker="tokenizer.json",
        include=TOKENIZER_FILES,
    )
    _ensure_venv(
        settings,
        "indic_parler",
        "3.12",
        INDIC_PARLER_PACKAGES,
        "the Indic Parler-TTS runtime",
        report,
    )


def _indic_description_repo(snapshot: Path) -> str:
    try:
        config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
        repo = config["text_encoder"]["_name_or_path"]
    except (UnicodeError, ValueError, TypeError, KeyError) as exc:
        raise VoiceError(
            "Indic Parler-TTS has no readable description tokenizer configuration"
        ) from exc
    if not isinstance(repo, str) or not re.fullmatch(r"[\w-]+(?:/[\w.-]+)?", repo):
        raise VoiceError("Indic Parler-TTS has an invalid description tokenizer repository")
    if any(part in {".", ".."} for part in repo.split("/")):
        raise VoiceError("Indic Parler-TTS has an invalid description tokenizer repository")
    return repo


@contextmanager
def _staging(parent: Path) -> Iterator[Path]:
    """A hidden folder beside the models to download into. Its files move into
    place only once all of them arrived; whatever is left is deleted."""
    parent.mkdir(parents=True, exist_ok=True)
    # Remove staging folders abandoned if a previous download was killed.
    for leftover in parent.glob(".download-*"):
        if leftover.is_dir():
            shutil.rmtree(leftover, ignore_errors=True)
    with TemporaryDirectory(dir=parent, prefix=".download-") as folder:
        yield Path(folder)


def _download(
    http: httpx2.Client,
    files: list[_File],
    folder: Path,
    label: str,
    report: Report,
    *,
    headers: dict[str, str] | None = None,
) -> None:
    """Fetches `files` into `folder`, reporting bytes across all of them."""
    sizes = [
        file.size if file.size is not None else _size(http, file.url, headers=headers)
        for file in files
    ]
    total = sum(sizes)
    done = 0
    last = 0.0
    report(Progress(label, 0, total))
    for file, size in zip(files, sizes, strict=True):
        destination = (folder / file.name).resolve()
        if not destination.is_relative_to(folder.resolve()):
            raise VoiceError(f"cannot download {label}: file outside the model directory")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with http.stream("GET", file.url, headers=headers or {}) as reply:
            if reply.status_code in (401, 403):
                raise VoiceError(
                    f"access denied downloading {label}: accept its terms on Hugging Face "
                    "and set HF_TOKEN or run `hf auth login`"
                )
            if not reply.is_success:
                raise VoiceError(f"cannot download {label}: HTTP {reply.status_code}")
            with destination.open("wb") as out:
                for chunk in reply.iter_bytes(CHUNK_BYTES):
                    out.write(chunk)
                    done += len(chunk)
                    if time.monotonic() - last >= REPORT_SECONDS:
                        last = time.monotonic()
                        report(Progress(label, done, max(total, done)))
            if size and destination.stat().st_size != size:
                raise VoiceError(f"cannot download {label}: incomplete file {destination.name}")
    report(Progress(label, done, max(total, done)))


def _size(http: httpx2.Client, url: str, *, headers: dict[str, str] | None = None) -> int:
    """A file's size before downloading it; 0 when the server doesn't say."""
    reply = http.head(url, headers=headers or {})
    if reply.status_code in (401, 403):
        raise VoiceError(
            "access denied downloading model: accept its terms on Hugging Face "
            "and set HF_TOKEN or run `hf auth login`"
        )
    if reply.is_error:
        raise VoiceError(f"cannot download {url}: HTTP {reply.status_code}")
    return int(reply.headers.get("x-linked-size") or reply.headers.get("content-length") or 0)


SPEAKER_SHA = "ca85cd592e06d92d5910bece4f02e92bb5be23f20cc73d6b6b6c29c146c7bf30"
SPEAKER_RELEASE = "https://github.com/rajtoshranjan/groot/releases/download/voice-id-v1/"


def speaker_path(settings: Settings) -> Path:
    return settings.voice_models_dir / f"{SPEAKER_MODEL}.onnx"


def speaker_bytes(path: Path) -> bytes:
    import hashlib

    try:
        if path.is_symlink() or not path.is_file():
            raise VoiceError("Voice ID needs a local model file. Run groot voice-id learn.")
        data = path.read_bytes()
    except OSError:
        raise VoiceError("Voice ID model missing. Run groot voice-id learn.") from None
    if hashlib.sha256(data).hexdigest() != SPEAKER_SHA:
        raise VoiceError("Voice ID model checksum mismatch. Run groot voice-id learn.")
    return data


def setup_speaker(settings: Settings, report: Report, *, http: httpx2.Client | None = None) -> None:
    """Installs or repairs the model, only when the user learns or turns Voice ID on."""
    target = speaker_path(settings)
    try:
        with _setup_lock(target.parent):
            if target.exists():
                with suppress(VoiceError):
                    speaker_bytes(target)
                    return
            with _staging(target.parent) as folder:
                candidate = folder / target.name
                # A local release bundle also works before publication and offline.
                from groot.config import REPO_ROOT

                local = REPO_ROOT / ".spike" / "voice-id-release" / target.name
                if local.is_file():
                    candidate.write_bytes(speaker_bytes(local))
                else:
                    with _client(http) as client:
                        _download(
                            client,
                            [_File(SPEAKER_RELEASE + target.name, target.name, 19365639)],
                            folder,
                            "Voice ID",
                            report,
                        )
                    speaker_bytes(candidate)
                candidate.replace(target)
    except (OSError, httpx2.HTTPError):
        raise VoiceError("Could not install Voice ID. Retry groot voice-id learn.") from None
