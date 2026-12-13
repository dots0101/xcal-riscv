# Reproducing the MyCPU T4 experiments

## Check the published results

From `xcal/` run these commands with Python 3.11 or later and assertions
enabled. Both use only the standard library.

```sh
python study/test_verify.py
python tools/check_calculus.py
```

The first command tests the checker with deliberately inconsistent records.
The second verifies the Borwein table, unpacks [measurements.zip](measurements.zip)
in a temporary directory, checks the [source hashes](sources.json)
and compares seven regenerated tables to the files in `docs/`.
It reads the saved measurements and reference intervals as data. It also
reconstructs the elementary constants and sparse residuals using rational
arithmetic. A successful run ends with `XCAL_MEASUREMENTS_VERIFIED`.
The [root timing supplement](../../docs/ROOTS.md) uses the same selector
clients and adds a separate CSV with its own replay instructions.

| File | Responsibility |
|---|---|
| [contracts.py](contracts.py) | Numerics, rejection codes, heat error bounds and host/guest agreement |
| [verify.py](verify.py) | Processor counters, image comparisons, per-input ratios and CSV output |
| [controls.py](controls.py) | Shared inputs for simulation and reference methods |
| [package.py](package.py) | Measurement files, image hashes and source manifest |

## Prepare a fresh run

Regenerating the references runs numerical oracles and simulators. See
the [build guide](../../docs/REPRODUCE.md) for the toolchains.
[controls.zip](../data/controls.zip) contains six fixed inputs shared
by the scripts. Two emitted T4 designs define the software and XACC
cores. Two guest headers, one public results file and an RV32IM library
provide the comparison inputs. The Genz clients select a compiled-in case by index. Xcal parses its
expression text on target. The host keeps the reference intervals.

To check the six inputs against their original bytes in a full Git
clone, run `python study/controls.py`. The interpreter measurements
require the same instrumented rv32emu executable used for the public
control. Its SHA-256 is
`06516e9a059035d405dc97dd557c73ac7620eb5e4fb8fb3237382c3a618448f1`.
On Windows, `python study/controls.py --extract-runner` also writes
that MSYS2 executable to `build/controls/xcal-rv32.exe` from the
pinned Git revision. Set `ISS` to its absolute path. A different
runner requires a new [public control](../tools/benchmark_public.py)
before combining instruction counts.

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
python tests/test_examples.py --exe build/candidate/host/xcal
python tools/test_install.py --library-build build/candidate/host
python tools/gauss_tables.py
python tools/generate_constants.py --check
python tools/test_calculus.py --runner "$ISS" --exe build/candidate/iss/xcal.elf --output build/candidate/iss-test.json
```

`FLINT_PREFIX` contains the cross-built static archives of FLINT 3.6.0,
MPFR 4.2.2 and GMP 6.3.0 and corresponding headers. `MATRICES` points to
the directory containing `bcsstk01.tar.gz` and `bcsstk04.tar.gz` from
[HB/bcsstk01](https://sparse.tamu.edu/HB/bcsstk01) and
[HB/bcsstk04](https://sparse.tamu.edu/HB/bcsstk04). The sparse script
verifies the decompressed Matrix Market hashes. It loads the same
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
python tools/check_calculus.py --write
python tools/check_calculus.py
```

## Reading the raw data

| Directory | Meaning |
|---|---|
| `mpfr` | `xcal` and `genz` use standard T4. The latter uses 48 guard bits. `gN` selects another MPFR guard. Exit 6 rejects the requested width. |
| `small` | MinSizeRel and LTO. `b_i` denotes Genz precision and index. `mixed-i` denotes a 128-bit mixed expression. |
| `public` | `x` denotes Xcal and `a` denotes the analytic FLINT client. Filenames encode index, bits, calls and extra bits. The general FLINT results are in `public.json` inside the control archive. |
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
