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

On a complete public 1,138-unknown power-network solve, XACC reduces T4 cycles
from **1,833,918,934 to 520,254,884**, a **3.53×** speedup with identical outputs.
The software build alone is **1.14×** faster than the strongest tested public
xsum/TwoProduct adaptation on the same T4; XACC raises the combined gain to
**4.01×**.
Against the public parallel Polkadot accumulator in the same T4, it uses
**85.38% fewer ECP5 logic cells** for **1.74% more solve cycles**. T4+XACC uses
12,494 logic cells and routes above 25 MHz in three seeds; the parallel
configuration requires 85,453 and exceeds the selected device's capacity.

The [report](docs/REPORT.md) explains the digit-based accumulator, shared
multiplier, accuracy proofs and measured tradeoffs. The
[public comparison](docs/PUBLIC_BENCHMARK.md) includes stronger analytic FLINT
baselines, complete case tables and public-source eligibility criteria.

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
```

On Windows, use `xcal.exe`. Each successful enclosed result returns outward
lower and upper bounds. `--both` requires their full width to satisfy both
absolute and relative accuracy at the requested bit count. Other policies are
`--absolute`, `--relative` and mixed accuracy. `--estimate` selects an estimate.

Install `libxcal.a` and its public headers with `cmake --install`. A consumer
uses `find_package(Xcal CONFIG REQUIRED)` and links `Xcal::xcal`.
The [C example](xcal/examples/enclosed_client.c) demonstrates ownership and
error handling. Python, FLINT and SymPy are development oracles; target
programs use pinned libbf/musl sources and a bare-metal C runtime.

## Read and reproduce

- [中文導讀](docs/CURRENT_GUIDE_ZH_TW.md): functions, examples and architecture.
- [English report](docs/REPORT.md): mathematical mechanisms and measured results.
- [Reproduction](docs/REPRODUCE.md): host, RISC-V, RTL and physical-design commands.
- [Public benchmarks](docs/PUBLIC_BENCHMARK.md): coverage, fairness and competitors.
- [Development](docs/DEVELOPMENT.md): design decisions and verification.
- [Instruction specification](xcal/XACC_SPEC.md) and [MyCPU integration](xcal/integrations/mycpu/README.md).

```sh
python xcal/tools/check_calculus.py
python xcal/tools/gauss_tables.py
```

The release audit verifies source hashes, executable identities, full outputs,
numerical certificates and physical reports without executing archived programs.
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
