#!/usr/bin/env bash
# Builds the cross toolchain for the pedal's CPU (TI C674x DSP, GNU target tic6x-none-elf) into
# firmware/toolchain/: binutils (assembler, linker, objdump) and a C compiler with libgcc.
#
#   tools/build-toolchain.sh            binutils and GCC
#   tools/build-toolchain.sh binutils   binutils only (enough to disassemble and to build assembly mods)
#
# Needs gcc, g++, make, curl, tar and about 3 GB of disk while building. Takes about ten minutes on 16 cores.
set -euo pipefail

BINUTILS=binutils-2.43.1
BINUTILS_SHA256=13f74202a3c4c51118b797a39ea4200d3f6cfbe224da6d1d95bb938480132dfd
GCC=gcc-14.2.0
GCC_SHA256=a7b39bc69cbf9e25826c5a60ab26477001f7c08d85cec04bc0e29cabed6f3cc9
MIRROR=${GNU_MIRROR:-https://ftp.gnu.org/gnu}
TARGET=tic6x-none-elf

here=$(cd "$(dirname "$0")/.." && pwd)
prefix=$here/toolchain
work=${TOOLCHAIN_WORK:-$here/toolchain/.build}
jobs=$(nproc)
what=${1:-all}

mkdir -p "$prefix" "$work"
cd "$work"

fetch() { # name url sha256
    if [ ! -f "$1" ]; then
        echo "Downloading $1"
        curl -fL --retry 3 -o "$1.part" "$2"
        mv "$1.part" "$1"
    fi
    echo "$3  $1" | sha256sum -c - >/dev/null || { echo "$1: checksum mismatch" >&2; exit 1; }
}

if [ ! -x "$prefix/bin/$TARGET-objdump" ]; then
    fetch $BINUTILS.tar.xz "$MIRROR/binutils/$BINUTILS.tar.xz" $BINUTILS_SHA256
    rm -rf $BINUTILS build-binutils
    tar xf $BINUTILS.tar.xz
    mkdir build-binutils
    (cd build-binutils &&
        ../$BINUTILS/configure --target=$TARGET --prefix="$prefix" --disable-nls --disable-werror \
            --disable-gdb --disable-sim --disable-gprofng MAKEINFO=true >configure.log &&
        make -j"$jobs" MAKEINFO=true >make.log 2>&1 &&
        make install MAKEINFO=true >install.log 2>&1)
    echo "binutils installed in $prefix"
fi

if [ "$what" != binutils ] && [ ! -x "$prefix/bin/$TARGET-gcc" ]; then
    fetch $GCC.tar.xz "$MIRROR/gcc/$GCC/$GCC.tar.xz" $GCC_SHA256
    rm -rf $GCC build-gcc
    tar xf $GCC.tar.xz
    (cd $GCC && ./contrib/download_prerequisites >/dev/null)
    mkdir build-gcc
    (cd build-gcc &&
        PATH="$prefix/bin:$PATH" ../$GCC/configure --target=$TARGET --prefix="$prefix" --enable-languages=c \
            --without-headers --with-newlib --disable-nls --disable-shared --disable-threads --disable-libssp \
            --disable-libquadmath --disable-libgomp --disable-libatomic --disable-libstdcxx \
            --disable-multilib MAKEINFO=true >configure.log &&
        PATH="$prefix/bin:$PATH" make -j"$jobs" all-gcc all-target-libgcc MAKEINFO=true >make.log 2>&1 &&
        PATH="$prefix/bin:$PATH" make install-gcc install-target-libgcc MAKEINFO=true >install.log 2>&1)
    echo "gcc installed in $prefix"
fi

if [ "${KEEP_WORK:-0}" != 1 ]; then
    rm -rf "$work"
fi
"$prefix/bin/$TARGET-objdump" --version | head -1
if [ -x "$prefix/bin/$TARGET-gcc" ]; then "$prefix/bin/$TARGET-gcc" --version | head -1; fi
