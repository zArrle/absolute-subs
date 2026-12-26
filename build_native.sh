#!/bin/sh
# Builds absolutesubs/native: the library for Windows (with MinGW-w64) and, on Linux, one for the tests.
cd "$(dirname "$0")/csrc" || exit 1
mkdir -p ../absolutesubs/native
F="-O3 -march=x86-64-v2 -Wall -Wno-unused-function -Wno-unknown-pragmas"
CC=gcc
if [ "$(uname -s)" = Linux ]; then
    gcc $F -fPIC -shared -fvisibility=hidden -o ../absolutesubs/native/hoyovoice4.so hoyovoice.c -lm || exit 1
    CC=x86_64-w64-mingw32-gcc
    command -v $CC >/dev/null || exit 0
fi
# (GCC for Windows does not keep the stack aligned for AVX: every move is made one that needs no alignment)
$CC $F -Wa,-muse-unaligned-vector-move -shared -static -s -o ../absolutesubs/native/hoyovoice4.dll hoyovoice.c
