# Build, test and reproduce

Run the following commands from `xcal/`. The native tools require
CMake 3.20 or later and GCC or Clang. The commands assume a
single-configuration generator. On Windows add `.exe` to program names.

## Run the native checks

```sh
cmake -S . -B build/host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build build/host --parallel 4
ctest --test-dir build/host --output-on-failure
python tests/test_examples.py --exe build/host/xcal
python examples/borwein.py --exe build/host/xcal --csv build/borwein.csv
python tests/test_borwein.py --csv build/borwein.csv
```

CMake builds the C library, CLI and example clients. The first Python
test runs the [command tables](EXAMPLES.md). The last two commands
regenerate and verify the [Borwein sequences](BORWEIN.md).

## Compare against independent references

Use Python 3.11 or later in a virtual environment compatible with the
pinned packages. Set `CC` to the C compiler used for the library when
checking the installed package.

```sh
python -m pip install -r requirements-test.txt
python tools/test_calculus.py --exe build/host/xcal --output build/calculus.json
python tools/test_reflection.py --exe build/host/xcal
python tests/test_borwein.py --exe build/host/xcal
python tools/test_integrals.py --exe build/host/xcal --pieces build/host/piecewise-integral --output build/integrals.json
python tools/test_roots.py --exe build/host/xcal --output build/roots.json
python tools/test_public_modes.py --exe build/host/xcal --split-exe build/host/split-integral --output build/modes.json
python tools/test_heat_pipeline.py --exe build/host/heat-pipeline --output build/heat.json
python tools/test_install.py --library-build build/host
python tools/gauss_tables.py
python tools/generate_constants.py --check
```

The numerical scripts compare printed decimal endpoints with reference
intervals. The installation test builds an independent consumer.
[The CI workflow](../.github/workflows/evidence.yml) also exercises
binary64 math, dual numbers, vector operations and AVX2 compatibility.
It runs the [oracle tests](../xcal/tests/test_highprec.py) and checks
for memory errors and undefined behavior with GCC and Clang.

## Check or regenerate the performance tables

`python tools/check_calculus.py` checks the published measurements
offline. To rerun the measurements, follow the [study recipe](../xcal/study/README.md)
in a separate checkout. That recipe uses `build/candidate` for clients
and `build/controls` for the five CPU models. It documents the exact
inputs for the Genz, mixed, public, sparse and FPGA experiments.

## Hardware toolchain

The reference setup uses GCC 15.2.0 for RV32, Java 21, sbt 1.13.1, Scala 2.13.18,
Chisel 7.16.0, firtool 1.160.0 and Verilator 5.055. FPGA experiments use Yosys
with the slang frontend and nextpnr-ecp5. The [experiment scripts](../xcal/study/README.md)
contain the synthesis and simulation commands.

Set `RISCV_CC` to the cross compiler and put its bin directory on PATH.
`JAVA`, `SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT` and `CXX` select installed
hardware tools. Without `SBT_LAUNCH`, the builder invokes `sbt` on PATH.
`VERILATOR_ROOT` points to the installation containing `include/verilated.h`.
The native library compiler is selected through `CC` or CMake.

## Complete MyCPU T4 execution

```sh
python tools/build_cpu.py --output build/mycpu/final
cmake -S . -B build/final/library-software -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_PLATFORM=mycpu -DXCAL_BACKEND=software
cmake --build build/final/library-software --parallel 4
cmake -S . -B build/final/library-custom1 -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_PLATFORM=mycpu -DXCAL_BACKEND=custom1
cmake --build build/final/library-custom1 --parallel 4
build/mycpu/final/software/core build/final/library-software/xcal.elf \
  integrate 'exp(-x*x)' 0 1 128 --both
build/mycpu/final/xacc/core build/final/library-custom1/xcal.elf \
  integrate 'exp(-x*x)' 0 1 128 --both
python tools/test_calculus_hardware.py core --library-root build/final \
  --output build/final/hardware
python tools/test_calculus_hardware.py context --output build/hardware-protocol
python tools/test_calculus_hardware.py multipliers --output build/hardware-protocol
python tools/test_calculus_hardware.py dispatch --output build/hardware-protocol
```

The CMake platform selects the T4 startup and trap handler. Both variants use
RV32IM_Zicsr and the same scalar algorithms. The simulator's `CORE_RESULT`
contains CPU cycles, retired instructions and operation counts. `+memory_wait=N`
applies matched memory delays. `+max_cycles=N` is a simulation work limit.

To run a numerical corpus on T4, add `--runner build/mycpu/final/software/core`
to the host command and replace its executables with `library-software/*.elf`.
Use the `xacc` simulator and `library-custom1` for native extension tests.
Long tests can pass `--runner-arg=+max_cycles=1000000000000` and a host timeout.

The [upstream tests](../xcal/integrations/mycpu/tests/README.md)
exercise arithmetic, CSRs, forwarding, redirects and delayed memory.
Use dedicated checkouts at the revisions listed in
[sources.json](../xcal/integrations/mycpu/sources.json).

## Official rv32emu and actual Chisel/AXI

```sh
python tools/reproduce_ecosystem.py --rv32emu /path/to/dedicated-rv32emu
python tools/test_calculus.py --exe build/library-rv32im-software/xcal.elf \
  --runner build/ecosystem/xcal-rv32 --output build/iss.json
python tools/test_calculus.py --exe build/library-rv32im-mmio/xcal.elf \
  --runner build/ecosystem/xcal-rv32 --output build/axi.json
python tools/test_adaptive_target.py --runner build/ecosystem/xcal-rv32
```

The recipe pins rv32emu and its dependencies and rejects modified upstream
checkouts. Target startup, ECALL handling and file I/O are included. The whole
solver executes RISC-V instructions. AXI transactions clock the actual RTL.
`XCAL_RV32` and `XCAL_AXI` counters remain separate.

On Windows, upstream rv32emu requires MSYS2 POSIX tools. Set `ECOSYSTEM_CC`
and `ECOSYSTEM_CXX` separately from the native MinGW/UCRT compiler. Put the
matching runtime directory first on PATH when executing each simulator. Mixing
the two runtime DLL families can prevent a program from starting. The upstream
build also requires clang-format 20.

## Complete sparse applications

After setting up the pinned rv32emu checkout, add `--full-solves` to
`tools/reproduce_ecosystem.py` to fetch the public matrices, check
their hashes and run the host, RV32 and AXI solvers. These runs verify
every solution component and include corrupted-answer controls.
A large AXI simulation can take hours. The [two-node example](EXAMPLES.md#solve-a-matrix-and-check-the-saved-answer)
uses the same file interface for a quick local test.

For a single matrix, `tools/prepare_sparse.py` converts a downloaded
SuiteSparse archive into the XCSR representation consumed by the CLI.
For example, after `python tools/fetch_datasets.py`, run

```sh
python tools/prepare_sparse.py build/datasets/1138_bus.tar.gz --name 1138_bus --output build/sparse/1138_bus.xcsr
build/host/xcal solve build/sparse/1138_bus.xcsr build/answer.mtx jacobi 1e-8
build/host/xcal verify build/sparse/1138_bus.xcsr build/answer.mtx 1e-8
```

## Additional hardware checks

The [ordinary integral and PV regressions](../xcal/tests/test_integral_modes.py)
use the host and RV32IM libraries produced by the rv32emu workflow.
[test_fma.py](../xcal/tools/test_fma.py) checks the target fused multiply-add
against exact rational results.

For a separate comparison, [benchmark_mycpu.py](../xcal/tools/benchmark_mycpu.py)
runs the public FLINT and Xcal clients through the T4 models.
[benchmark_hardware.py](../xcal/tools/benchmark_hardware.py) replaces
the accumulator with Polkadot. [test_public_accumulator.py](../xcal/tools/test_public_accumulator.py)
checks the external datapath's values and flags. Each script accepts
`--help` for its required model and input paths.

## Comparison dependencies

[build_calculus_competitor.sh](../xcal/tools/build_calculus_competitor.sh)
documents the pinned cross-build of FLINT, MPFR and GMP. Point
`FLINT_PREFIX` at the installation directory for the
[study](../xcal/study/README.md). The [comparison implementations](../xcal/benchmarks/README.md)
have separate licenses and build targets.
