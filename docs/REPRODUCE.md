# Build and reproduce Xcal

Run commands from the repository root unless a step says otherwise. Use a
Git clone with history: the historical audit exports its measured revision.
On Windows, use `xcal.exe` and the `.exe` suffix for host test programs.

## Host library and installed API

Requirements: GCC or Clang, CMake, Ninja or another CMake generator, and Python.
The numerical library itself has no Python dependency.

```sh
cmake -S xcal -B xcal/build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/library-host --parallel 4
ctest --test-dir xcal/build/library-host --output-on-failure
python -m pip install -r xcal/requirements-test.txt
python xcal/tools/test_calculus.py --output xcal/build/host.json
python xcal/tools/test_heat_pipeline.py --exe xcal/build/library-host/heat-pipeline \
  --output xcal/build/heat-pipeline/host.json
python xcal/tools/gauss_tables.py
cmake --install xcal/build/library-host --prefix xcal/build/install
```

[enclosed_client.c](../xcal/examples/enclosed_client.c) and
[heat_pipeline.c](../xcal/examples/heat_pipeline.c) use installed public headers.
`tools/test_install.py` builds independent clients against the installed package.
`CC` selects the host compiler. `XCAL_ECOSYSTEM_RESULTS` selects the directory
for package and matrix replay receipts.

## RV32IM and the course AXI interface

Use an RV32 cross compiler with newlib; set `RISCV_CC` to its full path.
The recorded compiler is xPack GCC 15.2.0.

```sh
cmake -S xcal -B xcal/build/library-rv32im-software \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_BACKEND=software
cmake --build xcal/build/library-rv32im-software --parallel 4
```

Build `library-rv32im-custom1` and `library-rv32im-mmio` in separate directories
with the corresponding `XCAL_BACKEND`. The default target ISA is RV32IM/ILP32.
Keep `-march=rv32im -mabi=ilp32` when overriding compiler flags.

From `xcal/`, prepare a dedicated upstream rv32emu checkout and build the actual
V13 Chisel/AXI peripheral:

```sh
export XCAL_ECOSYSTEM_RESULTS="$PWD/results/replay"
python tools/reproduce_ecosystem.py --rv32emu /path/to/dedicated-rv32emu
python tools/test_calculus.py --exe build/library-rv32im-software/xcal.elf \
  --runner build/ecosystem/xcal-rv32 --bits 128 --output build/rv32.json
python tools/test_calculus.py --exe build/library-rv32im-mmio/xcal.elf \
  --runner build/ecosystem/xcal-rv32 --bits 128 --output build/mmio.json
python tools/test_heat_pipeline.py --exe build/library-rv32im-software/heat-pipeline.elf \
  --runner build/ecosystem/xcal-rv32 --output build/heat-pipeline/software.json
python tools/test_heat_pipeline.py --exe build/library-rv32im-mmio/heat-pipeline.elf \
  --runner build/ecosystem/xcal-rv32 --output build/heat-pipeline/mmio.json
python tools/test_file_workflow.py --isa rv32im
```

The ecosystem recipe pins the upstream revisions. It needs Java 21, sbt 1.13.1,
Chisel 7.16.0, firtool 1.160.0, Verilator, clang-format 20 and native C/C++ tools.
`JAVA`, `SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT` and `CLANG_FORMAT` can identify
installed tools. On MSYS2, `ECOSYSTEM_CC` and `ECOSYSTEM_CXX` select the POSIX
compiler independently of the native host-library compiler.
In PowerShell, set `$env:XCAL_ECOSYSTEM_RESULTS` to the absolute `xcal/results/replay`
directory instead of using `export`. Remaining commands run from `xcal/`.

The file workflow uses the pinned SuiteSparse `1138_bus`, `thermal1`,
`bcsstk18` and `G2_circuit` datasets. `fetch_datasets.py` verifies the downloaded archives;
`prepare_sparse.py` writes the target CSR format. Full solution vectors and
all-row exact residual checks are retained in the replay archive. Each matrix
is solved from a zero initial vector on host, standard RV32IM and RV32IM with
the AXI peripheral. Independent target simulations overlap; each run has a
24-hour host timeout because every peripheral cycle is simulated. Instruction
counts and peripheral clocks, rather than concurrent host elapsed time, are
the recorded target-work measures.

## Public RV32 comparison

In Linux or MSYS2, run from `xcal/` with the cross compiler on PATH:

```sh
bash tools/build_calculus_competitor.sh
python tools/benchmark_public.py all \
  --flint-prefix build/calculus-competitors/rv32-installed \
  --flint-source build/calculus-competitors/flint-3.6.0/examples/integrals.c \
  --flint-without-lll --runner build/ecosystem/xcal-rv32 \
  --output build/public-final
```

The fixed [protocol](PUBLIC_BENCHMARK.md) determines all cases, precision goals,
guard candidates and limits. The build records source, library and executable
hashes. The run retains complete outputs and saves after each execution. Resume
an interrupted run with `run` in place of `all`; rebuilding requires a new
output directory. Development `--cases` and `--bits` subsets cannot produce a
complete-corpus result.

For the second configuration, build every numerical library with LTO:

```sh
XCAL_LTO=1 bash tools/build_calculus_competitor.sh build/calculus-competitors-lto
cmake -S . -B build/library-rv32im-software-lto \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_BACKEND=software -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=ON
cmake --build build/library-rv32im-software-lto --parallel 4
python tools/benchmark_public.py all --lto \
  --flint-prefix build/calculus-competitors-lto/rv32-installed \
  --flint-source build/calculus-competitors-lto/flint-3.6.0/examples/integrals.c \
  --xcal-library build/library-rv32im-software-lto/libxcal.a \
  --flint-without-lll --runner build/ecosystem/xcal-rv32 --output build/public-lto
```

FLINT's `--enable-lto` selects individual objects for its archive. The recipe
uses an archive response file to avoid Windows command-line length limits.
By default, every measurement executes the target ELF anew. When only Xcal
changes, `--reuse-flint PREVIOUS_COMPLETE_DIRECTORY` imports the prior FLINT
measurements after rebuilding and comparing all loaded ELF segments, compiler,
libraries, source pins, corpus and runner. It preserves the original ELF,
tuning attempts, raw logs and result hash for independent audit. Reference
enclosures are reusable only when the corpus hash matches.

The six older development cases have a separate absolute-and-relative replay:

```sh
python tools/benchmark_calculus.py all \
  --flint-prefix build/calculus-competitors/rv32-installed \
  --flint-without-lll --runner build/ecosystem/xcal-rv32
```

## Clocked CPU and exact products

```sh
python tools/test_calculus_hardware.py build-core
python tools/test_calculus_hardware.py all \
  --runner build/ecosystem/xcal-rv32 --core build/cpu/core \
  --core-receipt build/cpu/build.json
```

`build-core` reconstructs the V13 CPU from its hash-pinned HDL inputs. Supply
the build receipt corresponding to the resulting simulator. The product test
covers every rectangular size from 1 to 65 words, aliased squares and four
data patterns. A separate 72-execution sweep checks the hardware crossover. CPU
tests use complete numerical programs with software and CUSTOM-1 products;
their outputs must match byte for byte.

For the external accumulator handshake and all rounding modes, build the host
test shared library and run both multiplier implementations (Linux commands):

```sh
cc -shared -Wl,--whole-archive build/library-host/libxcal.a -Wl,--no-whole-archive \
  -lm -o build/library-host/libxcal-test.so
python tools/test_accumulator.py --library build/library-host/libxcal-test.so
python tools/test_accumulator.py --library build/library-host/libxcal-test.so --parallel-multiplier
```

The Windows library suffix is `.dll`. Windows defaults to Verilator;
`--simulator iverilog` selects Icarus. Verilator needs C++20 and
`VERILATOR_ROOT`; the CPU builder uses C++17. The protocol test retains the
successful run and a deliberately corrupted result that must be rejected.

## Freeze and audit a replay

Run the public singular/improper/PV corpus before freezing. Use the host
executable suffix on Windows; target ELF names are unchanged.

```sh
python tools/test_public_modes.py --exe build/library-host/xcal \
  --split-exe build/library-host/split-integral --output build/public-modes/host.json
for backend in software mmio; do
  python tools/test_public_modes.py \
    --exe build/library-rv32im-$backend/xcal.elf \
    --split-exe build/library-rv32im-$backend/split-integral.elf \
    --runner build/ecosystem/xcal-rv32 --timeout 7200 \
    --output build/public-modes/$backend.json
done
```

```sh
python tools/archive_calculus.py \
  --host-report build/host.json --rv32-report build/rv32.json \
  --mmio-report build/mmio.json --comparison build/calculus-comparison \
  --hardware build/calculus-hardware --pipeline build/heat-pipeline \
  --public build/public-final --public-lto build/public-lto \
  --public-modes build/public-modes
python tools/check_review.py
```

Use `--host-exe`, `--rv32-exe` and `--mmio-exe` if their paths differ from the
defaults. The archive includes numerical sources, generated benchmark headers,
executables, outputs, independent references and receipts. The audit recomputes
exact rational width/containment checks, integer products, best valid competitor
selection, cold/repeated ratios, ELF section sizes, matrix certificates and CPU output equality.
It also checks that current sources match the measured source snapshots.

CMake uses deterministic GNU/LLVM archive mode, so rebuilding unchanged
objects preserves the library hash. The auditor checks the complete archive
bytes used by the measurements.

The published archive additionally retains two development variants under
`ablations/base/` and `ablations/direct/`. Each has its source snapshot,
benchmark ELF, arguments and 68 raw executions. Their counters can be replayed
with the same runner and the arguments in `probe.json`. To include these
retained experiments when creating another archive, extract those directories
and pass `--ablation-base DIR --ablation-direct DIR`; ordinary reproduction
of the final public corpus does not need the development variants.

GCC and Clang CI build normal, AVX2 and sanitizer configurations. Historical
experiments are exported at `b4032e7` and checked with that revision's original
auditors. Their complete reconstruction commands remain in
[the measured version](https://github.com/dots0101/xcal-riscv/tree/1038f018ad8cc86af903e36cc9435561bbd180d0).
