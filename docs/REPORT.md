# High-precision calculus and exact dot products on MyCPU T4

Xcal uses two ways to reduce the cost of a numerical problem on an RV32
processor without an FPU. Software can eliminate evaluations by choosing
a different method. XACC accelerates the integer products and exact
reductions left in the computation. The [shared multiplier](ARCHITECTURE.md)
serves both high-precision expressions and binary64 sparse systems.

| Question | Comparison | Where to look |
|---|---|---|
| How competitive is the software? | Standard T4 against six MPFR/GMP formulas, then RV32IM against FLINT | [1 MiB study](#2-software-under-a-hard-memory-limit) · [Quadrature](#3-general-integration-and-the-cost-of-building-rules) · [Public cases](#4-public-integrals-and-formula-selection) |
| Which layer saves cycles? | Change one algorithm or one processor configuration at a time | [Calculus](#5-separating-algorithm-and-isa-gains) · [154 root problems](ROOTS.md) |
| What does the hardware cost? | Five complete T4 configurations, then a parallel accumulator | [ECP5](#6-fpga-resources-and-sparse-systems) · [Power network](#power-network-comparison) |
| What does exact accumulation buy? | Single-rounding matrix references, solution files and residual bounds | [Matrix accuracy](#matrix-accuracy-and-reproducibility) · [Sparse systems](#sparse-systems) |

[Numerical guarantees](NUMERICS.md) · [Commands](EXAMPLES.md) ·
[Replication](REPRODUCE.md) · [Development history](DEVELOPMENT.md)

## 1. Accuracy and cost

The public integral comparisons use decimal endpoints l and h.
A higher-precision reference interval must fit inside [l,h]. For a nonzero
answer the interval must resolve its sign and satisfy
`h − l ≤ min(|l|, |h|) × 2^(-b)`. The command-line experiments marked
`--both` also require absolute width at most 2⁻ᵇ. The offline checker
reads the endpoints as rational numbers.

A speedup divides the baseline cost by the candidate cost. For each
comparison, the geometric mean weights each input equally. Verilator
counts simulated T4 cycles with zero added memory waits unless noted.
The interpreter experiments count retired RV32IM instructions in a
pinned rv32emu build. Both include guest startup, evaluation and output.
AXI peripheral clocks are recorded separately from guest instructions. The 1 MiB T4 model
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

A separate `-Os -flto` build ran the 54 Genz cases at **both 128 and
512 bits** (108 runs) and the 16 mixed cases at **128 bits** in the
same 1 MiB model. Each suite used its own executable. The `small_cycles` columns of
[COMPARISON](COMPARISON.csv) and [MIXED](MIXED.csv) give their costs.

## 3. General integration and the cost of building rules

The [16 mixed expressions](MIXED.csv) include oscillations, a narrow
peak, compositions and near cancellation. Eight were chosen during
development. Eight use four templates with coefficients generated from
seed 20261213. The driver checks that Xcal found no supported primitive
and used quadrature panels. For example, at 512 bits Xcal used one panel and 100
function evaluations for

$$
\int_0^1 \exp(\sin x+x^2/3)\,dx \approx 1.876550129616.
$$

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
| Reciprocal quadratic, 1,024 bits | 485,398,237 | 2,563,141 | 2,304,023 | 189.38× | 1.11× | 210.67× |
| Cube root of two, 512 bits | 8,620,023 | 1,959,471 | 1,903,874 | 4.40× | 1.03× | 4.53× |
| Fourth derivative, 2,048 bits | 51,942,828 | 48,551,198 | 33,925,133 | 1.07× | 1.43× | 1.53× |

The two integrals in the table are

$$
\int_0^1 e^{-x^2}\,dx=\frac{\sqrt{\pi}}2\operatorname{erf}(1),\qquad
\int_{-2}^1\frac{3\,dx}{2x^2+3x+7}=
\frac{6}{\sqrt{47}}\left(\arctan\frac{7}{\sqrt{47}}+\arctan\frac{5}{\sqrt{47}}\right).
$$

The Gaussian uses two endpoint evaluations in place of 131. Completing
the square in the second integral gives an arctangent primitive. It
uses three evaluations at either precision. General quadrature required
1,079 at 512 bits and 5,721 at 1,024 bits. The large combined ratio
therefore comes mainly from this algebraic simplification.

For the fourth derivative of `exp(sin(x))` at $x=1/8$, both paths use
Taylor coefficients. The optimized path takes advantage of interval
signs in multiplication. For $x^3-2=0$ on $[1,2]$, both methods check
uniqueness on the starting bracket. The optimized method uses interval
Newton and can fall back to bisection.

The [root supplement](ROOTS.md) extends the cube-root sweep to 2,048
bits and times 154 cases at 128 bits. Over those cases the method
change gained **2.074×** on T4. XACC added **1.014×**, giving **2.102×**
overall. This comparison uses Xcal's bisection baseline. The 15 test
families come from the Algorithm 748 test suite.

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

### Sparse systems

For a saved solution $\hat x$, the acceptance criterion in these
experiments is a bound on componentwise backward error,

$$
\eta=\max_i\frac{|b_i-\sum_j A_{ij}\hat x_j|}
{|b_i|+\sum_j|A_{ij}\hat x_j|}\le 10^{-8}.
$$

The [current comparison](SPARSE.csv) holds the Jacobi-preconditioned
conjugate-gradient solver fixed. Four T4 configurations saved
byte-identical solutions per matrix and wait setting. The host checked
the original rows using rational arithmetic.

| Matrix | Extra memory waits | Standard T4 cycles | T4 + XACC cycles | Speedup |
|---|---:|---:|---:|---:|
| bcsstk01 | 0 | 22,241,354 | 6,965,054 | 3.19× |
| bcsstk01 | 2 | 32,339,956 | 8,687,218 | 3.72× |
| bcsstk04 | 0 | 135,564,628 | 32,783,259 | 4.14× |
| bcsstk04 | 2 | 195,908,610 | 42,525,535 | 4.61× |

On `bcsstk04` with zero added waits, disabling trimming and normalization
reuse and scanning all 134 words took 34,352,645 cycles. The exact
accumulator alone took 32,783,283 cycles. This workload issued 304,012
`PRODUCT` operations and no `IMAC` instructions.

### Power network comparison

The [earlier study at f98339e](https://github.com/dots0101/xcal-riscv/blob/f98339e41d660ae66af673be11f86ac181967da2/docs/REPORT.md#7-comparison-protocol-and-evidence)
solved `1138_bus`, a 1,138-unknown SuiteSparse system, with IC(0)
preconditioning. It took 125 iterations and the saved solution had
$\eta\le 7.104\times10^{-9}$. The following numbers all belong to that
revision. All four solution files matched byte for byte.

| Configuration | Simulated T4 cycles |
|---|---:|
| TwoProduct + xsum hybrid | 2,088,476,768 |
| Xcal software | 1,833,918,934 |
| Xcal with XACC | 520,254,884 |
| T4 with parallel Polkadot accumulator | 511,368,917 |

**Software.** The solver, sparse row reductions and certificate were
shared. The four software variants changed only the global dot products.
The hybrid with the lowest retired instruction count in rv32emu used
TwoProduct before
[xsum](../xcal/benchmarks/README.md) and a full-range fallback. Replaying
that variant on T4 gives **1.139×** for Xcal software. Enabling XACC
adds **3.525×**, for **4.014×** over that hybrid.

**Hardware.** The complete T4 with XACC used 12,494 ECP5 combinational
cells versus 85,453 with the [parallel Polkadot unit](https://github.com/fommil/polkadot).
XACC used **85.38% fewer cells** and took **1.74% more simulated cycles**.
The parallel configuration exceeded device capacity, so it has no routed
clock for a wall-time comparison. The units differ in flag handling,
context support and integer operations. [Prior RISC-V work](https://davidbiancolin.github.io/papers/arith17.pdf)
also uses a segmented accumulator.

The [full application runs](https://github.com/dots0101/xcal-riscv/blob/f98339e41d660ae66af673be11f86ac181967da2/docs/REPORT.md#6-applications-and-public-data)
on rv32emu with the AXI unit included `thermal1`, `bcsstk18` and
`G2_circuit`. The largest system had 150,102 unknowns and 726,674
stored nonzeros. These are complete linear solves. The counters for
that setup measure guest instructions and AXI clocks separately.

### Matrix accuracy and reproducibility

[168 matrix products](DEVELOPMENT.md#replaying-the-matrix-accuracy-cases)
from four Grading the BLAS input families covered dimensions 32 and 64.
On the host and RV32IM software, all **430,080 entries per backend**
matched independent exact dot products rounded once to binary64.
All 120 permutations of the inner dimension preserved every output bit.

The host sequential FMA control differed from that reference on 127,758
entries. FMA rounds after each multiply-add. Its contract permits a
different answer from rounding the entire dot product once. This test
measures accuracy on the selected inputs. It supplies no speed ranking.

## 7. Choosing an implementation

An adjustable expression and occasional high-precision queries favor
a runtime evaluator with precomputed rules. A fixed function may justify
a compiled primitive. Repeated integration can amortize FLINT's setup
cost. For sparse systems, the [heat example](EXAMPLES.md#from-an-integral-to-a-temperature)
shows how an integration bound and an independently checked residual
contribute to a final error bound.

The main archive covers 434 enclosures, 26 expected rejections and one
estimate on each of host and RV32IM. The host suites cover 154 roots, 97
integrals with six negative controls, 86 public modes and six heat
pipelines. Separate tests exercise 48 shifted reflection intervals
and [71 Borwein integrals](BORWEIN.md). The latter use a mathematical
reduction and are excluded from general quadrature timings.
