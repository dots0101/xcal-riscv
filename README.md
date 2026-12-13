# Xcal

Xcal is a C library for calculus and sparse linear systems on the
five-stage MyCPU T4 RISC-V processor. Its command-line program accepts
an expression at run time, computes an interval containing the result
and checks that the interval is narrow enough for the requested precision.
The same program runs on a desktop for testing.

[中文導讀](docs/CURRENT_GUIDE_ZH_TW.md) · [Examples](docs/EXAMPLES.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Measurements](docs/REPORT.md) ·
[Reproduction](docs/REPRODUCE.md) · [Development log](docs/DEVELOPMENT.md)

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

The first two commands evaluate a fourth derivative and enclose a fixed
point. The third returns π/2. Multiply its integrand by sinc(x/3),
sinc(x/5) and factors with increasing odd denominators. The answer first changes
when the denominator reaches 15. With an extra cosine the first change
occurs at 113. Run the [Borwein experiment](docs/BORWEIN.md) to see a
relative difference of about 1.48 × 10⁻¹³⁸.

The heat example turns integrals into a load vector, solves a sparse
system and bounds the error in the discrete temperature. The
[command guide](docs/EXAMPLES.md) includes the Matrix Market files for
a two-node system and explains how to check a saved solution.

## Where the cycles go

A mathematical simplification can remove most of the arithmetic. The
optional XACC instruction extension reduces the cost of the remaining
large integer products. It also provides exact sums of binary64 products
for the sparse solver.

For the same Gaussian integral at 1,024 bits, a
[controlled simulation](docs/LAYERS.csv) gives the following breakdown.

| Method and CPU | T4 cycles | Gain over preceding row |
|---|---:|---:|
| General quadrature on standard T4 | 112,044,685 | — |
| Error-function primitive on standard T4 | 8,307,359 | 13.49× |
| Same primitive with XACC | 6,739,652 | 1.23× |

In a separate 1 MiB simulation on **standard T4**, Xcal used fewer
cycles in 30 of 54 Genz cases at 512 bits than a dedicated MPFR/GMP
implementation tuned per input. The geometric mean ratio was 1.25×.
At 128 bits MPFR led. The [report](docs/REPORT.md) covers the controls,
the hardware cost and the cases where compiled FLINT formulas win.

## Use the library or check the measurements

* [Library and source map](xcal/README.md) covers CMake installation,
  expression ownership, callback interfaces and the accelerator backends.
* [Numerical methods](docs/NUMERICS.md) explains error bounds, endpoint
  transformations, quadrature and convergence tests.
* [Instruction specification](xcal/XACC_SPEC.md) covers register operands,
  exact accumulation, carry and processor state.

To check the published intervals and recompute the tables with Python
3.11 or later, run `python xcal/tools/check_calculus.py`. This offline
check needs only the standard library. The [experiment guide](xcal/study/README.md)
lists the additional tools for fresh simulations.
