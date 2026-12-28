#!/bin/bash
set -euo pipefail
bin="${ANDROID_NDK_HOME:?}/toolchains/llvm/prebuilt/$(uname -s | tr A-Z a-z)-x86_64/bin"
export CC="$bin/aarch64-linux-android33-clang" AR="$bin/llvm-ar" RANLIB="$bin/llvm-ranlib"
prefix="$PWD/ffi"
if [[ ! -f "$prefix/lib/libffi.a" ]]; then
    (cd libffi-3.4.8
     ./configure --host=aarch64-linux-android --disable-shared --with-pic --disable-docs --prefix="$prefix"
     make -j4 install)
fi
"$CC" -shared -O2 -fPIC -DFFI_BUILDING=1 -DUSE__THREAD -DHAVE_SYNC_SYNCHRONIZE \
    -Ipython/include/python3.13 -I"$prefix/include" cffi-*/src/c/_cffi_backend.c \
    "$prefix/lib/libffi.a" -Lpython/jniLibs/arm64-v8a -lpython3.13 -ldl \
    -Wl,-z,max-page-size=16384 -o _cffi_backend.so
