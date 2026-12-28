#!/bin/bash
# Cross-compile Python native requirements for the selected Chaquopy variant.
set -euo pipefail
variant="${GROOT_ANDROID_VARIANT:?}"
abi="${GROOT_ANDROID_ABI:?}"
python_version="${GROOT_ANDROID_PYTHON:?}"
target="${GROOT_ANDROID_TARGET:?}"
python_root="${GROOT_ANDROID_PYTHON_ROOT:?}"
build_root="${GROOT_ANDROID_BUILD_ROOT:?}"
source_root="${GROOT_ANDROID_SOURCE_ROOT:?}"
bin="${ANDROID_NDK_HOME:?}/toolchains/llvm/prebuilt/$(uname -s | tr A-Z a-z)-x86_64/bin"

if [[ "$abi" == "arm64-v8a" ]]; then
    linker="$bin/aarch64-linux-android33-clang"
    pointer_width=64
    python_command="$(command -v python)"
    rust_target="aarch64-linux-android"
else
    linker="$bin/armv7a-linux-androideabi33-clang"
    pointer_width=32
    python_command="$(command -v python)"
    rust_target="armv7-linux-androideabi"
fi

export CARGO_TARGET_DIR="$build_root/target"
export PYO3_CROSS_PYTHON_VERSION="$python_version" PYO3_CROSS_PYTHON_IMPLEMENTATION=CPython
export PYO3_PYTHON="$python_command"
export PYO3_CONFIG_FILE="$build_root/pyo3.txt"
export AR="$bin/llvm-ar" RANLIB="$bin/llvm-ranlib"
target_env="${rust_target//-/_}"
target_env_upper="$(printf '%s' "$target_env" | tr '[:lower:]' '[:upper:]')"
linker_var="CARGO_TARGET_${target_env_upper}_LINKER"
cc_var="CC_${target_env}"
rustflags_var="CARGO_TARGET_${target_env_upper}_RUSTFLAGS"
printf -v "$linker_var" '%s' "$linker"
printf -v "$cc_var" '%s' "$linker"
printf -v "$rustflags_var" '%s' "-C link-arg=-Wl,-z,max-page-size=16384 -L native=$python_root/jniLibs/$abi -l python$python_version"
export "$linker_var" "$cc_var" "$rustflags_var"

cat > "$PYO3_CONFIG_FILE" <<END
implementation=CPython
version=$python_version
shared=true
lib_name=python$python_version
lib_dir=$python_root/jniLibs/$abi
pointer_width=$pointer_width
executable=$python_command
END

for manifest in "$source_root"/pydantic_core-*/Cargo.toml \
                "$source_root"/jiter-*/crates/jiter-python/Cargo.toml \
                "$source_root"/rpds_py-*/Cargo.toml; do
    cargo build --manifest-path "$manifest" --release --locked --lib --target "$rust_target"
done

export OPENSSL_LIB_DIR="$python_root/jniLibs/$abi" \
    OPENSSL_INCLUDE_DIR="$python_root/include" \
    OPENSSL_LIBS=ssl_python:crypto_python \
    OPENSSL_STATIC=0 \
    PYO3_CROSS_LIB_DIR="$python_root/lib/python$python_version"
cargo build --manifest-path "$source_root"/cryptography-*/src/rust/Cargo.toml \
    --release --locked --lib --target "$rust_target"
