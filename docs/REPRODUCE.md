> Start with the [current reproduction steps](../xcal/study/README.md). The build and toolchain notes below also describe the frozen f98339e benchmark pipeline. Use that commit to regenerate its four original archives.

# Build and reproduce

Commands below run from `xcal/`. On Windows, host programs and simulators
have an `.exe` suffix. The numerical library has no Python dependency;
Python and its test requirements supply independent development oracles.

## Toolchain

The release uses GCC 15.2.0 for RV32, Java 21, sbt 1.13.1, Scala 2.13.18,
Chisel 7.16.0, firtool 1.160.0 and Verilator 5.055. FPGA experiments use Yosys
with the slang frontend and nextpnr-ecp5. Complete invocation arguments and
source/executable hashes are retained in the release archives.

Set `RISCV_CC` to the cross compiler and put its bin directory on PATH.
`JAVA`, `SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT` and `CXX` select installed
hardware tools. Without `SBT_LAUNCH`, the builder invokes `sbt` on PATH.
`VERILATOR_ROOT` points to the installation containing `include/verilated.h`.
The native library compiler is selected through `CC` or CMake.

## Complete release workflow

On Linux, after installing the toolchain, Python requirements and pinned RV32 FLINT,
one entry point builds the libraries and CPU, runs the complete numerical,
upstream, application and hardware suites, measures both comparison layers,
and packages the evidence:

```sh
python tools/reproduce_release.py \
  --rv32emu /path/to/dedicated-rv32emu \
  --mycpu /path/to/fresh-pinned-mycpu \
  --bootcamp /path/to/fresh-pinned-bootcamp \
  --flint-prefix /path/to/rv32-installed \
  --flint-source /path/to/flint-3.6.0/examples/integrals.c
```

The upstream checkout revisions are in `integrations/mycpu/sources.json`;
the regression step applies the published reconstruction patches to those
dedicated checkouts. `--dry-run` prints the commands without changing files.
`--stage build`, `validate`, `compare` or `package` reruns a selected stage;
`--jobs` controls concurrent numerical backends. Logs live under
`build/release/logs`. Published benchmark source fixtures are reused as
hash-checked inputs; all numerical outputs and timings are executed anew.

On Windows set `XCAL_NATIVE_BIN` to the UCRT/MinGW bin directory and
`XCAL_MSYS_BIN` to the MSYS POSIX bin directory. These select each subprocess's
runtime independently. The upstream MyCPU regression uses the Linux recipe
below; the release also retains the equivalent Windows transport run.
The individual commands below are useful when changing one component.

## Published evidence and host build

```sh
python tools/check_calculus.py
python tools/gauss_tables.py
python -m pip install -r requirements-test.txt
cmake -S . -B build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build build/library-host --parallel 4
ctest --test-dir build/library-host --output-on-failure
python tools/test_calculus.py --exe build/library-host/xcal --output build/host.json
python tools/test_integrals.py --exe build/library-host/xcal \
  --pieces build/library-host/piecewise-integral --output build/integrals.json
python tools/test_roots.py --exe build/library-host/xcal --output build/roots.json
python tools/test_public_modes.py --exe build/library-host/xcal \
  --split-exe build/library-host/split-integral --output build/modes.json
python tools/test_heat_pipeline.py --exe build/library-host/heat-pipeline --output build/heat.json
python tools/test_install.py --library-build build/library-host
```

The archive audit uses standard Python integers and Fractions and does not
execute archived binaries. Fresh tests execute the newly compiled program.
An independent installed-package consumer checks that public headers and the
single `Xcal::xcal` target are sufficient.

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
The 97-integral and 154-root T4 release runs use `--bits 128`; all their cases
also run at 512 bits on the host and AXI target.

The primary QUADPACK mode suite accepts `--workers N` to run independent target
processes concurrently. `--resume` retains completed executions only when the
target, simulator, numerical sources and inputs match; every retained output
is checked again against the independent reference and requested full width.

The [upstream test recipe](../xcal/integrations/mycpu/tests/README.md)
reconstructs fresh pinned course checkouts and runs their unchanged assertions.
It includes M arithmetic, CSRs, three T4 variants, random instruction programs,
delayed-memory tests and XACC forwarding/redirect cases. Linux is the portable
upstream test environment. Recorded Windows process-transport adaptations are
included with the raw test evidence; they change host pipes and paths, not RTL
or expected results.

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
solver executes RISC-V instructions; AXI transactions clock the actual RTL.
`XCAL_RV32` and `XCAL_AXI` counters remain separate.

On Windows, upstream rv32emu requires MSYS2 POSIX tools. Set `ECOSYSTEM_CC`
and `ECOSYSTEM_CXX` separately from the native MinGW/UCRT compiler. Put the
matching runtime directory first on PATH when executing each simulator; mixing
the two runtime DLL families can prevent a program from starting. The upstream
build also requires clang-format 20.

## Public matrices and complete solves

```sh
python tools/fetch_datasets.py
python tools/prepare_sparse.py build/datasets/1138_bus.tar.gz --name 1138_bus --output build/sparse/1138_bus.xcsr
python tools/prepare_sparse.py build/datasets/thermal1.tar.gz --name thermal1 --output build/sparse/thermal1.xcsr
python tools/prepare_sparse.py build/datasets/bcsstk18.tar.gz --name bcsstk18 --output build/sparse/bcsstk18.xcsr
python tools/prepare_sparse.py build/datasets/G2_circuit.tar.gz --name G2_circuit --output build/sparse/G2_circuit.xcsr
python tools/test_file_workflow.py
python tools/test_calculus_hardware.py sparse --library-root build/final \
  --matrices 1138_bus --output build/final/hardware
```

Dataset hashes are checked before format conversion. `test_file_workflow.py`
runs all four complete solves on host, standard RV32 and AXI, then verifies
every row with exact arithmetic and runs corrupted-answer negative controls.
`reproduce_ecosystem.py --full-solves` performs this same workflow; use either
entry point once. The large matrix replays can take hours because millions of
products each drive several simulated bus cycles. That wall time is simulator
overhead plus target work, not physical CPU solve time.

## Public software and hardware competitors

Build the pinned RV32 FLINT dependency using
`tools/build_calculus_competitor.sh`; its commands and hashes are described
in the script. Supply the installed prefix and its original `examples/integrals.c`:

```sh
python tools/benchmark_public.py all --flint-prefix /path/to/rv32-installed \
  --flint-source /path/to/flint-3.6.0/examples/integrals.c --flint-without-lll \
  --runner build/ecosystem/xcal-rv32 \
  --xcal-library build/library-rv32im-software/libxcal.a --output build/public-iss
python tools/benchmark_analytic.py --base build/public-iss \
  --references build/public-iss/results.json --runner build/ecosystem/xcal-rv32 \
  --output build/analytic-iss
python tools/benchmark_mycpu.py --libraries build/final \
  --flint-prefix /path/to/rv32-installed \
  --flint-source /path/to/flint-3.6.0/examples/integrals.c \
  --tuning build/public-iss/results.json --output build/public-t4
python tools/benchmark_analytic.py --base build/public-t4/software \
  --references build/public-iss/results.json --runner build/mycpu/final/software/core \
  --bits 128 --tuning build/analytic-iss/results.json --output build/analytic-t4
python tools/benchmark_exact.py --runner build/ecosystem/xcal-rv32 --libraries build/final
python tools/test_fma.py --runner build/mycpu/final/software/core \
  --library build/final/library-software/libxcal.a --mycpu
python tools/test_public_accumulator.py
python tools/benchmark_hardware.py all --program build/final/library-custom1/xcal.elf
python tools/measure_cpu_physical.py --models build/mycpu/final --output build/mycpu/physical-final
```

`benchmark_exact.py` also needs `build/final/library-rv32emu-software/libxcal.a`:
build it with platform `rv32emu`, backend `software` and `XCAL_RISCV_ARCH=rv32im`.
The public hardware script preserves a placement failure as a result. The
production physical script requires every selected seed to meet 25 MHz.
Yosys needs a sufficiently large process stack for the wide parallel public
accumulator; the source width and device constraints remain unchanged.

## Selecting checks after a change

Expression or interval changes require host contracts, public numerical cases
and target replays. Integer or exact-reduction changes additionally require
product/rounding protocols and full-solve checks. CPU changes require upstream
regression, hazards/context tests, matched cycle replay and physical synthesis.
Documentation changes require links and claim-to-evidence checks.

`archive_calculus.py` collects the explicit current-release artifacts under
`results/release/`; it does not import old result directories. `bind_release.py`
checks identical loadable benchmark images and byte-identical numerical solver
objects when retaining long application measurements. `check_calculus.py`
then validates the published package independently. Run it before publishing.
