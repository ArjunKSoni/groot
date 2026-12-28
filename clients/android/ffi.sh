#!/bin/bash
# Cross-compile the requirements written in C for the selected Chaquopy variant.
set -euo pipefail
abi="${GROOT_ANDROID_ABI:?}"
python_version="${GROOT_ANDROID_PYTHON:?}"
target="${GROOT_ANDROID_TARGET:?}"
python_root="${GROOT_ANDROID_PYTHON_ROOT:?}"
build_root="${GROOT_ANDROID_BUILD_ROOT:?}"
bin="${ANDROID_NDK_HOME:?}/toolchains/llvm/prebuilt/$(uname -s | tr A-Z a-z)-x86_64/bin"

if [[ "$abi" == "arm64-v8a" ]]; then
    cc="$bin/aarch64-linux-android33-clang"
    host=aarch64-linux-android
else
    cc="$bin/armv7a-linux-androideabi33-clang"
    host=arm-linux-androideabi
fi
prefix="$build_root/ffi"
if [[ ! -f "$prefix/lib/libffi.a" ]]; then
    (cd "${GROOT_ANDROID_SOURCE_ROOT:?}/libffi-3.4.8"
     export CC="$cc" AR="$bin/llvm-ar" RANLIB="$bin/llvm-ranlib" CFLAGS="-O2"
     ./configure --host="$host" --disable-shared --with-pic --disable-docs --prefix="$prefix"
     make -j4 install)
fi

"$cc" -shared -O2 -fPIC -DFFI_BUILDING=1 -DUSE__THREAD -DHAVE_SYNC_SYNCHRONIZE \
    -I"$python_root/include/python$python_version" -I"$prefix/include" \
    "${GROOT_ANDROID_SOURCE_ROOT:?}"/cffi-*/src/c/_cffi_backend.c \
    "$prefix/lib/libffi.a" -L"$python_root/jniLibs/$abi" -l"python$python_version" -ldl \
    -Wl,-z,max-page-size=16384 -o "$build_root/_cffi_backend.so"

# Python had this one itself until 3.13.
if [[ "$python_version" != 3.11 ]]; then
    "$cc" -shared -O2 -fPIC -I"$python_root/include/python$python_version" \
        "${GROOT_ANDROID_SOURCE_ROOT:?}"/audioop_lts-*/audioop/_audioop.c \
        -L"$python_root/jniLibs/$abi" -l"python$python_version" \
        -Wl,-z,max-page-size=16384 -o "$build_root/_audioop.so"
fi
