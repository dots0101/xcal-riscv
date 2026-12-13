> This document records f98339e and its three original CSV tables. The [current comparison](REPORT.md) expands analytic FLINT coverage from 58 to 61 and includes the separate 1 MiB experiment.

# Public benchmarks and comparison contracts

The release combines three experiments: numerical correctness on public
problems, software performance on a fixed RV32 corpus, and additional hardware
benefit on the same MyCPU T4. Each experiment retains its complete case list,
inputs, outputs, executable hashes and raw counters.

## Numerical coverage

| Suite | Coverage | Independent check |
|---|---|---|
| Functional API | 386 runs per backend, including 22 rejected inputs; 128/256/512 bits | FLINT enclosures, exact rationals and output-width checks |
| Burkardt TEST_INT | All 57 mathematical problems at published default parameters | Analytic FLINT values or independent complex-ball quadrature |
| Additional integrals | 11 QUADPACK Bailey/Catalan cases, 5 logarithmic endpoint regressions, 6 oscillatory moments, 8 rational Mellin and 10 finite-carrier regressions | Independent FLINT bounds |
| Primary QUADPACK and oscillatory modes | 43 cases at 128 and 512 bits | Independent enclosed references |
| TOMS748 | 15 original problem families, all 154 parameter/bracket instances | Independent high-precision bisection |
| Heat-source pipeline | Six complete integration/load/solve/certificate runs per backend | Exact operator bound and independent source reference |
| SuiteSparse | Four complete systems, including power, thermal, structural and circuit matrices | Every CSR row checked with Python Fraction |
| FMA | 11,331 edge, random and cancellation triples on T4 | Exact binary64 product-plus-sum oracle |

Host, standard T4, T4+XACC and official rv32emu+AXI run the same calculus
interfaces. The 97-integral and 154-root suites run at 128/512 bits on host
and AXI, and 128 bits on both clocked T4 configurations. Functional and primary
QUADPACK tests retain their additional precisions on all four backends.
The six integral negative controls include ordinary TEST_INT 52 across its
pole, log(x)/x, its right-end analogue, cos(x)/x, sin(x)^2/x and
cos(x)^2/sqrt(x) on the relevant improper intervals.

### Source interpretation

[Burkardt TEST_INT](https://people.sc.fsu.edu/~jburkardt/c_src/test_int/test_int.c)
contains mathematical definitions and finite-precision reference code. The
following differences are recorded in each affected case, rather than hidden
inside the target:

- Problem 6 uses the mathematical absolute value; the C source's integer
  `abs` is inappropriate for a real argument.
- Problem 14's artificial 1e-10 cutoff is removed from the mathematical
  Gaussian. It is not part of the integral's definition.
- Problem 46 at the default alpha=0 has value 2*pi; its stored reference
  corresponds to a different parameter.
- Problem 51 uses the mathematical transformed value (J−1)/2, correcting the
  upstream reference's inconsistent pi factor.
- Problem 52 is a Cauchy principal value. Its ordinary improper integral is
  separately required to fail.

The [pinned QUADPACK source](https://github.com/jacobwilliams/quadpack/blob/ab42d50794280a8e7996f2ee4cda1f8753dfde5b/test/quadpack_test_module.F90)
supplies the Bailey and Catalan examples. Supplied breakpoints and equivalent
changes of variables appear in the case records. Piecewise integrals are
evaluated and summed outward by the RISC-V client itself.

The [Boost 1.93 TOMS748 source](https://github.com/boostorg/math/blob/boost-1.93.0/test/test_toms748_solve.cpp)
supplies the original families and parameter loops. Three difficult finite
precision definitions have explicit sign-preserving normalizations: family
13 removes a positive flat factor, 14 continues its piecewise expression while
preserving signs and roots, and 15 replaces a clamped exponential equation
with c*x−log(1.859). These runs test root enclosures of the equivalent
equations; they do not compare evaluation counts of the original functions.
Boost's later inverse-gamma/beta additions require additional special-function
interfaces and are outside this original-Algorithm-748 suite.

## Fixed software performance corpus

`xcal/data/public_calculus.json` fixes all six one-dimensional Genz families
on a 3×3 parameter grid, plus nine applicable public FLINT examples: 63 cases.
The manifest predates the measured optimization choices. Results retain every
case at both 128 and 512 relative bits on RV32IM. Both sides must enclose the
independent reference and satisfy the same full-width requirement.

The third Genz family is independent of w, so its three w settings repeat the
same mathematical problem. The main table retains the full six-family grid;
the [generated summary](PUBLIC_SUMMARY.json) also reports all software and T4
metrics for the 57 distinct target problems, with their retained indices.

The general FLINT 3.6.0 baseline receives a working-precision guard search.
An additional compiled analytic FLINT baseline covers all six Genz families
and the affine sin/exp, reciprocal-quadratic and even-sech examples: 58 of the
63 cases. For each problem, the strongest valid public result is used in the
main comparison. The remaining five keep the general quadrature baseline.
All configurations use the same compiler optimization, soft-float ISA and
target runtime. Unused FLINT LLL support is omitted with a fail-fast stub;
the exercised numerical routines are unchanged.

Cold cost includes a complete process execution. Repeated-call cost is
`(three calls − one call)/2`, with the same initialized process, so setup and
cache reuse remain visible. Instruction counts come from official rv32emu;
CPU cycles come from the clocked T4. Linked text/data, BSS and peak heap are
reported separately. Host simulation wall time is not a target speed metric.

All 63 cases also run on both T4 configurations at 128 bits. XACC wins 40
cases; the geometric mean standard-T4/XACC cycle ratio is 1.0035, ranging
from 0.9956 to 1.0793. This measures the extension after applying the same
software improvements. Short products, parsing, division and transcendental
evaluation dominate this precision; the large sparse-solve speedup is not
used as a substitute for these calculus measurements.

The [complete results table](PUBLIC_RESULTS.csv) includes the general and
analytic competitors, Xcal software and the additional XACC contribution.
The instruction-count summary uses all 63 cases at each precision. A ratio
above one favors Xcal; below one favors FLINT.

| Precision | FLINT comparator | Cold geometric mean, FLINT/Xcal | Cold Xcal wins | Repeated-call mean, FLINT/Xcal |
|---|---|---:|---:|---:|
| 128 bits | Strongest general or analytic | 0.1045 | 2/63 | 0.1072 |
| 512 bits | Strongest general or analytic | 0.1243 | 1/63 | 0.1432 |
| 128 bits | General quadrature alone | 12.8436 | 60/63 | 5.9344 |
| 512 bits | General quadrature alone | 72.5411 | 59/63 | 22.0539 |

Thus the analytic competitor reverses the apparent quadrature speed advantage.
The linked RV32 client uses 437,784 bytes of text and initialized data for Xcal,
versus 6,900,892 for general FLINT and 6,904,476 for analytic FLINT. Those are
whole-client sizes for these interfaces, including reachable runtime code;
they are not sizes of a single arithmetic kernel or the complete archives.
A compiled analytic formula can avoid expression-tree traversal, intermediate
interval objects and quadrature control. That structural advantage explains
why the stronger baseline wins many cases even though Xcal recognizes the
same mathematical primitive. Xcal evaluates user-supplied expressions through
one runtime interface; the analytic FLINT clients compile each formula ahead
of time.

## Exact software reductions

Public xsum is pinned under `xcal/benchmarks/xsum`. Because upstream xsum sums
already rounded numbers, the benchmark adds an error-free TwoProduct front end.
It also tests floating expansions of length 2, 4 and 8 before lazy xsum spill.
Each variant must pass 602 vectors at five strides, including cancellation,
subnormals, signed zeros, non-finite inputs and the full binary64 exponent range.

TwoProduct needs a finite product and a representable error term. Exponent
checks select the exact software fallback outside that range; requested flags
also use the exact path. The adapter uses the pinned software FMA rather than
assuming the cross-toolchain's `fma` is fused. This matters: the evaluated
RV32 newlib implementation emitted separate multiplication and addition.

The full 1138_bus experiment changes global dot products only. CSR products,
preconditioning, iterations, refinement and certification remain identical.
This is a deliberately strong hybrid comparator, with the best of four
measured expansion choices replayed on T4. Its exact output is checked against
every matrix row and the complete target solution vector.

## Hardware comparison and prior work

The hardware experiment freezes T4, its memory interface, runtime and full
application. Only the accumulator module is replaced. Public sources and
licenses are pinned under `xcal/benchmarks/polkadot`; the FP64 configuration
uses EXP=11, MAN=52, GUARD=32 and FN=0. The public body is unchanged.

| Candidate | Contract and comparison treatment |
|---|---|
| [Polkadot](https://github.com/fommil/polkadot) | Parameterized complete-register exact product accumulation. Instantiated in the same T4; full solve, value/flag characterization and matched ECP5 mapping performed. |
| [Koenig et al., ARITH 2017](https://davidbiancolin.github.io/papers/arith17.pdf) | 4288-bit RISC-V exact accumulator, segmented updates and repeated-bit metadata. Published readout truncates; cache-connected throughput and ASIC figures have a different contract and boundary. Mechanisms are credited as prior art. |
| [Exact fused dot-product-add, ARITH 2023](https://arith2023.arithsymposium.org/papers/Exact%20Fused%20Dot%20Product%20Add%20Operators.pdf) | Parallel bounded-arity dot products with bit compression. Different operator interface and ASIC process; area/delay figures are not converted into FPGA LUT rankings. |
| [TransDot, FCCM 2026](https://arxiv.org/abs/2605.07245) | Shares SIMD-FMA and 2/4/8-term FP16/FP8/FP4 dot-product hardware with FP32 accumulation. It addresses mixed-precision throughput; repeated FP32 accumulation does not implement a full-range exact FP64 reduction. |
| [O-POPE](https://github.com/pulp-platform/opope) | Open RISC-V-connected GEMM engine. Its [expanding dot unit](https://github.com/pulp-platform/opope/blob/main/rtl/opope_sdotp.sv) normalizes and rounds each three-term operation. Pipeline-register reuse is relevant prior art for buffering, but the result contract differs from retaining every product until the final global readout. |
| [SQMAC, December 2026](https://doi.org/10.1016/j.mejo.2026.107501) | Segmented quire accumulation and sequential redundancy elimination for Posit arithmetic. It reinforces the prior-art status of segmented exact accumulation; Posit decoding, dynamic range and result encoding differ from the IEEE binary64 API. |
| [Deep-learning FPGA EDP](https://github.com/simonace/deep-learning-fpga/tree/master/src/hdl/edp) | Public multiplier explicitly slices FP32 sign/exponent/fraction, and accumulator ports are fixed at 32 bits. Readout lacks the full FP64 five-rounding/flag contract. A parameter name alone does not make it a comparable FP64 design. |
| FP8/FP16 mixed-precision and rounded-product accumulators | Different exponent span or product-rounding semantics. They serve useful workloads but cannot replace an exact full-range FP64 dot API without changing its result contract. |

Polkadot matches all 3,010 tested rounded values. Its exception flags differ
on 95 readouts involving invalid special-value operations. The complete sparse
application uses finite inputs; this does not affect its measured solution.
The public flag differences remain in the archive, and the comparison does
not attribute Xcal's stricter flag semantics to the public implementation.

Both complete CPUs use ECP5 LFE5U-85F, CABGA756, speed grade 6, a 25 MHz
constraint and seeds 1/2/3. External RAM is excluded equally. T4+XACC maps
to 12,494 logic cells and passes routing in all seeds. The parallel public
configuration maps to 85,453 logic cells against 83,640 available, so placement
fails in all seeds. This is a capacity result; no routed clock or power is
assigned to a design that does not fit.

The architectural result is a measured resource/latency frontier on a shared
CPU and application: a narrow reused datapath retains the full exact state
while avoiding a wide parallel alignment/add/read network. Exact accumulation,
segmentation and multiprecision reuse are established techniques, including
the [Kulisch position paper](https://grouper.ieee.org/groups/1788/PositionPapers/DotProd-11.pdf).
The contribution combines them with five rounding modes, precise T4 execution,
shared integer multiplication and complete certified numerical applications.

## Relationship to other 2026 projects

The [course page](https://hackmd.io/@sysprog/arch2026-projects) requires a
demonstrable state-of-the-art result and public reproducible materials.
The [compact FIR topic](https://hackmd.io/@sysprog/BkjGdD4xme) defines an area
ranking only among bit-exact designs meeting a fixed throughput and timing
contract. [CFU integration](https://hackmd.io/@sysprog/BkY4GU4xQl),
[branch prediction](https://hackmd.io/@sysprog/rkmR3SVxXl) and
[Zve32x](https://hackmd.io/@sysprog/HyVZWJwg7l) similarly put the MyCPU system
and measurable application behavior at the center.

Xcal follows that engineering level through CPU integration, public contracts,
strong software and hardware competitors, complete applications and source-bound
evidence. Those pages specify different workloads; they are not numerical
leaderboards on which Xcal can claim to outrun classmates. Their topic targets
also must not be confused with completed student results.
