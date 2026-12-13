# Certified calculus on MyCPU T4

Xcal takes a real expression at run time and computes an interval
containing its value, integral, derivative or a root. On a processor
without floating-point hardware, both the choice of numerical method
and the cost of multiprecision products affect execution time.

Two experiments separate these effects. On standard T4 with a 1 MiB
memory limit, a specialized MPFR/GMP program leads at 128 bits and Xcal
leads at 512 bits on the Genz set. With the numerical method fixed,
adding XACC to T4 gives a mean **1.471×** cycle reduction across four
2,048-bit calculus tasks. The same unit accumulates binary64 products
for a sparse solver.

[Execution path](ARCHITECTURE.md) · [Numerical arguments](NUMERICS.md) ·
[Commands](EXAMPLES.md) · [Reproduction](../xcal/study/README.md)

## 1. Accuracy and cost

The public integral comparisons use decimal endpoints l and h.
An independent reference interval must fit inside [l,h]. For a nonzero
answer the interval must resolve its sign and satisfy
`h − l ≤ min(|l|, |h|) × 2^(-b)`. The command-line experiments marked
`--both` also require absolute width at most 2⁻ᵇ. The offline checker
reads the endpoints as rational numbers.

All ratios divide the comparator cost by the Xcal cost. A ratio above
one favors Xcal. Each row has equal weight in the geometric mean.
Verilator measures T4 cycles with zero added memory waits unless noted.
The RV32IM experiments count instructions in a pinned rv32emu interpreter.
Both include guest startup, evaluation and output. The 1 MiB T4 model
caps the heap and traps guard-page accesses. The experiments use simulation.
Board latency and power remain unmeasured.

## 2. Software under a hard memory limit

The [Genz table](GENZ_T4.csv) covers six one-dimensional families,
three scales and three positions. Both executables receive the same case
index on standard T4. Xcal parses an expression on the target. The
[dedicated comparator](../xcal/study/genz.c) implements six closed forms
with directed rounding using MPFR 4.2.2 and GMP 6.3.0. Both use GCC 15.2
at `-O3` with separate sections and linker garbage collection.

| Precision | MPFR with 48 guard bits / Xcal | Best valid MPFR / Xcal | Xcal wins | Distinct expressions only |
|---|---:|---:|---:|---:|
| 128 | 0.843× | 0.692× | 10/54 | 0.801×, 10/48 |
| 512 | 1.389× | **1.250×** | **30/54** | **1.484×, 30/48** |

The tuned column gives MPFR the cheapest valid choice of 4, 8, 12, 16,
24, 32, 48 or 64 extra bits for each input. Selection is free. Of 864
MPFR trials, 24 failed the width test. Every input had a valid result.
Family 3 omits the position parameter. The last column counts each
distinct list of integration pieces once.

At 512 bits the family ratios are 2.756, 2.866, 0.319, 1.625, 1.053
and 0.884. Family 3 reduces to a single division in the dedicated
program. A general parser and interval bookkeeping are expensive for
such a short formula. The Xcal image has 592,196 loadable file bytes
versus 410,248 for the MPFR program. The maximum heap increments at
512 bits with MPFR's fixed 48-bit guard are 21,792 and 10,784 bytes.

A separate size-optimized build with `-Os -flto` ran all 108 Genz cases
and 16 mixed integrals at 128 bits in the same 1 MiB model. These
two clients have separate executables. The `small_cycles` columns of
[COMPARISON](COMPARISON.csv) and [MIXED](MIXED.csv) give their costs.

## 3. General integration and the cost of building rules

The [16 mixed expressions](MIXED.csv) include oscillations, a narrow
peak, compositions and near cancellation. Eight were chosen during
development. Eight use four templates with coefficients generated from
seed 20261213. The driver checks that Xcal found no supported primitive
and used quadrature panels. The set measures these expressions at two
precisions.

FLINT 3.6.0 receives compiled callbacks through
[acb_calc_integrate](https://flintlib.org/doc/acb_calc/index.html).
Higher-precision Arb integration provides the reference intervals. This
oracle shares an algorithm with the competing FLINT implementation.
For the first call, FLINT receives the best valid guard of 8, 16 or 32
bits. The near-zero answer at index 8 also needs a stricter stopping
goal at 128 bits.

| RV32IM instructions, geometric mean | 128 bits | 512 bits |
|---|---:|---:|
| Standard FLINT / Xcal, first call | 0.889×, 7/16 | **2.320×, 14/16** |
| FLINT with precomputed nodes / Xcal, first call | 0.230×, 1/16 | 0.430×, 2/16 |
| Standard FLINT / Xcal, incremental | 0.223×, 0/16 | 0.434×, 2/16 |

Xcal ships with certified Gauss rules. Standard FLINT constructs and
caches nodes. To measure the contribution of setup cost, the
[precomputed control](../xcal/study/nodes.c) supplies bounded 640-bit
[Legendre nodes and weights](../xcal/study/rules.py), rounded to the
requested precision. Its fixed-guard runs had zero table misses.
With those nodes available, FLINT leads at both precisions.

Incremental cost is (instructions for three calls − instructions for
one call) / 2, with the same input and process. The guard is 16 bits
except for the sensitive 128-bit case, which uses 32. The standard
FLINT first-call ratios at 512 bits are 2.374× and 2.267× on the two
halves of the set. On the 128-bit mixed set, switching the same Xcal
code from T4 software to XACC gives **1.015×**.

## 4. Public integrals and formula selection

The [63 public cases](COMPARISON.csv) combine Genz with nine FLINT
examples. The [analytic FLINT client](../xcal/tests/benchmark_public_analytic.c)
covers 61 cases, including incomplete gamma functions and reflected
moments. Each supported input gets a cold-run precision sweep.
The last row chooses the cheaper valid FLINT method per input.

| RV32IM first call | 128 bits | 512 bits |
|---|---:|---:|
| General FLINT quadrature / Xcal | 38.140×, 61/63 | 277.470×, 61/63 |
| Best measured FLINT method / Xcal | 0.221×, 1/63 | 0.331×, 0/63 |

The comparison changes sharply because recognizing a primitive avoids
quadrature. In FLINT example 31, Xcal identifies an affine weight and
a trigonometric substitution. It bounds the correction between the
supplied endpoint and the exact reflection point. At 512 bits the
cost is **997,299** instructions. The compiled FLINT identity on [0,π]
takes **91,433**. Example 32 has a rapidly oscillating nonlinear phase
and still takes **54,735,976,714** Xcal instructions.

The `previous` columns and the general FLINT control use
[the reference implementation](https://github.com/dots0101/xcal-riscv/tree/f98339e41d660ae66af673be11f86ac181967da2)
with the same interpreter and reference bounds. Repeated-call results
cover the 61 matched analytic cases. Indices 56 and 62 have first-call
measurements only.

## 5. Separating algorithm and ISA gains

The [four-way experiment](LAYERS.csv) runs two numerical methods on
two CPUs. The control and optimized executables on each CPU differ
in one selector byte in the loadable image. The algorithm ratio uses
standard T4 for both methods. The ISA ratio holds the optimized method
fixed and changes the CPU.

| Task | T4 control | T4 optimized | XACC optimized | Algorithm | ISA | Combined |
|---|---:|---:|---:|---:|---:|---:|
| Gaussian integral, 1,024 bits | 112,044,685 | 8,307,359 | 6,739,652 | 13.49× | 1.23× | 16.62× |
| Reciprocal quadratic, 512 bits | 43,775,186 | 1,121,689 | 1,102,779 | 39.03× | 1.02× | 39.70× |
| Fourth derivative, 2,048 bits | 51,942,828 | 48,551,198 | 33,925,133 | 1.07× | 1.43× | 1.53× |

The Gaussian uses an erf endpoint difference and reduces evaluations
from 131 to two. Completing the square in the quadratic gives an atan
primitive and reduces evaluations from 1,079 to three. Differentiating
exp(sin x) uses Taylor coefficients with sign-aware multiplication.
The fourth task compares interval Newton with bisection for the cube
root of two. Both paths check uniqueness on the initial bracket.

A [separate CLI experiment](ISA.csv) measures three processor configurations.
At 2,048 bits the integer multiply-accumulate (IMAC) core gives **1.092×**
over standard T4. Full XACC adds **1.347×** over IMAC. The total gains
are 1.460× for the Gaussian, 1.516× for the quadratic, 1.431× for the
derivative and 1.479× for the root. At 128 bits the mean is **0.998×**.

The packed product path handles up to 65 words. Carry-propagating IMAC
rows extend the supported operand size to 80 words, accommodating guard
limbs at 2,048 bits. [Boundary tests](../xcal/tests/test_split.c) check
320 products and squares, output canaries and the size limit. Larger
products use the software fallback.

## 6. FPGA resources and sparse systems

[Five complete CPU configurations](AREA.csv) use the same ECP5 target,
25 MHz constraint and three nextpnr seeds. The last column gives the
median post-route clock estimate.

| Complete CPU | TRELLIS_COMB | FF | DSP | MHz |
|---|---:|---:|---:|---:|
| T4 | 6,837 | 1,493 | 4 | 45.09 |
| T4 with integer IMAC | 8,004 | 1,725 | 8 | 45.22 |
| Exact accumulator without IMAC | 12,059 | 2,598 | 13 | 36.86 |
| Full-scan control | 12,550 | 2,687 | 13 | 37.81 |
| XACC | 12,494 | 2,695 | 13 | 37.27 |

Adding IMAC to the exact accumulator costs 435 combinational cells and
zero extra DSPs. The complete extension adds 5,657 cells and nine DSPs
to plain T4. Scaling the 2,048-bit cycle gain by 37.27/45.09 gives an
illustrative **1.22×** speedup before external memory effects.

The [sparse comparison](SPARSE.csv) runs the CLI solver with zero and
two added wait cycles. Four configurations emit byte-identical solution
files per matrix and wait setting. An exact rational check verifies the
backward error threshold of 10⁻⁸. On bcsstk04 without additional waits,
T4 takes 135,564,628 cycles and XACC takes 32,783,259. Disabling trimming
and normalization reuse and scanning all 134 words takes 34,352,645.

A [larger 1138_bus experiment](https://github.com/dots0101/xcal-riscv/blob/f98339e41d660ae66af673be11f86ac181967da2/docs/REPORT.md)
compared XACC with a parallel [Polkadot](https://github.com/fommil/polkadot)
accumulator in the same pipeline. XACC used 12,494 versus 85,453
combinational cells and 1.74% more simulated solve cycles. The parallel
design exceeded device capacity. The configurations differ in context,
flag and integer capabilities. [Earlier segmented designs](https://davidbiancolin.github.io/papers/arith17.pdf)
also support exact accumulation on RISC-V.

## 7. Choosing an implementation

An adjustable expression and occasional high-precision queries favor
a runtime evaluator with precomputed rules. A fixed function may justify
a compiled primitive. Repeated integration can amortize FLINT's setup
cost. For sparse systems, the [heat example](EXAMPLES.md#from-an-integral-to-a-temperature)
shows how an integration bound and an independently checked residual
contribute to a final error bound.

The offline checks cover 434 enclosures, 26 expected rejections and one
estimate on each of host and RV32IM. Other suites cover 154 roots, 97
integrals with six negative controls, 86 public modes and six heat
pipelines. Separate checks exercise 48 shifted reflection intervals
and [71 Borwein integrals](BORWEIN.md). The latter use a mathematical
reduction and are excluded from general quadrature timings.
