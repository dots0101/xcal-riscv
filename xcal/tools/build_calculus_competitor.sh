#!/usr/bin/env bash
# Reproduce the native RV32IM FLINT comparator. Run in Linux or MSYS2.
# Usage: TOOLCHAIN_BIN=/path/to/riscv/bin bash tools/build_calculus_competitor.sh [directory]
set -eu
if [ -n "${TOOLCHAIN_BIN:-}" ]; then
    export PATH="$TOOLCHAIN_BIN:$PATH"
fi
task_directory="${1:-build/calculus-competitors}"
mkdir -p "$task_directory"
task_directory=$(cd "$task_directory" && pwd)
export CC='riscv-none-elf-gcc -march=rv32im -mabi=ilp32'
export AR=riscv-none-elf-ar
export RANLIB=riscv-none-elf-ranlib
export NM=riscv-none-elf-nm
export CFLAGS='-O3 -ffunction-sections -fdata-sections'
export LDFLAGS='--specs=nosys.specs'
task_prefix="$task_directory/rv32-installed"
mkdir -p "$task_prefix"
fetch() {
    local name="$1" url="$2" expected="$3"
    local archive="$task_directory/${url##*/}"
    if [ ! -f "$archive" ]; then
        curl --fail --location "$url" --output "$archive"
    fi
    printf '%s  %s\n' "$expected" "$archive" | sha256sum --check
    if [ ! -d "$task_directory/$name" ]; then
        tar -xf "$archive" -C "$task_directory"
    fi
    printf '{"name":"%s","url":"%s","sha256":"%s"}\n' "$name" "$url" "$expected" > "$task_directory/$name-source.json"
}
fetch gmp-6.3.0 https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898
fetch mpfr-4.2.2 https://ftp.gnu.org/gnu/mpfr/mpfr-4.2.2.tar.xz b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01
fetch flint-3.6.0 https://flintlib.org/download/flint-3.6.0.tar.gz b95e2c7792f5eea4a1c8d2d42c4098434756832e57a094b295eb5dfdc9b4c36b
build_one() {
    local name="$1"
    shift
    mkdir -p "$task_directory/$name-rv32"
    cd "$task_directory/$name-rv32"
    if [ ! -f Makefile ]; then
        "$@" > configure.log 2>&1 || { tail -60 configure.log; exit 1; }
    fi
    # LLL needs a hardware floating environment absent on this RV32IM port.
    # It is not used by acb_calc. Any generic-dispatch call into an omitted
    # routine is linked to an exit-77 guard, not a fake numerical answer.
    if [ "$name" = flint ] && [ ! -f rv32-module-selection ]; then
        sed -i '/^DIRS :=/i HEADER_DIRS := $(filter-out fmpz_lll,$(HEADER_DIRS))' Makefile
        printf 'Excluded unused fmpz_lll. Integration algorithms unchanged.\n' > rv32-module-selection
    fi
    make -j "${JOBS:-4}" > build.log 2>&1 || { tail -60 build.log; exit 1; }
    make install > install.log 2>&1 || { tail -40 install.log; exit 1; }
    printf 'BUILT_RV32 %s\n' "$name"
}
build_one gmp ../gmp-6.3.0/configure --host=riscv32-unknown-elf --prefix="$task_prefix" --disable-shared --enable-static --disable-assembly --disable-cxx
build_one mpfr ../mpfr-4.2.2/configure --host=riscv32-unknown-elf --prefix="$task_prefix" --with-gmp="$task_prefix" --disable-shared --enable-static --disable-thread-safe
build_one flint ../flint-3.6.0/configure --host=riscv32-unknown-elf --prefix="$task_prefix" --with-gmp="$task_prefix" --with-mpfr="$task_prefix" --disable-shared --enable-static --disable-pthread --disable-thread-safe --disable-assembly --disable-debug
