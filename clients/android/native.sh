#!/bin/bash
# Run in the directory populated by prepare.py.
set -euo pipefail
bin="${ANDROID_NDK_HOME:?}/toolchains/llvm/prebuilt/$(uname -s | tr A-Z a-z)-x86_64/bin"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$bin/aarch64-linux-android33-clang"
export CC_aarch64_linux_android="$CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER"
export AR_aarch64_linux_android="$bin/llvm-ar"
export PYO3_CROSS_PYTHON_VERSION=3.13 PYO3_CROSS_PYTHON_IMPLEMENTATION=CPython
lib="$PWD/python/jniLibs/arm64-v8a"
export PYO3_CONFIG_FILE="$PWD/pyo3.txt"
cat > "$PYO3_CONFIG_FILE" <<END
implementation=CPython
version=3.13
shared=true
lib_name=python3.13
lib_dir=$lib
pointer_width=64
executable=$(command -v python)
END
export PYO3_PYTHON="$(command -v python)"
export CARGO_TARGET_DIR="$PWD/target"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS="-C link-arg=-Wl,-z,max-page-size=16384 -L native=$lib -l python3.13"
for manifest in pydantic_core-*/Cargo.toml jiter-*/crates/jiter-python/Cargo.toml rpds_py-*/Cargo.toml; do
    cargo build --manifest-path "$manifest" --release --locked --lib --target aarch64-linux-android
done

export OPENSSL_LIB_DIR="$lib" OPENSSL_INCLUDE_DIR="$PWD/python/include"
export OPENSSL_LIBS=ssl_python:crypto_python OPENSSL_STATIC=0
export PYO3_CROSS_LIB_DIR="$PWD/python/lib/python3.13"
cargo build --manifest-path cryptography-*/src/rust/Cargo.toml --release --locked --lib --target aarch64-linux-android
