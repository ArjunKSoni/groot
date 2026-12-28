"""Build the Python source and native modules used by the Android APK."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import shutil
import subprocess
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "clients/android"
BUILD = ROOT / ".tools/android"
VENV = ROOT / ".venv"


def download(url: str, destination: Path, sha256: str) -> None:
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() == sha256:
        return
    with urllib.request.urlopen(urllib.request.Request(url)) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit(f"SHA-256 check failed for {destination.name}")
    destination.write_bytes(data)


def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    packages = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    for package in packages:
        if package["name"] not in {"pydantic-core", "jiter", "rpds-py", "cryptography"}:
            continue
        archive = package["sdist"]
        name = archive["url"].rsplit("/", 1)[1]
        source = BUILD / name
        if not source.exists():
            request = urllib.request.Request(archive["url"])
            with urllib.request.urlopen(request) as response, source.open("wb") as output:
                shutil.copyfileobj(response, output)
        if "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest() != archive["hash"]:
            raise SystemExit(f"Locked source hash failed for {package['name']}")
        directory = BUILD / package["name"]
        if not directory.exists():
            with tarfile.open(source) as bundle:
                bundle.extractall(BUILD, filter="data")

    android_home = Path(os.environ.get("ANDROID_HOME", Path.home() / "Library/Android/sdk"))
    ndk_home = Path(os.environ.get("ANDROID_NDK_HOME", android_home / "ndk/27.1.12297006"))
    rustup_home = BUILD / "rustup" if (BUILD / "rustup").exists() else Path.home() / ".rustup"
    cargo_home = BUILD / "cargo" if (BUILD / "cargo").exists() else Path.home() / ".cargo"
    download(
        "https://repo.maven.apache.org/maven2/com/chaquo/python/target/3.13.16-0/target-3.13.16-0-arm64-v8a.zip",
        BUILD / "target.zip",
        "fae8cfd4d3910b6f978b22279fe820c0c6ba49d0ea20f7b106aa6130f1c8f355",
    )
    if not (BUILD / "python/jniLibs/arm64-v8a/libpython3.13.so").exists():
        import zipfile

        with zipfile.ZipFile(BUILD / "target.zip") as archive:
            archive.extractall(BUILD / "python")
    download(
        "https://repo.maven.apache.org/maven2/computer/iroh/iroh-android/2.0.0/iroh-android-2.0.0.aar",
        BUILD / "iroh.aar",
        "e0d3c4b550eafa95e41f88e2d64787c0c4f59b20184e380b662d3e10974d6b28",
    )
    download(
        "https://distfiles.macports.org/libffi/libffi-3.4.8.tar.gz",
        BUILD / "libffi-3.4.8.tar.gz",
        "bc9842a18898bfacb0ed1252c4febcc7e78fa139fd27fdc7a3e30d9d9356119b",
    )
    if not (BUILD / "libffi-3.4.8/configure").exists():
        with tarfile.open(BUILD / "libffi-3.4.8.tar.gz") as archive:
            archive.extractall(BUILD, filter="data")

    env = {
        **__import__("os").environ,
        "ANDROID_HOME": str(android_home),
        "ANDROID_NDK_HOME": str(ndk_home),
        "RUSTUP_HOME": str(rustup_home),
        "CARGO_HOME": str(cargo_home),
    }
    env["PATH"] = f"{VENV / 'bin'}:{cargo_home / 'bin'}:{env['PATH']}"
    subprocess.run(["bash", str(ANDROID / "native.sh")], cwd=BUILD, env=env, check=True)
    subprocess.run(["bash", str(ANDROID / "ffi.sh")], cwd=BUILD, env=env, check=True)

    generated = ANDROID / "generated"
    python = generated / "python"
    jni = ANDROID / "generated/jniLibs/arm64-v8a"
    shutil.rmtree(generated, ignore_errors=True)
    python.mkdir(parents=True)
    jni.mkdir(parents=True)
    site = VENV / "lib/python3.13/site-packages"
    native = {
        "pydantic_core/_pydantic_core.so": "lib_pydantic_core.so",
        "jiter/jiter.cpython-313-aarch64-linux-android.so": "libjiter_python.so",
        "rpds/rpds.cpython-313-aarch64-linux-android.so": "librpds.so",
        "cryptography/hazmat/bindings/_rust.abi3.so": "libcryptography_rust.so",
        "cffi/_cffi_backend.cpython-313-aarch64-linux-android.so": "_cffi_backend.so",
        "iroh/libiroh_ffi.so": "libiroh_ffi.so",
    }
    for destination, filename in native.items():
        compiled = (
            filename.startswith("lib_")
            or filename.startswith("libjiter")
            or filename.startswith("librpds")
            or filename.startswith("libcryptography")
        )
        source = (
            BUILD / "_cffi_backend.so"
            if filename == "_cffi_backend.so"
            else BUILD / "target/aarch64-linux-android/release" / filename
            if compiled
            else BUILD / "iroh.aar"
        )
        if filename == "libiroh_ffi.so":
            import zipfile

            with zipfile.ZipFile(source) as aar:
                target = python / destination
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(aar.read("jni/arm64-v8a/libiroh_ffi.so"))
            continue
        target = python / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = {entry["name"]: entry for entry in lock["package"]}
    needed: set[str] = set()
    pending = ["groot"]
    while pending:
        name = pending.pop()
        if name in needed or name not in locked:
            continue
        needed.add(name)
        pending.extend(edge["name"] for edge in locked[name].get("dependencies", []))
    for distribution in importlib.metadata.distributions(path=[str(site)]):
        name = distribution.metadata["Name"].lower().replace("_", "-")
        if name not in needed or name == "groot":
            continue
        for item in distribution.files or ():
            path = Path(str(item))
            if ".." in path.parts or (
                path.parts and path.parts[0].endswith((".dist-info", ".data"))
            ):
                continue
            if path.suffix in {".so", ".dylib", ".dll", ".pyc"}:
                continue
            if any(part in {"__pycache__", "tests", "test"} for part in path.parts):
                continue
            source = site / path
            target = python / path
            if source.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    shutil.copytree(ROOT / "config", ANDROID / "src/main/assets/config", dirs_exist_ok=True)


if __name__ == "__main__":
    main()
