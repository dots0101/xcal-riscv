# Xcal on MyCPU T4

Xcal is a C library for high-precision calculus and sparse linear systems.
Its optional RISC-V extension, **XACC**, lets the five-stage MyCPU T4
use one 53 × 53 multiplier for two jobs. The calculus routines build
long integer products. The matrix routines accumulate exact binary64
products and round the sum once.

[中文導讀](docs/CURRENT_GUIDE_ZH_TW.md) · [Examples](docs/EXAMPLES.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Measurements](docs/REPORT.md) ·
[Reproduction](docs/REPRODUCE.md) · [Development log](docs/DEVELOPMENT.md)

```mermaid
flowchart TD
    A["Xcal · C API and command line"]
    A --> B["Calculus<br/>integrals, derivatives, roots"]
    A --> C["Linear algebra<br/>matrix products, sparse solves, residuals"]
    B --> D["Multiprecision integers<br/>32-bit words"]
    C --> E["Exact dot products<br/>binary64 inputs"]
    D --> F["XACC on T4 · shared 53 × 53 multiplier"]
    E --> F
    F --> G["IMAC<br/>low word and carry"]
    F --> H["4,288-bit accumulator<br/>integer words or rounded result"]
```

The diagram follows the native instruction path. The same API also runs
in software on standard RV32 and on a desktop. The
[heat example](docs/EXAMPLES.md#from-an-integral-to-a-temperature) uses
both branches in a single application. It integrates a heat source, solves
a sparse system and bounds the error in the discrete temperature.

## Build and run

Use CMake 3.20 or later and GCC or Clang. Run these commands from the
repository root. On Windows, use a MinGW toolchain and add `.exe` to
native program names. Multi-configuration generators place executables
in a configuration subdirectory.

```sh
cmake -S xcal -B xcal/build/host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/host --parallel 4
ctest --test-dir xcal/build/host --output-on-failure
xcal/build/host/xcal integrate 'exp(-x*x)' 0 1 128 --both
```

The last command integrates the Gaussian on [0,1]. The bounds both start
with `0.74682413281242702539`. The number 128 specifies accuracy in bits.
The difference between the upper and lower bounds must satisfy both
the absolute and relative tests. Xcal checks the printed decimal bounds
again before returning them.

## Try another problem

```sh
xcal/build/host/xcal differentiate 'exp(sin(x))' 0.125 128 4 --both
xcal/build/host/xcal root 'cos(x)-x' 0 1 128 --both
xcal/build/host/xcal integrate 'sin(x)/x' 0 inf 128 --both
xcal/build/host/heat-pipeline 5 'exp(-x*x)'
```

The first two commands compute a fourth derivative and enclose a fixed
point. The third encloses π/2. Multiplying the integrand by successive
sinc factors leads to the [Borwein experiment](docs/BORWEIN.md). A Fourier
reduction lets Xcal resolve a relative change of about 1.48 × 10⁻¹³⁸.

The last command solves a heat problem with 31 interior temperatures.
For a smaller linear system, [import a two-node matrix](docs/EXAMPLES.md#solve-a-matrix-and-check-the-saved-answer)
and verify the solution from disk.

## Where the cycles go

For the Gaussian integral above at 1,024 bits, the
[controlled T4 experiment](docs/LAYERS.csv) changes one thing at a time.

| Method and processor | Simulated cycles | Speedup over preceding row |
|---|---:|---:|
| General quadrature on T4 | 112,044,685 | — |
| Error-function primitive on T4 | 8,307,359 | 13.49× |
| Same primitive on T4 with XACC | 6,739,652 | 1.23× |

The balance depends on the workload. On [154 root problems](docs/ROOTS.md)
at 128 bits, interval Newton with bisection fallback gained **2.074×**
over bisection on T4. XACC added **1.014×**. On two
[stiffness matrices](docs/SPARSE.csv), enabling XACC with the same
solver gained **3.19×** and **4.14×** with zero extra memory waits.

## Comparisons with other implementations

The software ratios divide baseline cost by Xcal cost and take a
geometric mean across cases. Each row uses the metric indicated.

| Question | Measured result | Scope |
|---|---|---|
| Can a runtime expression evaluator compete with compiled formulas? | **1.250×** geometric mean cycle speedup over a tuned MPFR/GMP client, 30/54 wins | [One-dimensional Genz integrals](docs/REPORT.md#2-software-under-a-hard-memory-limit), 512 bits, 1 MiB, standard T4. MPFR led at 128 bits. |
| What does precomputing quadrature rules save? | **2.320×** geometric mean instruction ratio against standard FLINT on first calls, 14/16 wins | [General quadrature](docs/REPORT.md#3-general-integration-and-the-cost-of-building-rules), 512 bits, RV32IM. FLINT led with precomputed rules or repeated calls. |
| What does an exact dot product cost in a full solve? | **1.139×** from Xcal software over a TwoProduct + xsum hybrid, then **3.525×** from XACC | [1138_bus at revision f98339e](docs/REPORT.md#power-network-comparison). All four configurations saved identical vectors. |
| What does adding IMAC to the exact unit cost? | **435** extra combinational cells and **0** extra DSP blocks | [ECP5, complete T4](docs/REPORT.md#6-fpga-resources-and-sparse-systems). This compares XACC with the exact accumulator already present. Relative to plain T4 the cost is 5,657 cells and nine DSP blocks. |

On the same [power-network solve](docs/REPORT.md#power-network-comparison),
the full T4 with XACC used **85.38% fewer ECP5 combinational cells**
than T4 with a parallel Polkadot unit, at a cost of **1.74% more
simulated cycles**. The parallel design exceeded device capacity.

The [full report](docs/REPORT.md) includes the cases where compiled FLINT
formulas win and the post-route clock estimates for the designs that fit.
Processor timings are simulations. Board latency and power
remain unmeasured.

## Use the library or check the measurements

* [Library and source map](xcal/README.md) covers CMake installation,
  expression ownership, callback interfaces and the accelerator backends.
* [Numerical methods](docs/NUMERICS.md) explains error bounds, endpoint
  transformations, quadrature and convergence tests.
* [Instruction specification](xcal/XACC_SPEC.md) covers register operands,
  exact accumulation, carry and processor state.

To check the main archive and recompute its seven tables with Python
3.11 or later, run `python xcal/tools/check_calculus.py`. This offline
check needs only the standard library. The [root supplement](docs/ROOTS.md#check-the-ratios)
provides its own calculation. The [experiment guide](xcal/study/README.md)
lists the additional tools for fresh simulations.
