import io
import zipfile
from pathlib import Path
from typing import Any

import httpx2
import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.link import log_emitter
from groot.voice.models import (
    Progress,
    kokoro_model_path,
    kokoro_voices_path,
    piper_voice_path,
    setup,
    vosk_model_path,
    whisper_model_path,
)

WHISPER_TREE: list[dict[str, Any]] = [
    {"type": "file", "path": "config.json", "size": 10},
    {"type": "file", "path": "model.bin", "size": 30, "lfs": {"size": 3000}},
    {"type": "file", "path": "tokenizer.json", "size": 20},
    {"type": "file", "path": "vocabulary.txt", "size": 5},
    {"type": "file", "path": "README.md", "size": 99},
    {"type": "directory", "path": "extra"},
]


def voice_settings(tmp_path: Path, **values: Any) -> Settings:
    return Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None, **values)


def server(
    files: dict[str, bytes], requested: list[str], tree: list[dict[str, Any]] = WHISPER_TREE
) -> httpx2.Client:
    """A fake model host: the Hugging Face tree listing, then plain files by path."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        requested.append(f"{request.method} {request.url.path}")
        if request.url.path.startswith("/api/models/"):
            return httpx2.Response(200, json=tree)
        name = request.url.path.rsplit("/", 1)[-1]
        if name not in files:
            return httpx2.Response(404)
        body = files[name]
        headers = {"content-length": str(len(body))}
        return httpx2.Response(
            200, headers=headers, content=b"" if request.method == "HEAD" else body
        )

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def whisper_files() -> dict[str, bytes]:
    return {
        "config.json": b"c" * 10,
        "model.bin": b"m" * 3000,
        "tokenizer.json": b"t" * 20,
        "vocabulary.txt": b"v" * 5,
    }


def test_a_missing_whisper_model_is_downloaded_with_progress(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="whisper", voice_tts="say", voice_wake="phrase")
    reports: list[Progress] = []
    requested: list[str] = []

    # Act
    setup(settings, reports.append, http=server(whisper_files(), requested))

    # Assert
    folder = whisper_model_path(settings)
    assert sorted(p.name for p in folder.iterdir()) == [
        "config.json",
        "model.bin",
        "tokenizer.json",
        "vocabulary.txt",
    ]
    assert (folder / "model.bin").stat().st_size == 3000
    assert "GET /Systran/faster-whisper-base/resolve/main/README.md" not in requested
    assert reports[0] == Progress("the Whisper model base", 0, 3035)
    assert reports[-2].done == reports[-2].total == 3035
    assert reports[-1] == Progress("the Whisper model base", ready=True)
    assert [p.name for p in folder.parent.iterdir()] == ["base"]


def test_cpu_turbo_uses_the_converted_model_repository(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(
        tmp_path,
        voice_stt="whisper",
        voice_whisper_model="large-v3-turbo",
        voice_wake="phrase",
        voice_tts="say",
    )
    requested: list[str] = []

    # Act
    setup(settings, lambda _: None, http=server(whisper_files(), requested))

    # Assert
    assert "GET /dropbox-dash/faster-whisper-large-v3-turbo/resolve/main/model.bin" in requested


@pytest.mark.parametrize("engine", ["mlx_whisper", "vaani", "qwen3_asr"])
def test_mlx_speech_setup_downloads_only_the_selected_recognizer(
    engine: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    from groot.voice.models import MLX_RECOGNIZERS, hf_snapshot_dir, mlx_python

    settings = voice_settings(tmp_path, voice_stt=engine, voice_wake="apple", voice_tts="say")
    monkeypatch.setattr("groot.voice.models.mlx_supported", lambda: True)
    python = mlx_python(settings)
    python.parent.mkdir(parents=True)
    python.touch()
    files = {"config.json": b"{}", "merges.txt": b"a b", "model.safetensors": b"weights"}
    tree = [{"type": "file", "path": name, "size": len(body)} for name, body in files.items()]
    tree.append({"type": "file", "path": "example.py", "size": 42})
    requested: list[str] = []
    repo = MLX_RECOGNIZERS[engine]

    # Act
    setup(settings, lambda _: None, http=server(files, requested, tree))

    # Assert
    assert all(repo in url for url in requested)
    assert {p.name for p in hf_snapshot_dir(settings, repo).iterdir()} == files.keys()


def test_a_model_already_here_is_not_downloaded_again(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="whisper", voice_tts="say", voice_wake="phrase")
    whisper_model_path(settings).mkdir(parents=True)
    (whisper_model_path(settings) / "model.bin").write_bytes(b"m")
    reports: list[Progress] = []
    requested: list[str] = []

    # Act
    setup(settings, reports.append, http=server({}, requested))

    # Assert
    assert requested == []
    assert reports == [Progress("the Whisper model base", ready=True)]


def test_a_failed_download_leaves_no_model_behind(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="whisper", voice_tts="say", voice_wake="phrase")
    files = whisper_files()
    del files["vocabulary.txt"]

    # Act & Assert
    with pytest.raises(VoiceError, match="HTTP 404"):
        setup(settings, lambda _: None, http=server(files, []))
    assert list(whisper_model_path(settings).parent.iterdir()) == []


def test_a_piper_voice_arrives_as_its_model_and_config(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="apple", voice_tts="piper", voice_wake="phrase")
    files = {
        "en_US-lessac-medium.onnx": b"o" * 400,
        "en_US-lessac-medium.onnx.json": b"{}",
    }
    reports: list[Progress] = []

    # Act
    setup(settings, reports.append, http=server(files, []))

    # Assert
    target = piper_voice_path(settings)
    assert target.read_bytes() == b"o" * 400
    assert target.with_suffix(".onnx.json").read_bytes() == b"{}"
    assert sorted(p.name for p in target.parent.iterdir()) == sorted(files)
    assert reports[0].total == 402
    assert reports[-1].ready


def test_kokoro_downloads_its_model_and_voices(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(
        tmp_path,
        voice_stt="apple",
        voice_tts="kokoro",
        voice_wake="phrase",
        voice_kokoro_model="int8",
    )
    files = {"kokoro-v1.0.int8.onnx": b"k" * 500, "voices-v1.0.bin": b"v" * 50}
    reports: list[Progress] = []

    # Act
    setup(settings, reports.append, http=server(files, []))

    # Assert
    assert kokoro_model_path(settings).read_bytes() == b"k" * 500
    assert kokoro_voices_path(settings).read_bytes() == b"v" * 50
    assert sorted(p.name for p in kokoro_model_path(settings).parent.iterdir()) == sorted(files)
    assert reports[0] == Progress("the Kokoro voice model (int8)", 0, 550)
    assert reports[-1].ready


def test_a_new_kokoro_precision_fetches_only_the_model(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(
        tmp_path,
        voice_stt="apple",
        voice_tts="kokoro",
        voice_wake="phrase",
        voice_kokoro_model="fp16",
    )
    kokoro_voices_path(settings).parent.mkdir(parents=True)
    kokoro_voices_path(settings).write_bytes(b"v")
    requested: list[str] = []

    # Act
    setup(settings, lambda _: None, http=server({"kokoro-v1.0.fp16.onnx": b"k"}, requested))

    # Assert
    assert [line.rsplit("/", 1)[-1] for line in requested] == [
        "kokoro-v1.0.fp16.onnx",
        "kokoro-v1.0.fp16.onnx",
    ]
    assert kokoro_model_path(settings).is_file()


def test_a_vosk_model_is_unpacked_into_place(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="vosk", voice_tts="say", voice_wake="phrase")
    name = vosk_model_path(settings).name
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(f"{name}/am/final.mdl", b"model")

    # Act
    setup(settings, lambda _: None, http=server({f"{name}.zip": archive.getvalue()}, []))

    # Assert
    target = vosk_model_path(settings)
    assert (target / "am" / "final.mdl").read_bytes() == b"model"
    assert [p.name for p in target.parent.iterdir()] == [name]


@pytest.mark.parametrize(
    ("progress", "said"),
    [
        (
            Progress("the Whisper model base", 46_000_000, 148_000_000),
            "Downloading the Whisper model base: 46 MB of 148 MB (31%)…",
        ),
        (
            Progress("the Whisper model base", 500_000, 0),
            "Downloading the Whisper model base: 500 KB…",
        ),
        (Progress("the Whisper model base", ready=True), "The Whisper model base is ready."),
    ],
)
def test_progress_reads_as_a_sentence(progress: Progress, said: str) -> None:
    # Act
    message = progress.describe()

    # Assert
    assert message == said


def test_the_log_gets_a_line_per_tenth_of_a_download(capsys: pytest.CaptureFixture[str]) -> None:
    # Arrange
    emit = log_emitter()
    steps = [Progress("the Whisper model base", done, 100) for done in (0, 3, 9, 10, 15, 99)]

    # Act
    for progress in [*steps, Progress("the Whisper model base", ready=True)]:
        emit(progress.event())

    # Assert
    lines = capsys.readouterr().err.splitlines()
    assert [line.split("(")[-1] for line in lines[:-1]] == ["0%)…", "10%)…", "99%)…"]
    assert lines[-1] == "voice: The Whisper model base is ready."


def test_selecting_maya_downloads_only_maya_and_mimi_codec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    from groot.voice.models import (
        MAYA_CODEC_FILE,
        MAYA_CODEC_REPO,
        MAYA_REPO,
        hf_snapshot_dir,
        mlx_python,
        tts_model_ready,
    )

    settings = voice_settings(tmp_path, voice_stt="apple", voice_tts="maya", voice_wake="phrase")
    python = mlx_python(settings)
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n")
    maya_tree = [
        {"type": "file", "path": "config.json", "size": 10},
        {"type": "file", "path": "model.safetensors.index.json", "size": 10},
        {"type": "file", "path": "demo.mp4", "size": 999},
        {"type": "file", "path": "samples/a.wav", "size": 999},
    ]
    requested: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requested.append(f"{request.method} {request.url.path}")
        if request.url.path.startswith("/api/models/"):
            return httpx2.Response(200, json=maya_tree)
        content = b"x" * 10
        return httpx2.Response(
            200,
            headers={"content-length": str(len(content))},
            content=b"" if request.method == "HEAD" else content,
        )

    monkeypatch.setattr("groot.voice.models.mlx_supported", lambda: True)

    # Act
    setup(settings, lambda _: None, http=httpx2.Client(transport=httpx2.MockTransport(handler)))

    # Assert
    assert tts_model_ready(settings, "maya")
    assert not tts_model_ready(settings, "svara")
    assert not tts_model_ready(settings, "veena")
    assert (hf_snapshot_dir(settings, MAYA_REPO) / "model.safetensors.index.json").is_file()
    assert (hf_snapshot_dir(settings, MAYA_CODEC_REPO) / MAYA_CODEC_FILE).is_file()
    assert not any(path.endswith((".mp4", ".wav")) for path in requested)


def test_selecting_svara_downloads_svara_and_snac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    from groot.voice.models import (
        SNAC_REPO,
        SVARA_REPO,
        hf_snapshot_dir,
        mlx_python,
        tts_model_ready,
    )

    settings = voice_settings(tmp_path, voice_stt="apple", voice_tts="svara", voice_wake="phrase")
    python = mlx_python(settings)
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n")
    svara_tree = [
        {"type": "file", "path": "config.json", "size": 20},
        {"type": "file", "path": "model.safetensors", "size": 20},
        {"type": "file", "path": "README.md", "size": 99},
    ]

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.startswith("/api/models/"):
            return httpx2.Response(200, json=svara_tree)
        body = b"s" * 20
        return httpx2.Response(
            200,
            headers={"content-length": str(len(body))},
            content=b"" if request.method == "HEAD" else body,
        )

    monkeypatch.setattr("groot.voice.models.mlx_supported", lambda: True)

    # Act
    setup(settings, lambda _: None, http=httpx2.Client(transport=httpx2.MockTransport(handler)))

    # Assert
    assert tts_model_ready(settings, "svara")
    assert (hf_snapshot_dir(settings, SVARA_REPO) / "model.safetensors").is_file()
    assert (hf_snapshot_dir(settings, SNAC_REPO) / "model.safetensors").is_file()


def test_gated_indic_parler_reports_huggingface_login_hint_before_installing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    settings = voice_settings(
        tmp_path, voice_stt="apple", voice_tts="indic_parler", voice_wake="phrase"
    )
    monkeypatch.setattr("groot.voice.models._hf_token", lambda: None)

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401)

    # Act & Assert
    with pytest.raises(VoiceError, match="HF_TOKEN"):
        setup(settings, lambda _: None, http=httpx2.Client(transport=httpx2.MockTransport(handler)))


def test_indic_parler_is_ready_only_with_its_description_tokenizer(tmp_path: Path) -> None:
    # Arrange
    from groot.voice.models import (
        INDIC_PARLER_REPO,
        hf_snapshot_dir,
        indic_parler_python,
        tts_model_ready,
    )

    settings = voice_settings(tmp_path, voice_tts="indic_parler")
    repo = "google/flan-t5-large"
    for snapshot_repo, marker in (
        (INDIC_PARLER_REPO, "model.safetensors"),
        (repo, "tokenizer.json"),
    ):
        model = hf_snapshot_dir(settings, snapshot_repo)
        model.mkdir(parents=True)
        (model / marker).touch()
        refs = model.parent.parent / "refs"
        refs.mkdir()
        (refs / "main").write_text("main")
    (hf_snapshot_dir(settings, INDIC_PARLER_REPO) / "config.json").write_text(
        '{"text_encoder": {"_name_or_path": "google/flan-t5-large"}}'
    )
    python = indic_parler_python(settings)
    python.parent.mkdir(parents=True)
    python.touch()
    (hf_snapshot_dir(settings, repo) / "tokenizer.json").unlink()

    # Act
    ready = tts_model_ready(settings, "indic_parler")

    # Assert
    assert not ready


def test_truncated_download_fails_before_publishing_the_model(tmp_path: Path) -> None:
    # Arrange
    settings = voice_settings(tmp_path, voice_stt="whisper", voice_wake="phrase", voice_tts="say")
    files = whisper_files() | {"model.bin": b"partial"}
    http = server(files, [])

    # Act & Assert
    with pytest.raises(VoiceError, match=r"incomplete file model\.bin"):
        setup(settings, lambda _: None, http=http)


def test_staging_removes_abandoned_download_folders(tmp_path: Path) -> None:
    # Arrange
    from groot.voice.models import _staging

    stale = tmp_path / ".download-abandoned"
    stale.mkdir()
    (stale / "partial.bin").write_bytes(b"half")

    # Act
    with _staging(tmp_path):
        exists_during = stale.exists()

    # Assert
    assert not exists_during
    assert list(tmp_path.iterdir()) == []
