# Final implementation review

The starting point was [bf6d10a](https://github.com/dots0101/xcal-riscv/tree/bf6d10a9ae24cabfc169ca764b1e0c56b3a28274).
The review asked which failures a new maintainer could reproduce from
a small input, and which claims would survive a stronger control. The
[main report](REPORT.md) uses the older f98339e for its historical columns.
This page uses bf6d10a for the changes in this review.

## Reproducible findings

| Failure or gap | Change | Regression check |
|---|---|---|
| A fixed absolute probe crossed zero for tiny nonzero arguments. | Scale the derivative neighborhood to the argument. Keep a two-sided check at zero. | `abs` has slopes −1 and +1 at −10⁻¹⁰⁰ and +10⁻¹⁰⁰, respectively, and fails at zero. The derivative of `log` at 10⁻¹⁰⁰ encloses 10¹⁰⁰. |
| A root bracket contracted on the last permitted iteration still reported exhaustion. | Check the final bracket against the requested width. Reject reversed derivative intervals as evidence of uniqueness. | One update solves `2*x-1` on [0,2]. One update remains insufficient for `x^2-2`. With a malformed slope, valid bisection works without a uniqueness claim. |
| A decimal close to a pole could round across it during input parsing. | Reparse uncertain CLI point arguments within a bounded retry loop. Reset per-attempt counters. | `1/(x-1)` at 1 + 10⁻⁸⁰ encloses 10⁸⁰. A genuine division by zero still fails. |
| Contradictory CLI flags silently changed the contract. | Reject conflicting accuracy policies, conflicting result modes and estimates for differentiation. | All three return exit code 2 and no numeric output. |
| Jacobi could lose a positive diagonal through cancellation. | Accumulate repeated diagonal entries exactly before rounding. The single-entry case skips accumulator setup. | Three permutations of [2⁶⁰, 1, −2⁶⁰] give `x=2` for `b=2`. IC(0) still requires sorted unique columns. |
| A reflected moment spent over a billion RV32 instructions in quadrature. | Apply a structural change of variable and bound the signed residual interval. | Direct integration at shifted endpoints, an untransformed variable, an asymmetric kernel and an intervening pole test the recognition limits. |
| The sparse experiment read an earlier binary. Some audit paths trusted summary flags. | Rebuild solver clients, match their ELF hashes to CLI files and replay the numerical checks. Check logs against summary records. | Five groups of [negative tests](../xcal/study/test_verify.py) mutate bounds, error claims, statuses and counters. |

The first version of the [C regression test](../xcal/tests/test_review_contract.c)
produced eight failed assertions against the previous library. Several
assertions checked the same failure. The final test also covers a reversed
slope interval. The [CLI suite](../xcal/tools/test_calculus.py) compares
434 enclosures, 26 rejections and one estimate on each of host and RV32IM.
Their numerical results and rejection codes agree across platforms.

## What the new integration rule buys

[FLINT example 31](COMPARISON.csv) integrates `x*sin(x)/(1+cos(x)^2)`
from 0 to π. The expression engine derives the substitution from the
syntax tree. It cannot infer that a supplied interval is exactly π.
For example, replacing the upper limit π−a by π−a+δ changes an affine
moment by a signed integral. The [proof](NUMERICS.md) shows how the
implementation bounds it. No case index or supplied answer is involved.

| RV32IM first call | [bf6d10a](https://github.com/dots0101/xcal-riscv/blob/bf6d10a9ae24cabfc169ca764b1e0c56b3a28274/docs/COMPARISON.csv) | Current Xcal | Reduction factor | Compiled FLINT identity |
|---|---:|---:|---:|---:|
| 128 bits | 77,087,075 | 417,584 | 184.60× | 34,727 |
| 512 bits | 1,051,215,967 | 998,057 | 1,053.26× | 91,433 |

These are instruction counts on the same interpreter. XACC is disabled.
The dedicated FLINT client still uses about 9.2% of the Xcal instruction count at
512 bits. On example 32, a rapidly oscillating nonlinear phase, Xcal still
spends 54,735,976,689 instructions. At 512 bits the strongest measured
FLINT method wins all 63 public cases. The narrower external comparison
on [standard T4](GENZ_T4.csv) remains 30/54 wins and 1.250× against the
project's tuned MPFR/GMP implementation at 512 bits.

The additional code has a cost. In the 1 MiB Genz experiment, loadable
file bytes rose from 588,900 to 591,748 and the maximum 512-bit heap
increment rose from 20,992 to 22,240 bytes. On bcsstk04 at zero added
waits, the current XACC solver uses 32,783,261 cycles, up from 32,686,873.
All [four solver configurations](SPARSE.csv) returned byte-identical
solutions for each matrix and wait setting. The five CPU models and
15 placement and routing records were reused with unchanged RTL.
All current CLI and sparse cycle measurements were rerun. These results
remain simulations.

## How to challenge the result

Run from `xcal/`. The direct reflection test needs the packages in
`requirements-test.txt`. It evaluates 48 combinations of precision, sign
of the endpoint offset, coefficients and starting point using independent
complex-ball quadrature at the actual decimal endpoints. It includes
reversed limits and intervals spanning turning points.

```sh
cmake -S . -B build/review -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build build/review --parallel 4
ctest --test-dir build/review --output-on-failure
python tools/test_reflection.py --exe build/review/xcal
python study/test_verify.py
python tools/check_calculus.py
```

The offline audit checks the recorded reference bounds. Follow the
[fresh-run instructions](../xcal/study/README.md) to regenerate them.
For a deployment decision, measure the specific input distribution,
memory policy and clock. A fast first call does not predict repeated
integration throughput or physical-board latency.
