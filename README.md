# Xcal: certified calculus on MyCPU T4

Xcal evaluates expressions, differentiates, integrates finite and improper
integrals, computes Cauchy principal values and encloses bracketed roots.
One C library also provides exact binary64 reductions, sparse symmetric
positive-definite solving and residual certification. The complete numerical
computation runs on RISC-V.

The production processor is the course's five-stage **MyCPU T4**. Its optional
**XACC** unit shares arithmetic between exact binary64 dot products and
arbitrary-precision integer multiplication. Software and extended-CPU builds
use the same algorithms, interfaces and accuracy requirements.

## What changes the cost of an integral?

At 1,024 bits, integrating exp(−x²) on [0,1] takes **112,044,764** simulated
cycles with general quadrature on T4. Recognizing the Gaussian lowers that
to **8,307,455**. Running the same method with XACC lowers it to **6,739,748**.
The [four-way experiment](docs/LAYERS.csv) isolates **13.49×** from the method
and **1.23×** from instructions, or **16.62×** together.

On a **1 MiB** T4 model without XACC, the runtime expression engine takes
fewer cycles in **30 of 54** 512-bit Genz cases than a dedicated, directed
MPFR/GMP implementation with per-input precision tuning. The geometric mean
of MPFR cycles divided by Xcal cycles is **1.25×**. MPFR leads at 128 bits
and has a smaller image. The [report](docs/REPORT.md) includes the stronger
FLINT analytic control, 16 expressions without primitives, and failure cases.

The same hardware also serves sparse systems. In the
[original complete 1138_bus solve](docs/BASELINE_REPORT.md), T4+XACC uses
**85.38% fewer ECP5 combinational cells** than T4 with a parallel Polkadot
accumulator for **1.74% more simulated cycles**. Only the XACC configuration
of this pair fits the target device. No board timing is claimed.

[Final review](docs/FINAL_REVIEW.md) · [Current report](docs/REPORT.md) · [Numerical arguments](docs/NUMERICS.md) ·
[Run the experiments](xcal/study/README.md) · [Development log](docs/DEVELOPMENT.md)

## Build and use

```sh
cmake -S xcal -B xcal/build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/library-host --parallel 4
ctest --test-dir xcal/build/library-host --output-on-failure
xcal/build/library-host/xcal integrate 'exp(-x*x)' 0 1 128 --both
xcal/build/library-host/xcal integrate 'log(x)/sqrt(x)' 0 1 128 --both
xcal/build/library-host/xcal integrate 'sin(x)/x' 0 inf 128 --both
xcal/build/library-host/xcal pv 'exp(x)' -1 1 0 128 --both
xcal/build/library-host/xcal root 'x^3-2' 1 2 128 --both
xcal/build/library-host/xcal differentiate 'log(x)' 1e-100 128 1 --relative
```

On Windows, use `xcal.exe`. Each successful enclosed result returns outward
lower and upper bounds. `--both` requires their full width to satisfy both
absolute and relative accuracy at the requested bit count. Other policies are
`--absolute`, `--relative` and mixed accuracy. Use `--estimate` on commands
that support estimates. Differentiation and weighted
integration require enclosures. Conflicting mode or accuracy options fail.

Install `libxcal.a` and its public headers with `cmake --install`. A consumer
uses `find_package(Xcal CONFIG REQUIRED)` and links `Xcal::xcal`.
The [C example](xcal/examples/enclosed_client.c) demonstrates ownership and
error handling. Python, FLINT and SymPy supply reference results. Target
programs use pinned libbf/musl sources and a bare-metal C runtime.

## Read and reproduce

- [中文導讀](docs/CURRENT_GUIDE_ZH_TW.md): functions, examples and architecture.
- [English report](docs/REPORT.md): mathematical mechanisms and measured results.
- [Reproduction](docs/REPRODUCE.md): host, RISC-V, RTL and physical-design commands.
- [Baseline benchmarks](docs/PUBLIC_BENCHMARK.md): coverage, fairness and competitors.
- [Development](docs/DEVELOPMENT.md): design decisions and verification.
- [Instruction specification](xcal/XACC_SPEC.md) and [MyCPU integration](xcal/integrations/mycpu/README.md).

```sh
python xcal/tools/check_calculus.py
python xcal/tools/gauss_tables.py
```

The release audit verifies source hashes, executable identities, full outputs,
numerical certificates and physical reports without running target executables. It runs the pinned Python checkers from the archived source snapshots.
Fresh execution instructions are in the reproduction guide.

## Repository layout

```text
docs/                         report, guide and reproduction
xcal/include/                 installed public C interfaces
xcal/src/calculus/             expressions, intervals, quadrature and roots
xcal/src/binary64/             binary64 calculus and vector operations
xcal/src/linalg/               sparse solving and residual certificates
xcal/src/reduction/            exact reductions and shared integer kernels
xcal/src/internal/             private arithmetic interfaces
xcal/integrations/mycpu/       production T4, runtime and reconstruction tests
xcal/integrations/rv32emu/      official-ISS runtime and AXI adapter
xcal/rtl/                      shared XACC unit and AXI transport
xcal/vendor/                   pinned production dependencies and licenses
xcal/benchmarks/               pinned comparison implementations
xcal/tests/                    numerical and hardware contracts
xcal/tools/                    build, experiment and independent audit tools
xcal/data/                     public corpus definitions and data pins
xcal/results/release/          current release evidence
```

The heat-source example connects enclosed integration to a sparse solve and a
discrete forward-error bound. Public SuiteSparse applications cover power,
thermal, structural and circuit matrices, including 150,102 unknowns. Their
complete solves run on official rv32emu with the actual Chisel/AXI unit;
clocked T4 experiments separately measure CPU cycles.
