#!/usr/bin/env python3
"""Render the current application/architecture result from checked receipts."""
from optimized_evidence import ROOT, read


def main():
    checked = read('checked.json')
    assert checked['passed']
    final = read('1138_bus_signfill_wait0.json')
    base = read('1138_bus_fpu_wait0.json')
    plain = read('1138_bus_plain_stream.json')
    speed = base['cycles'] / final['cycles']
    reduction = 100 * (1 - final['cycles'] / base['cycles'])
    overhead = 100 * (final['cycles'] / plain['cycles'] - 1)
    best = min((read(f'1138_bus_{name}.json') for name in
                ('fpu_wait0', 'fpe1', 'lazy_fpe1', 'lazy_fpe2', 'lazy_fpe4', 'lazy_fpe8')), key=lambda r: r['cycles'])
    best_speed = best['cycles'] / final['cycles']
    labels = [
        ('acc_wait0', 'CVFPU scalar + original XACC'),
        ('cached_wait0', 'V2: cached rounded readout'),
        ('windowed_wait0', 'V3: bounded rounding scan'),
        ('signfill_wait0', 'V4: implicit sign-extension words'),
        ('fpu_wait0', 'CVFPU scalar + guarded TwoProduct/xsum'),
        ('fpe1', 'Scalar expansion filter, length 1 + xsum'),
        ('lazy_fpe1', 'Lazy scalar expansion filter, length 1 + xsum'),
        ('lazy_fpe2', 'Lazy scalar expansion filter, length 2 + xsum'),
        ('lazy_fpe4', 'Lazy scalar expansion filter, length 4 + xsum'),
        ('lazy_fpe8', 'Lazy scalar expansion filter, length 8 + xsum'),
        ('plain_fma', 'Ordinary FMA, gathered rows'),
        ('plain_stream', 'Ordinary FMA, streamed rows'),
        ('signfill_wait2', 'V4 with two extra memory wait cycles'),
    ]
    rows = []
    for key, label in labels:
        r = read('1138_bus_' + key + '.json')
        rows.append(f"| {label} | {r['cycles']:,} | {r['iterations']} | {'yes' if r.get('full_solution_bit_match', False) else 'different, tolerance passes'} | [receipt](../xcal/results/optimized/1138_bus_{key}.json) |")
    physical = []
    for mode, label in [('fpu', 'CVFPU scalar/FMA CPU'), ('windowed', 'CVFPU + XACC V3'), ('signfill', 'CVFPU + XACC V4')]:
        p = checked['physical'][mode]
        u = p['utilization']
        def used(name):
            return u.get(name, {}).get('used', 0)
        physical.append(f"| {label} | {used('TRELLIS_COMB'):,} | {used('TRELLIS_FF'):,} | {used('MULT18X18D')} | {used('TRELLIS_RAMW')} | " + ' / '.join(f'{v:.3f}' for v in p['fmax_mhz']) + ' |')
    fpu_rows = {r['case']: r for r in read('application_suite.json')['runs'] if r['mode'] == 'fpu'}
    names = ['Cancellation dot', '8×8 GEMM', 'Finite-element mass matrix', 'Jacobian / divergence / curl',
             'Two-endpoint improper integral', 'Interior-pole Cauchy principal value', 'Infinite exponential moments', '31-unknown heat solve']
    suite = []
    for r in read('signfill_application_suite.json')['runs']:
        other = fpu_rows[r['case']]
        suite.append(f"| {names[r['case']]} | {r['cycles']:,} | {other['cycles']:,} | {other['cycles']/r['cycles']:.2f}× |")
    text = f'''# Xcal: exact reductions at near-FMA application cost on RV32

Measured December 10, 2026. Current implementation: XACC V4 plus a pinned
CVFPU binary64 scalar runtime. This report supersedes the earlier headline
that used only a 127-unknown manufactured heat problem and software scalar arithmetic.

**A complete 1,138-unknown power-system matrix solve takes {final['cycles']:,}
clocked RV32 CPU cycles, versus {base['cycles']:,} for guarded CVFPU
TwoProduct/xsum: {speed:.2f}× speedup ({reduction:.2f}% fewer cycles), with all
1,138 solution values and the complete output record bit-identical.** Both
configurations use the same hardware scalar add/subtract/multiply/divide,
compiler options, IC(0)-PCG algorithm, input, tolerance and stopping rules.
The exact version costs only {overhead:.2f}% more cycles than the separately
optimized ordinary-FMA streaming solver on this problem.
The strongest measured same-contract alternative, including the expansion
filters, takes **{best['cycles']:,} cycles**; V4's advantage against it is
**{best_speed:.2f}×**. This is the ranking used for the comparative claim.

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
`||b-A*x||₂ / ||b||₂ = {final['relative_true_residual_exact']:.16g}`, below `1e-8`.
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
{chr(10).join(rows)}

The prior XACC with software scalar arithmetic took **1,927,360,696 cycles**;
the current V4 is **{1927360696/final['cycles']:.2f}× faster** than that implementation.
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
{chr(10).join(physical)}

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
{chr(10).join(suite)}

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
engineering sparse solve within {overhead:.2f}% of optimized ordinary FMA,
while outperforming the measured same-contract CVFPU/xsum and expansion
alternatives by at least {best_speed:.2f}× and meeting the same device clock target**.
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
'''
    (ROOT.parent / 'docs/OPTIMIZED_APPLICATIONS.md').write_text(text, encoding='utf-8')
    email = f'''# Instructor email draft — not sent

Subject: Xcal: {best_speed:.2f}× faster exact binary64 engineering solve on RV32

My RV32 exact binary64 reduction implementation solves the 1,138-unknown SuiteSparse power-system matrix in {final['cycles']:,} CPU cycles, {best_speed:.2f}× faster than the strongest measured exact-value CVFPU/xsum/expansion alternative with identical hardware scalar floating point and all 1,138 solution values bit-identical; both complete CPU configurations meet the same 25 MHz ECP5 target in three placement/routing seeds.

The implementation combines cached readout, exponent-bounded normalization and implicit sign-extension words. The complete exact solver costs {overhead:.2f}% more cycles than an independently optimized ordinary-FMA streaming version. Expansion-filter alternatives, all factorization/iteration/data-transfer costs, unfavorable results and full physical resources are published. The power-system matrix uses benchmark b=ones; a separate 82,654-unknown thermal problem uses its original RHS on the host.

Reusable target applications include matrix products, vector calculus, improper integrals, explicit-pole Cauchy principal values and sparse PCG. The contribution and established algorithms are attributed separately. The public report includes independent rational oracles, source hashes, ELFs, complete outputs, raw routing archives and reproduction commands.

Source: https://github.com/dots0101/xcal-riscv
Current result: https://github.com/dots0101/xcal-riscv/blob/main/docs/OPTIMIZED_APPLICATIONS.md
Report: https://hackmd.io/@dots0101/SydAbk7lXg

This is a reviewable draft. No email has been sent.
'''
    (ROOT.parent / 'docs/INSTRUCTOR_EMAIL_DRAFT.md').write_text(email, encoding='utf-8')
    print('Rendered current application report and email draft')


if __name__ == '__main__':
    main()
