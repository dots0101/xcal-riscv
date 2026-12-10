> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Reproducing the December 10 refinement

Run commands from `xcal/`. Rebuild libraries; the original repository contains historical binaries that are not portable across operating systems. Do not use them as fresh build inputs.

## Tools used for the published receipts

* Python 3.14; mpmath 1.3.0, NumPy 2.5.5, SciPy 1.16.3.
* Host GCC/G++ 16.2.0 (MSYS2 UCRT64); xPack RISC-V GCC 15.2.0-1.
* OSS CAD Suite 2026-12-09: Icarus 14 development, Verilator 5.055 development (`v5.054-582-g3b026d650`), Yosys 0.71+220 (`0717fcbab`) with `read_slang`.
* Vendor source pins and SHA-256 lists are in `vendor/*/manifest.json`; licenses remain alongside sources.

Equivalent Linux installations should use their native tool names. The Windows commands and simulator builds were exercised; a clean Linux replay of this refinement has not been performed. A different compiler/frontend version can change cycles, code layout or generic gate counts even when numerical outputs agree.

Set `RISCV_CC`, `RISCV_AR`, `RISCV_NM` to the installed cross-tool names or absolute paths. Set `CC`, `AR`, `NM`, `CXX` for native tools, and `VERILATOR_ROOT` to the installation's `share/verilator` directory. `iverilog`, `vvp` and `yosys` must be discoverable. The suite's DLL directory is needed on Windows; an incompatible compiler DLL found earlier in PATH can make a tool exit without output. Prefer absolute cross-tool paths, and use a coherent native DLL environment for the C++ simulator.

```sh
python -m pip install -r requirements-refinement.txt
python tools/reproduce_refinement.py --synthesis
```

This command rebuilds host and target math, runs independent numerical/RTL tests, compiles 64 target application variants and short multiprecision kernels, builds four clocked Verilator simulators, measures applications and heat scaling, runs CPU tests and synthesis, then checks current source hashes and output parity. It needs a C++ compiler, disk space for generated simulation/netlist files, and time for hardware synthesis. It does not fetch executable toolchains or send data externally.

To inspect already-published receipts without rebuilding:

```sh
python tools/check_refinement.py
```

To repeat one measurement after building:

```sh
python tools/test_core.py build/refine/app7_native.elf --simulator verilator --enable-xacc --json results/refine/heat_repeat.json
python tools/run_refine.py --rtl --simulator verilator --cases 7 --modes native,fma,fma_xsum
```

The second command replaces the aggregate application report with its requested subset. Run the full reproduction command before using `check_refinement.py` or publishing the complete suite again. Raw stdout is binary; use the JSON reports to inspect values and counts.

## Evidence boundaries

`applications_core_verilator.json` is the final 64-run clocked benchmark. `applications_emu.json` contains architectural instruction counts, not cycle estimates. `heat_scaling.json` is the separate three-mesh comparison. `core_synthesis_slang.json` is the same-frontend seven-configuration cost comparison. `synthesis.json` compares the two XACC multiplier configurations with the same native Yosys frontend; do not directly subtract counts across frontends.

`applications_core.json` and `simulator_parity.json` document the earlier pre-review candidate. They establish the simulator calibration for that candidate, not a second complete Icarus replay of all final code. Final Icarus reset/stall/trap tests and unchanged-RTL unit tests are recorded separately. Earlier files outside `results/refine/` remain historical unless identified in the development log as freshly rerun.

The recorded `passed` field does not mean every weak baseline meets the numerical contract: the sequential and plain-FMA cancellation failures are retained with `numerical_tolerance_passed: false`. The suite requires its exact backends to meet the numerical thresholds.

No simulator invocation substitutes Python, SciPy or mpmath for target arithmetic. Host wall-clock simulation time is diagnostic only; reported cycles come from the RTL processor's counter.

## Device implementation, AXI and generated Chisel

After the main refinement command has built the target libraries and reference
application outputs, run:

```sh
python tools/reproduce_hardware.py --physical
```

This adds the AXI bus tests, Chisel/firtool generation and generated-RTL tests,
eight MMIO applications plus two memory-stall variants, an unmodified public
binary64 exact-dot RTL comparison (including the same 31/63/127-point heat
ELFs), and same-device full-CPU mapping/routing.
It preserves failures and competing wins. The physical reports use ECP5
LFE5U-85F/CABGA756, speed grade 6, 25 MHz, seeds 1/2/3; the full timing paths
and logs are archived losslessly. External-memory timing is not constrained.

Additional tools are nextpnr-ecp5 `0.11.1-147-g4a262a28`, Java 21, sbt 1.13.1,
Scala 2.13.18, Chisel 7.16.0 and firtool 1.160.0. The Chisel project fetches
its pinned Maven dependencies on the first build. See its
[integration instructions](../xcal/integrations/mycpu/README.md) for launcher
and cache variables. The public course bundle is pinned at
`cac8a96ce4a35c8754f85b6d3858fe428bfb78c3`.

On Windows, the OSS CAD DLL directory must precede conflicting compiler DLLs
for Yosys/nextpnr, whereas the C++ simulators need their native compiler DLLs.
The orchestrator accepts `XCAL_CAD_PATH` and `XCAL_HOST_PATH` as PATH prefixes
for those two phases. For example, set the first to
`<oss-cad-suite>/lib;<oss-cad-suite>/bin` and the second to the native UCRT64
compiler's `bin` directory. Supply the cross compiler through `RISCV_CC`.
Use a writable `TEMP`/`TMP` directory for ABC.

The public parallel binary64 unit exceeds two host-tool limits: Windows
Yosys's default stack reserve, and the native Verilog frontend's 4,000-iteration
unroll cap while expanding the ECP5 adder library. `compare_polkadot.py`
sets the latter to 10,000 without skipping any checks. On Windows:

```sh
python tools/windows_yosys_stack.py <oss-cad-suite>/bin/yosys.exe
```

Set `YOSYS` to the resulting `yosys-stack64.exe`. The helper preserves the
original executable and changes only the PE stack-reserve field in a copy,
recording both hashes. Linux users can use `ulimit -s 65536`. This changes
neither RTL nor synthesis algorithms.

To validate published source hashes, archives and application-output parity
without installed CAD tools or generated build files:

```sh
python tools/check_refinement.py
python tools/check_hardware.py
```

The second checker retains Polkadot's signaling-NaN flag differences and
physical timing failures as measured outcomes; it does not relabel them as
successful equivalence or timing closure.

## Current external applications, scalar FPU and V4

The current result is [OPTIMIZED_APPLICATIONS.md](OPTIMIZED_APPLICATIONS.md).
After `reproduce_refinement.py` has freshly built the reference applications,
download the MatrixMarket archives from the official pages for
[1138_bus](https://sparse.tamu.edu/HB/1138_bus),
[thermal1](https://sparse.tamu.edu/Schmid/thermal1) and
[bcsstk18](https://sparse.tamu.edu/HB/bcsstk18), placing them in
`xcal/build/datasets/<name>.tar.gz`. Their pinned SHA-256 values are in
`results/sparse/engineering.json`; the orchestrator checks them before running.

```sh
python tools/reproduce_optimized.py --physical --plan
python tools/reproduce_optimized.py --physical
```

The first command only prints the ordered commands. The second rebuilds the
current target math, standalone host solver, engineering cases, original RTL
baselines, all scalar/exact CPU variants, independent tests, complete solves,
eight-application suite and three-seed physical flows, then archives and checks
the results. Its individual commands were exercised in this development run;
the complete orchestration has a validated dry-run plan, not a second claimed
clean-room replay. Omit `--physical` only when reusing physical receipts whose
source hashes still match. A changed source or tool-generated core requires a
fresh physical run before the final checker can pass.

Use `XCAL_CAD_PATH` for the coherent Yosys/nextpnr/Icarus DLL environment and
`XCAL_HOST_PATH` for the C++ simulator environment. `CXX` may be an absolute
compiler path. `VERILATOR_ROOT` is required. Keep the earlier `YOSYS` stack
setting for this Windows flow. Runtime binaries are generated locally and
are not supplied as pretrusted Windows executables.

For a quick source-only verification of the published current evidence:

```sh
python tools/check_sparse.py
python tools/check_optimized.py
```

The current checker opens archived ELF/output bytes, verifies their hashes
against execution receipts, checks added upstream sources by Git blob ID,
recomputes all 1,138 residual rows using Python Fraction, checks all exact
solutions bit-for-bit, and validates all three seeds for the matched physical
configurations. It needs only the Python standard library, not CAD tools,
SciPy or a local `build/` directory. Rebuilding the hardware is a separate,
more expensive verification operation.

### Why a full replay takes time

The processor is simulated clock by clock. One exact software competitor
executes roughly three billion simulated cycles, taking about 20–25 minutes
on the development host; V4 takes roughly three minutes. These host durations
depend on machine load and are not RISC-V execution times. Hardware mapping
and three placement/routing seeds add further independent work. Every command
writes a result or fails explicitly; the final checker requires the complete
set, including slower competitors and memory-wait experiments.
