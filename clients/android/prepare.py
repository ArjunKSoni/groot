"""Build the Python source and native modules for one Android runtime variant."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "clients/android"
BUILD = ROOT / ".tools/android"
VENV = ROOT / ".venv"
TARGETS = {
    "arm64": {
        "abi": "arm64-v8a",
        "python": "3.13",
        "chaquopy": "3.13.16-0",
        "target_sha256": "fae8cfd4d3910b6f978b22279fe820c0c6ba49d0ea20f7b106aa6130f1c8f355",
        "native_script": "native.sh",
        "ffi_script": "ffi.sh",
        "extension_suffix": ".cpython-313-aarch64-linux-android.so",
        "iroh_entry": "jni/arm64-v8a/libiroh_ffi.so",
    },
    "armv7": {
        "abi": "armeabi-v7a",
        "python": "3.11",
        "chaquopy": "3.11.17-0",
        "target_sha256": "7516b90fcb8a5a2df70e5f9899aab7e63fa43efa0455c3ba7b846ae54d70ee2c",
        "native_script": "native.sh",
        "ffi_script": "ffi.sh",
        "extension_suffix": ".cpython-311.so",
        "iroh_entry": "jni/armeabi-v7a/libiroh_ffi.so",
    },
}


def download(url: str, destination: Path, sha256: str) -> None:
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() == sha256:
        return
    request = urllib.request.Request(url)
    with urllib.request.urlopen(request) as response, destination.open("wb") as output:
        shutil.copyfileobj(response, output)
    if hashlib.sha256(destination.read_bytes()).hexdigest() != sha256:
        destination.unlink(missing_ok=True)
        raise SystemExit(f"SHA-256 check failed for {destination.name}")


def main(variant: str) -> None:
    if variant not in TARGETS:
        raise SystemExit(f"unknown Android runtime {variant!r}; choose one of {', '.join(TARGETS)}")
    target = TARGETS[variant]
    abi = str(target["abi"])
    python_version = str(target["python"])
    build = BUILD / variant
    build.mkdir(parents=True, exist_ok=True)

    packages = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    for package in packages:
        if package["name"] not in {"pydantic-core", "jiter", "rpds-py", "cryptography"}:
            continue
        archive = package["sdist"]
        name = archive["url"].rsplit("/", 1)[1]
        source = BUILD / name
        if not source.exists():
            with (
                urllib.request.urlopen(urllib.request.Request(archive["url"])) as response,
                source.open("wb") as output,
            ):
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
    target_url = (
        "https://repo.maven.apache.org/maven2/com/chaquo/python/target/"
        f"{target['chaquopy']}/target-{target['chaquopy']}-{abi}.zip"
    )
    target_zip = BUILD / f"chaquopy-{variant}.zip"
    download(target_url, target_zip, str(target["target_sha256"]))
    python_target = build / "python"
    if not (python_target / "jniLibs" / abi / f"libpython{python_version}.so").exists():
        shutil.rmtree(python_target, ignore_errors=True)
        python_target.mkdir(parents=True)
        with zipfile.ZipFile(target_zip) as archive:
            archive.extractall(python_target)

    iroh = BUILD / "iroh.aar"
    if not iroh.exists():
        download(
            "https://repo.maven.apache.org/maven2/computer/iroh/iroh-android/2.0.0/iroh-android-2.0.0.aar",
            iroh,
            "e0d3c4b550eafa95e41f88e2d64787c0c4f59b20184e380b662d3e10974d6b28",
        )
    libffi = BUILD / "libffi-3.4.8.tar.gz"
    if not libffi.exists():
        download(
            "https://distfiles.macports.org/libffi/libffi-3.4.8.tar.gz",
            libffi,
            "bc9842a18898bfacb0ed1252c4febcc7e78fa139fd27fdc7a3e30d9d9356119b",
        )
    if not (BUILD / "libffi-3.4.8/configure").exists():
        with tarfile.open(libffi) as archive:
            archive.extractall(BUILD, filter="data")

    env = {
        **os.environ,
        "ANDROID_HOME": str(android_home),
        "ANDROID_NDK_HOME": str(ndk_home),
        "RUSTUP_HOME": str(rustup_home),
        "CARGO_HOME": str(cargo_home),
        "GROOT_ANDROID_ABI": abi,
        "GROOT_ANDROID_PYTHON": python_version,
        "GROOT_ANDROID_TARGET": "aarch64-linux-android"
        if variant == "arm64"
        else "armv7-linux-androideabi",
        "GROOT_ANDROID_PYTHON_ROOT": str(python_target),
        "GROOT_ANDROID_BUILD_ROOT": str(build),
        "GROOT_ANDROID_SOURCE_ROOT": str(BUILD),
        "GROOT_ANDROID_VARIANT": variant,
    }
    env["PATH"] = f"{VENV / 'bin'}:{cargo_home / 'bin'}:{env['PATH']}"
    subprocess.run(
        ["bash", str(ANDROID / str(target["native_script"]))], cwd=build, env=env, check=True
    )
    subprocess.run(
        ["bash", str(ANDROID / str(target["ffi_script"]))], cwd=build, env=env, check=True
    )

    generated = ANDROID / "generated" / variant / "python"
    shutil.rmtree(generated.parent, ignore_errors=True)
    generated.mkdir(parents=True)
    suffix = str(target["extension_suffix"])
    compiled = build / "target" / str(env["GROOT_ANDROID_TARGET"]) / "release"
    native_files = {
        "pydantic_core/_pydantic_core.so": compiled / "lib_pydantic_core.so",
        f"jiter/jiter{suffix}": compiled / "libjiter_python.so",
        f"rpds/rpds{suffix}": compiled / "librpds.so",
        "cryptography/hazmat/bindings/_rust.abi3.so": compiled / "libcryptography_rust.so",
        "_cffi_backend.so": build / "_cffi_backend.so",
    }
    for relative, source in native_files.items():
        destination = generated / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    with zipfile.ZipFile(iroh) as archive:
        destination = generated / "iroh/libiroh_ffi.so"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(archive.read(str(target["iroh_entry"])))

    site = VENV / "lib/python3.13/site-packages"
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = {entry["name"]: entry for entry in lock["package"]}
    needed: set[str] = set()
    pending = ["groot", "certifi"]
    while pending:
        name = pending.pop()
        if name in needed or name not in locked:
            continue
        needed.add(name)
        for edge in locked[name].get("dependencies", []):
            pending.append(edge["name"])
            extras = locked.get(edge["name"], {}).get("optional-dependencies", {})
            for extra in edge.get("extra", []):
                pending.extend(dep["name"] for dep in extras[extra])
    if variant == "armv7":
        needed.difference_update(
            {"pydantic-monty", "pydantic-monty-client", "pydantic-monty-runtime"}
        )
    for distribution in importlib.metadata.distributions(path=[str(site)]):
        name = distribution.metadata["Name"].lower().replace("_", "-")
        if name not in needed or name == "groot":
            continue
        for item in distribution.files or ():
            path = Path(str(item))
            if ".." in path.parts or path.parts[0].endswith(".data"):
                continue
            # httpx2 and httpcore2 look up their version when imported.
            if path.parts[0].endswith(".dist-info") and path.name != "METADATA":
                continue
            if path.suffix in {".so", ".dylib", ".dll", ".pyc"}:
                continue
            if any(part in {"__pycache__", "tests", "test"} for part in path.parts):
                continue
            source = site / path
            destination = generated / path
            if source.is_file() and not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
    shutil.copytree(ROOT / "config", ANDROID / "src/main/assets/config", dirs_exist_ok=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "arm64")
