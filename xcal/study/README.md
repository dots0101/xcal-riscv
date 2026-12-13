# Reproducing the calculus study

Run from the repository's `xcal/` directory. Use Python 3.11 or later
without `-O`. The archived check uses only the standard library. It runs
pinned Python audit code, never an archived RISC-V or simulator executable.
Allow space for a temporary copy of the original release and several
thousand short records.

```sh
python study/test_verify.py
python tools/check_calculus.py
# Faster check of just the current measurements
python tools/check_calculus.py --current
```

The full check extracts the [original source snapshot](baseline.zip) of
f98339e, adds the four unchanged archives in `results/release` and runs
that revision's original audit. It then checks six intermediate experiments
in `history/`. Their reports describe older versions. Finally it verifies
the digest of [measurements.zip](measurements.zip), checks the
[source manifest](sources.json) and individual records, regenerates the
constant table with rational bounds and recomputes seven CSV files in
memory. A byte difference fails the audit. `--write` regenerates those
CSV files from an existing archive. The checker recomputes rational
width and containment tests, heat error bounds and the pi estimate. It
compares the host and RV32 numerical fields, checks rejection statuses,
and cross-checks RTL and solver summaries against raw logs and outputs.
The checker consumes saved reference bounds. Regenerating the independent
oracles requires the fresh execution steps below. The separate 48-case
reflection stress test runs on freshly built host executables in CI.

## Fresh execution

See [toolchains and source pins](../../docs/REPRODUCE.md) for building
rv32emu, FLINT and the Chisel T4. Keep the original archives available.
The current study starts from their emitted SystemVerilog, checks the XACC
body against the source and generates the five area controls. It uses the
original public headers, oracle intervals, baseline binaries and corpus.
The target driver handles the actual integration. The oracle and harness
do not supply answers to the guest.

The reference host used Windows, UCRT64 GCC, CMake, Ninja, xPack
riscv-none-elf-gcc 15.2.0, Verilator, Yosys with Slang and nextpnr-ecp5.
Set `RISCV_CC` to the **absolute** cross-GCC path. Set `VERILATOR_ROOT`
to the directory containing `include/verilated.cpp`. `VERILATOR` may
select `verilator_bin.exe` or `verilator_bin`. Set `CXX` to the host g++.
Use a fresh build directory. Commands below use shell variable syntax.
On Windows, use PowerShell equivalents and `.exe` for native executables.

```sh
python -m pip install -r requirements-test.txt
python study/build.py
python study/host.py
python tools/test_reflection.py --exe build/candidate/host/xcal
python tools/test_install.py --library-build build/candidate/host
python tools/gauss_tables.py
python tools/generate_constants.py --check
python tools/test_calculus.py --runner "$ISS" --exe build/candidate/iss/xcal.elf --output build/candidate/iss-test.json
```

`ISS` is the instrumented rv32emu runner. The public comparator uses the
exact release runner with SHA-256
`06516e9a059035d405dc97dd557c73ac7620eb5e4fb8fb3237382c3a618448f1`.
Its Windows MSYS2 build is in `results/release/applications.zip` under
`build/release/ecosystem-runner/xcal-rv32.exe`. A different host build
changes that digest. To collect a separate study with a different runner,
regenerate its public control first. The supplied scripts deliberately
reject mixing those counts.

`FLINT_PREFIX` contains the cross-built static archives of FLINT 3.6.0,
MPFR 4.2.2 and GMP 6.3.0 and corresponding headers. `MATRICES` points to
the directory containing `bcsstk01.tar.gz` and `bcsstk04.tar.gz` from
[HB/bcsstk01](https://sparse.tamu.edu/HB/bcsstk01) and
[HB/bcsstk04](https://sparse.tamu.edu/HB/bcsstk04). The sparse script
verifies the decompressed Matrix Market hashes. It now loads the same
fresh software and custom1 binaries as the CLI cycle tests. The checker
compares each recorded ELF digest to the corresponding archived CLI file.

```sh
python study/area.py
python study/models.py
python study/rtl.py
python study/layers.py
python study/sparse.py "$MATRICES"
python study/public.py build "$FLINT_PREFIX"
python study/public.py run "$ISS"
python study/mixed.py "$FLINT_PREFIX"
python study/measure.py "$ISS"
python study/tune.py "$ISS"
python study/measure.py rtl
python study/small.py build/controls/software "$VERILATOR_ROOT/include"
python study/pair.py build/candidate/small "$FLINT_PREFIX"
```

Use the following commands in a disposable checkout to **replace** the
current evidence after a successful fresh run. The package includes raw
outputs and logs, selected ELF files, per-seed resource and clock fields,
test receipts and reference bounds. The raw net timing paths, transient
object files and large FLINT binaries are excluded. The source and build
scripts generate them. Rebuilding with other tools can change hashes and
timing. Keep the results of independent machines separate.

```sh
python study/package.py
python tools/check_calculus.py --current --write
python tools/check_calculus.py
```

## Reading the raw data

| Directory | Meaning |
|---|---|
| `mpfr` | `xcal` and `genz` use standard T4. The latter uses 48 guard bits. `gN` selects another MPFR guard. Exit 6 rejects the requested width. |
| `small` | MinSizeRel and LTO. `b_i` denotes Genz precision and index. `mixed-i` denotes a 128-bit mixed expression. |
| `public` | `x` denotes Xcal and `a` denotes the analytic FLINT client. Filenames encode index, bits, calls and extra bits. General FLINT receipts live in the original performance archive. |
| `mixed` | `s`, `o`, `f` and `t` denote software, previous library, FLINT and FLINT with ROM rules. `r` and `h` denote standard and extended T4. |
| `rtl` | `soft`, `imac` and `auto` are three distinct CPU configurations. `boundary.log` records the native product test exit and counters. |
| `layers` | `S0` and `H0` use control methods, `S1` and `H1` use optimized methods. The selector changes one byte per CPU. |
| `sparse`, `routes` | Paired sparse vectors and residuals, plus five designs and three routing seeds. |

The arrays in [MIXED](../../docs/MIXED.csv) and
[COMPARISON](../../docs/COMPARISON.csv) use zero-based indices. Read
`flint_best` and `flint_rom_best` for the tuned mixed cold results.
`best` in [GENZ_T4](../../docs/GENZ_T4.csv) is the minimum valid MPFR
cycle count. `best` in COMPARISON is the cheaper FLINT method.
The [report](../../docs/REPORT.md) gives the denominator for every ratio.
