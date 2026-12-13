# Xcal on MyCPU T4
## Certified calculus with a shared exact arithmetic unit

Xcal accepts a mathematical expression at run time and returns outward
bounds for its value, derivative, integral or bracketed root. The target
is a small RV32 processor with no hardware floating point. A user can
deploy the software alone, add integer multiply-accumulate, or share a
wider exact accumulator with a sparse solver.

**The strongest calculus result** is a measured crossover against a
specialized program. In a 1 MiB T4 simulation at 512 bits, the Xcal
expression evaluator uses fewer cycles in **30 of 54** Genz configurations
than a hand-written MPFR/GMP program given eight precision choices per
input. The geometric mean of MPFR cycles divided by Xcal cycles is **1.250×**.
All 108 pairs across both precisions pass the same enclosure test.

**The architecture result** is a measured cost for acceleration. At 2,048
bits, XACC gives **1.472×** over the same Xcal algorithms on T4 across
four end-to-end calculus commands. Adding integer carry operations to the
exact-dot-product configuration costs **435 TRELLIS_COMB** and zero extra
DSPs in this synthesis. Adding the whole extension to plain T4 costs
**5,657 TRELLIS_COMB and nine DSPs**.

[Check the evidence](../xcal/study/README.md) · [Methods and error arguments](NUMERICS.md) · [Development](DEVELOPMENT.md) · [Instruction specification](../xcal/XACC_SPEC.md)

## 1. What counts as a result?

All ratios below use the named comparator divided by Xcal. Values above
one favor Xcal. Each input has equal weight in geometric means. We report
both winning and losing comparisons. A win concerns the specific binary,
processor model, input set and accuracy contract. These experiments do
not establish a world record.

* **Accuracy.** Public integral comparisons require the returned decimal
  interval [l,h] to contain an independently computed reference interval,
  with full width at most `min(|l|,|h|) × 2^(-b)` and a resolved sign for
  nonzero answers. The command-line tests below request both absolute and
  relative accuracy. The offline checker parses endpoints as rationals.
* **Cost.** T4 numbers are Verilator cycles with zero added memory wait
  unless indicated. RV32IM numbers count instructions in the same pinned
  rv32emu interpreter. Both include the target program, startup, evaluation
  and output. Instruction counts and cycles are separate experiments.
* **Scope.** All measurements were simulated. The 1 MiB model limits
  the address space, caps the heap and traps accesses to a guard page.
  No cache model, board, energy measurement or measured wall time is implied.
* **Provenance.** The reference commit is [f98339e](https://github.com/dots0101/xcal-riscv/tree/f98339e41d660ae66af673be11f86ac181967da2).
  The [baseline report](BASELINE_REPORT.md) preserves previous experiments.
  All tables linked below have regenerated checks against archived records.

## 2. Software under a hard memory limit

[54 Genz rows per precision](GENZ_T4.csv) cover six one-dimensional
families, three scales and three positions per family. Both programs run
on standard T4, use the same 1 MiB simulator and receive the same case
index. Xcal reads and parses its expression on target. The
[MPFR program](../xcal/study/genz.c) evaluates six formulas with directed
rounding, without a parser. This is our control using MPFR 4.2.2 and GMP
6.3.0. It is not a built-in MPFR integration routine.

| Precision | MPFR with 48 guard bits / Xcal | Best valid MPFR / Xcal | Xcal wins | Distinct expressions only |
|---|---:|---:|---:|---:|
| 128 | 0.843× | 0.692× | 10/54 | 0.801×, 10/48 |
| 512 | 1.389× | **1.250×** | **30/54** | **1.484×, 30/48** |

Each program is built with GCC 15.2, `-O3`, separated sections and linker
garbage collection. The comparator gets the fastest valid run at 4, 8,
12, 16, 24, 32, 48 or 64 extra bits. The selection cost is free. Of 864
MPFR attempts, 24 reject excessive width. Every input has a valid result.
Family 3 omits the position parameter, which creates six duplicate
integrands. The final column keeps the first occurrence of each piece list.

At 512 bits the six family ratios in order are 2.756, 2.866, 0.319,
1.624, 1.053 and 0.884. The reciprocal corner case reduces to one division
in the dedicated program. Parsing and interval bookkeeping are visible here.
Xcal's loadable image also costs more, **588,900 vs 410,248 bytes**.
The maximum 512-bit heap increments at a fixed 48-bit MPFR guard are
20,992 vs 10,784 bytes. For a fixed function on a very small device, the
specialist is attractive. Xcal earns its space when the input changes.

A separate `-Os -flto` Xcal build passed the 108 Genz runs and **16 more
128-bit integrals** with no primitive in the same 1 MiB model. These are
separate binaries for the two corpora. See [COMPARISON](COMPARISON.csv)
and [MIXED](MIXED.csv), column `small_cycles`.

## 3. General integration and the cost of building rules

The [16 mixed inputs](MIXED.csv) include compositions, oscillations, a
narrow peak, and near cancellation. Eight were exploratory. Eight more use
four templates and deterministic coefficients from seed 20261213. No
failed case was replaced. This is a project-defined stress set. It does
not sample all possible integrands.

The driver enforces that Xcal attempted recognition, has no primitive,
and actually used quadrature panels. FLINT 3.6.0 receives compiled
callbacks through [acb_calc_integrate](https://flintlib.org/doc/acb_calc/index.html).
All 32 inputs and precisions are checked against higher-precision Arb
integration. This is an independent check of Xcal but shares the FLINT
algorithm with the competing library. Each FLINT first call gets the best
valid guard from 8, 16 and 32. Index 8 at 128 bits required a stricter
stopping goal because the answer is close to zero.

| RV32IM instructions, geometric mean | 128 bits | 512 bits |
|---|---:|---:|
| Previous Xcal / current Xcal, cold | 1.250×, 16/16 | 1.133×, 16/16 |
| Standard FLINT / Xcal, cold | 0.889×, 7/16 | **2.320×, 14/16** |
| FLINT with offline Gauss nodes / Xcal, cold | 0.230×, 1/16 | 0.430×, 2/16 |
| Standard FLINT / Xcal, incremental | 0.223×, 0/16 | 0.434×, 2/16 |

The 512-bit tuned cold ratios for the original and added halves are
2.374× and 2.267×. Incremental cost is `(instructions for three calls −
instructions for one call) / 2` with the same input in one process.
Incremental measurements use 16 guard bits, except 32 for the sensitive
128-bit case. The table explicitly charges startup to cold calls.

**Why the reversal matters.** Xcal carries certified Gauss rules in its
image. FLINT normally constructs and caches nodes. The
[control](../xcal/study/nodes.c) supplies bounded 640-bit entries generated
from [Legendre roots](../xcal/study/rules.py) and rounds to the requested
precision. It preserves the original fallback. The measured fixed-guard
runs had no misses. This removes the cold advantage. The credible claim
is about first-use cost with the distributed implementations. For repeated
integration with enough memory, FLINT is the faster choice here. On the
128-bit mixed set, switching from T4 software to XACC gave just **1.015×**.

## 4. Public corpus and stronger controls

The [complete 63-case table](COMPARISON.csv) contains 54 Genz configurations
and nine public FLINT examples. Xcal's target program was rebuilt. The
general FLINT results come from the pinned release with the same guest
runner and references. A new [analytic FLINT client](../xcal/tests/benchmark_public_analytic.c)
handles 61 cases, including lower incomplete gamma and reflected moments.
For each supported input it selects a valid guard by a cold-run sweep.
The strongest column gives FLINT the cheaper valid method per input.

| RV32IM first call | 128 bits | 512 bits |
|---|---:|---:|
| Previous Xcal / current Xcal | 2.733×, 63/63 | 3.425×, 63/63 |
| General FLINT / Xcal | 35.107×, 60/63 | 248.447×, 60/63 |
| Strongest measured FLINT / Xcal | 0.204×, 1/63 | 0.296×, 0/63 |

Large ratios against general quadrature mainly measure formula selection.
For example, public example 31 has a symmetry argument on the exact interval
[0,π]. The FLINT client can use the exact endpoint identity. Xcal's
ordinary interval inputs do not establish that identity. At 512 bits the
costs are 91,433 and 1,051,215,967 instructions respectively. Approximate
endpoint equality would be an unsound basis for the shortcut. Repeated
calls are reported for the 61 matched analytic cases. Cases 56 and 62
retain first calls only in this revision.

## 5. What the algorithm saves and what the ISA saves

Each [four-way comparison](LAYERS.csv) changes a single selector byte
within a given CPU's loadable image. Both CPU models run both choices.
The following numbers use this instrumented build. The production CLI
has a separate [three-CPU sweep](ISA.csv), so small instruction scheduling
differences are expected.

| Task | Standard T4 control | Standard T4 optimized | XACC optimized | Algorithm | ISA | Combined |
|---|---:|---:|---:|---:|---:|---:|
| Gaussian integral, 1,024 bits | 112,044,659 | 8,307,412 | 6,739,705 | 13.49× | 1.23× | 16.62× |
| Reciprocal quadratic, 512 bits | 43,775,113 | 1,121,742 | 1,102,832 | 39.02× | 1.02× | 39.69× |
| Fourth derivative, 2,048 bits | 51,890,743 | 48,499,113 | 33,878,720 | 1.07× | 1.43× | 1.53× |

The Gaussian uses an erf endpoint difference and reduces evaluations
from 131 to two. The quadratic uses atan after completing the square and
reduces evaluations from 1,079 to three. Differentiation of exp(sin x)
uses Taylor coefficients with sign-aware interval multiplication. The
fourth task encloses the cube root of two and compares interval Newton with
bisection while retaining an initial uniqueness test. Internal controls
measure attribution. They cannot establish superiority over other libraries.

In the production 2,048-bit sweep, the geometric mean speedup from the
integer-only IMAC core is **1.092×**. Full XACC gains another **1.347×**
over IMAC. Total speedups are 1.460× for the Gaussian, 1.517× for the
quadratic, 1.432× for the derivative and 1.479× for the root.
The 128-bit mean is **0.998×**. Even a good arithmetic accelerator
can lose on a short expression.

The new native path keeps the packed product within 65 words and completes
up to 80 words per operand using carry-propagating IMAC rows. This handles
guard limbs at 2,048 bits without enlarging the architectural state. The
[boundary test](../xcal/tests/test_split.c) checks 320 products and squares,
canaries, and rejection outside the limit. Larger sizes fall back.

## 6. Hardware cost and the second workload

[Five matched T4 configurations](AREA.csv) use the ECP5-85K, speed grade
6, CABGA756, external RAM, a 25 MHz constraint and three nextpnr seeds.
The clock column is the median post-route estimate. It affects any
projection to elapsed time.

| Complete CPU | TRELLIS_COMB | FF | DSP | MHz |
|---|---:|---:|---:|---:|
| T4 | 6,837 | 1,493 | 4 | 45.09 |
| T4 with integer IMAC | 8,004 | 1,725 | 8 | 45.22 |
| Exact accumulator without IMAC | 12,059 | 2,598 | 13 | 36.86 |
| Full-scan control | 12,550 | 2,687 | 13 | 37.81 |
| XACC | 12,494 | 2,695 | 13 | 37.27 |

At equal clock the 2,048-bit mean is 1.472×. Scaling by 37.27/45.09
gives an illustrative **1.22×** against plain T4. This estimate omits
external memory timing. The IMAC-only core may be preferable when only
short integer products are needed.

The [two additional sparse matrices](SPARSE.csv) replay the archived
solver binaries on freshly built cores with zero and two wait cycles.
All four configurations emit identical solution files for each pair and
pass an exact rational backward-error check at 1e−8. On bcsstk04 without
added waits, T4 takes 135,556,566 cycles and XACC takes 32,686,873.
Disabling trimming and normalization reuse and scanning all 134 words
takes 34,256,259. This control is derived from our own RTL.

The [baseline](BASELINE_REPORT.md) also compares a public parallel
[Polkadot](https://github.com/fommil/polkadot) configuration in the same
pipeline. On 1138_bus, XACC uses **12,494 vs 85,453** combinational cells
and **1.74% more simulated solve cycles**. The parallel build exceeds
device capacity. The comparison covers a finite-input solver workload.
The architectures have different context, flag and integer capabilities.
[Earlier segmented designs](https://davidbiancolin.github.io/papers/arith17.pdf)
already established exact accumulation on RISC-V.

## 7. Practical use and limitations

For a field-adjustable expression, limited RAM and occasional high-precision
queries, Xcal offers a bounded answer, useful failure status and a path to
an independent residual check. The [heat-source example](../xcal/examples/heat_pipeline.c)
integrates the load, solves the discrete problem and checks an error bound.
The discrete bound does not cover PDE model or mesh error.

The test record includes 405 enclosures, 22 expected rejections and one
explicit estimate on each of host and RV32IM. Separate suites cover 154
root cases, 97 integrals with six negative controls, 86 public modes and
six heat pipelines. These finite tests complement the numerical arguments.
They do not establish correctness for arbitrary expressions. Costly
oscillatory cases, unsupported singularities, and proof budgets remain
deployment limits. There is no general speed or smallest-image claim.
