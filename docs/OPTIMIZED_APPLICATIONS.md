> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Xcal: exact reductions at near-FMA application cost on RV32

Measured December 10, 2026. Current implementation: XACC V4 plus a pinned
CVFPU binary64 scalar runtime. This report supersedes the earlier headline
that used only a 127-unknown manufactured heat problem and software scalar arithmetic.

**A complete 1,138-unknown power-system matrix solve takes 356,402,015
clocked RV32 CPU cycles, versus 2,950,174,698 for guarded CVFPU
TwoProduct/xsum: 8.28× speedup (87.92% fewer cycles), with all
1,138 solution values and the complete output record bit-identical.** Both
configurations use the same hardware scalar add/subtract/multiply/divide,
compiler options, IC(0)-PCG algorithm, input, tolerance and stopping rules.
The exact version costs only 3.01% more cycles than the separately
optimized ordinary-FMA streaming solver on this problem.
The strongest measured same-contract alternative, including the expansion
filters, takes **2,567,457,939 cycles**; V4's advantage against it is
**7.20×**. This is the ranking used for the comparative claim.

## Application and numerical meaning

[SuiteSparse HB/1138_bus](https://sparse.tamu.edu/HB/1138_bus) is an external
power-system admittance matrix: 1,138 unknowns and 4,054 stored nonzeros.
It supplies no load vector; the experiment explicitly uses `b=ones` and
solves `A*x=b`. It is an engineering matrix benchmark, not an operational
AC load-flow simulation. The solver performs factorization, preconditioner
application, sparse matrix-vector products, iteration, true-residual checks
and complete output on the clocked processor. No answer is supplied by Python.

All exact backends converge in 151 iterations. Independent rational arithmetic
evaluates **every residual row** from the complete returned solution:
`||b-A*x||₂ / ||b||₂ = 8.099662835268521e-09`, below `1e-8`.
The exactness contract belongs to each dot/row reduction. Scalar updates,
square roots, factorization divisions and the final solution remain rounded
binary64 numerical computations.

The general allocation-free C API is in [xc_sparse.h](../xcal/include/xc_sparse.h),
with Jacobi and IC(0) preconditioners and explicit workspace `6*n+nnz` doubles.
The standalone MatrixMarket/CSR path also solves **82,654 unknowns / 574,458
nonzeros** from [thermal1](https://sparse.tamu.edu/Schmid/thermal1), using its
original supplied RHS, on the host. That case is not labeled as an RTL run.
An additional 11,948-unknown nuclear-structure matrix tests conditioning and
preconditioner failure. Full host solutions, SciPy/SuperLU comparisons,
input provenance and failures are retained in [the engineering report](SPARSE_APPLICATIONS.md).

## Whole-application comparison

The common processor is a blocking RV32IM core with integer-register custom
instructions, a 16 MiB zero-wait simulation memory and identical output costs.
The table counts startup, software, loads/stores, custom instruction setup,
hardware waiting, factorization and all iterations. The wait-2 row changes
memory latency and is not mixed into the zero-wait ranking.

| Configuration | CPU cycles | Iterations | Complete output equals exact reference | Evidence |
|---|---:|---:|---|---|
| CVFPU scalar + original XACC | 473,455,226 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_acc_wait0.json) |
| V2: cached rounded readout | 425,745,956 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_cached_wait0.json) |
| V3: bounded rounding scan | 380,552,192 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_windowed_wait0.json) |
| V4: implicit sign-extension words | 356,402,015 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_signfill_wait0.json) |
| CVFPU scalar + guarded TwoProduct/xsum | 2,950,174,698 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_fpu_wait0.json) |
| Scalar expansion filter, length 1 + xsum | 3,448,378,463 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_fpe1.json) |
| Lazy scalar expansion filter, length 1 + xsum | 3,282,528,069 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_lazy_fpe1.json) |
| Lazy scalar expansion filter, length 2 + xsum | 2,567,457,939 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_lazy_fpe2.json) |
| Lazy scalar expansion filter, length 4 + xsum | 2,629,269,889 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_lazy_fpe4.json) |
| Lazy scalar expansion filter, length 8 + xsum | 2,825,185,110 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_lazy_fpe8.json) |
| Ordinary FMA, gathered rows | 426,624,157 | 153 | different, tolerance passes | [receipt](../xcal/results/optimized/1138_bus_plain_fma.json) |
| Ordinary FMA, streamed rows | 345,989,554 | 153 | different, tolerance passes | [receipt](../xcal/results/optimized/1138_bus_plain_stream.json) |
| V4 with two extra memory wait cycles | 466,243,779 | 151 | yes | [receipt](../xcal/results/optimized/1138_bus_signfill_wait2.json) |

The prior XACC with software scalar arithmetic took **1,927,360,696 cycles**;
the current V4 is **5.41× faster** than that implementation.
The two plain-FMA variants meet the application residual tolerance but use 153
iterations and different output bits. Streaming removes unnecessary gather
arrays and improves this baseline substantially. Plain FMA is faster here;
it does not implement the exact-product-sum contract, as the cancellation
counterexamples in the numerical suite demonstrate.

The expansion competitors are scalar adaptations of the published
[ExBLAS filtering approach](https://github.com/riakymch/exblas/tree/856130ebcfe906f519a623d57d1359e744e29042),
not measurements of upstream AVX ExBLAS. They use error-free product residuals,
magnitude-ordered FastTwoSum, early exit, xsum spill and guarded full-range
fallback. The lazy version avoids initializing xsum when the expansion holds
the answer. Lengths 1/2/4/8 were independently tested; complete applications
were run for length 1 and lazy lengths 1/2/4/8. All measured results remain
in the table rather than being omitted.

## Architectural contribution and ablation

The original instruction profile attributes **84.2015% of retired instructions**
to software `__adddf3`, `__subdf3`, `__muldf3` and `__divdf3`. This is an
instruction profile, not a claim that 84.2015% of cycles have that attribution.
The new custom-FPU ABI provides these operations through actual CVFPU hardware
in every compared configuration. The divider/square-root sources are unmodified
upstream CVFPU at commit `d50d385226d916ef7fc10c6c629591b5d4be32ef`
(December 8, 2026), retaining T-Head and other upstream licenses.

Three exact-accumulator changes remove unnecessary work without weakening
the full exponent-range contract:

1. **V2 caches rounded readout.** Returning the high and low 32-bit halves
   no longer scans the accumulator twice. Arithmetic, context writes, reset,
   flush and rounding-mode changes invalidate or bypass the cache.
2. **V3 bounds the scan using exact product exponents.** A 106-bit product
   plus alignment occupies at most five 32-bit words. At most `2^32-1` terms
   need at most one further word. The smallest product offset bounds the
   zero low words. Context writes restore the full range conservatively.
3. **V4 represents high sign-extension words implicitly.** Once a carry or
   borrow reaches the proven magnitude bound, a bitmap represents the upper
   all-zero/all-one words instead of walking and writing them individually.
   Context reads reconstruct the exact architectural words; no precision is
   discarded. Wide-exponent or externally restored contexts can still require
   a long scan/carry path. This is not a constant-latency claim.

The [V4 RTL](../xcal/rtl/xc_acc_v4_unit.sv), V1/V2/V3 sources and corresponding
complete-application ablations are all retained. The architecture keeps the
134-word, 4,288-bit accumulator, four serial 27×27 partial products, five
rounding modes, subnormals, exceptional values and 139-word context ABI.
Exact/Kulisch accumulation and RISC-V exact-dot hardware predate this work;
the contribution is this implementation tradeoff and its measured integration.

## Matched full-CPU physical costs

All three configurations include the scalar add/subtract/multiply/divide/sqrt
unit, legacy units and observable debug mux. Same Yosys/Slang flow,
ECP5 LFE5U-85F/CABGA756 speed 6, 25 MHz target, seeds 1/2/3:

| Full CPU | LUT resources | FF | DSP | RAMW | Routed internal Fmax, MHz (seeds 1 / 2 / 3) |
|---|---:|---:|---:|---:|---|
| CVFPU scalar/FMA CPU | 23,229 | 3,426 | 17 | 0 | 27.026 / 26.573 / 27.120 |
| CVFPU + XACC V3 | 26,932 | 4,426 | 21 | 73 | 27.222 / 26.601 / 25.641 |
| CVFPU + XACC V4 | 27,828 | 4,583 | 21 | 73 | 27.236 / 27.094 / 27.214 |

All nine runs meet the target. External RAM is excluded from these resource
counts; I/O is automatically assigned and external-memory timing is not
constrained. These are place/route results, not board-time or power measurements.
Do not multiply the measured cycle improvement by a speculative clock speed.

The separate unmodified parallel [Polkadot comparison](HARDWARE_INTEGRATION.md)
wins some cycle tests with identical ELFs. Its original full CPU requires
88,585 LUT resources on a device with 83,640 available, and all three placements
fail. This is a retained resource tradeoff, not evidence that every possible
Polkadot implementation fails or that Xcal beats it on every device.

## Reusable calculus and matrix applications

All eight applications run on V4 with complete output bytes matching the
independently checked software-exact reference. Both columns use scalar CVFPU:

| Application | V4 cycles | Guarded TwoProduct/xsum cycles | Speedup |
|---|---:|---:|---:|
| Cancellation dot | 150,668 | 284,578 | 1.89× |
| 8×8 GEMM | 204,681 | 973,937 | 4.76× |
| Finite-element mass matrix | 145,061 | 539,569 | 3.72× |
| Jacobian / divergence / curl | 14,664 | 29,128 | 1.99× |
| Two-endpoint improper integral | 2,077,938 | 2,360,136 | 1.14× |
| Interior-pole Cauchy principal value | 82,453 | 120,199 | 1.46× |
| Infinite exponential moments | 952,949 | 2,323,079 | 2.44× |
| 31-unknown heat solve | 11,420,503 | 19,654,199 | 1.72× |

The APIs support finite/infinite vector integrals, endpoint singularities,
explicit finite simple-pole Cauchy principal values, matrices, forward AD,
Jacobian, divergence and curl. They are numerical methods with stated
tolerances and callbacks, not arbitrary symbolic integration. Error estimates
are not interval certificates. The older blocked tanh-sinh/CSR routines keep
their original contracts; the new sparse API uses one exact reduction for
each whole CSR row.

## Independent validation and public replay

* 7,280 scalar cases at each of two memory latencies, checking result bits and
  all five IEEE flags against rational arithmetic / exact squared midpoints.
* 4,432 custom-FPU protocol commands, including 84 in-flight cancellations,
  mixed FMA/scalar state, request gaps, response stalls and invalid encodings.
* V4 serial RTL: 4,182 vectors, 48,997 products, 206,513 commands; parallel
  multiplier ablation: 882 vectors and 40,995 commands. All five rounding
  modes, full exponents, context access, reset/flush and count overflow.
* Corrupted expected results are deliberately rejected by the test harnesses.
* Ten filtered-reduction microbenchmark configurations, 211 oracle cases each.
* 24 general application/configuration executions; all 1,138 returned solution
  values in each full engineering solve; complete input/ELF/output archives.
* Source SHA-256 checks and Git blob identity checks of the added upstream
  arithmetic source. Checkers work without local build products.

```sh
cd xcal
python tools/check_refinement.py
python tools/check_hardware.py
python tools/check_sparse.py
python tools/check_optimized.py
```

See [reproduction](REFINEMENT_REPRODUCE.md) for a fresh run. A receipt check
verifies the published evidence and complete residuals; an independent
rebuild executes the hardware again. Both paths are provided.

## State-of-the-art comparison scope

The experimentally supported advance is **a full-range exact binary64
reduction implementation on this small RV32 core that brings a complete
engineering sparse solve within 3.01% of optimized ordinary FMA,
while outperforming the measured same-contract CVFPU/xsum and expansion
alternatives by at least 7.20× and meeting the same device clock target**.
The external baseline, scalar acceleration and data movement are included.
This is the concrete ranking to defend; API count alone is not the claim.

The research comparison also includes
[ARITH 2017 exact accumulation](https://davidbiancolin.github.io/papers/arith17.pdf),
[ARITH 2023 exact fused dot-product add](https://arith2023.arithsymposium.org/papers/Exact%20Fused%20Dot%20Product%20Add%20Operators.pdf),
[MXDOTP](https://arxiv.org/abs/2505.13159),
[TransDot](https://arxiv.org/abs/2605.07245), and the
[2026 open DPU project](https://nlnet.nl/project/DPU/).
Different finite dot lengths, low-precision input/output contracts, process
nodes and unfinished public RTL cannot be converted into same-platform
performance numbers. No fabricated cross-paper ranking is substituted for a
measured comparison. The current exact-binary64 result, raw evidence and
costs are available for technical review against the course's SOTA criterion.
