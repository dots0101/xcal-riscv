# Public evaluation protocol

The performance claim uses the fixed Genz/FLINT corpus below. Separate
public correctness suites cover singular integration and engineering data.
Their pass counts are kept separate from speed and size comparisons.

The corpus is fixed in [`public_calculus.json`](../xcal/data/public_calculus.json)
before running this comparison. Its 63 cases have two independent origins:

* All six Genz families, restricted to one real variable on [0,1]. Each family
  uses every combination of c = 1, 8, 64 and w = 1/64, 1/2, 63/64: 54 cases.
  These cover oscillation, narrow peaks, a corner peak, a Gaussian, a derivative
  discontinuity and a value discontinuity. Both implementations receive the
  known breakpoint w for the last two families.
* All finite, smooth, real, elementary-function cases in FLINT 3.6.0's
  `examples/integrals.c`: IDs 0, 1, 4, 10, 12, 13, 15, 31 and 32. The manifest
  also lists all 39 upstream cases and their mathematical categories. Case 32
  follows the upstream callback, `sin((.001+(1-x)^2)^(-3/2))`; the upstream
  description has misplaced parentheses.

This is a one-dimensional high-precision adaptation of public problems.
The nine FLINT cases form the finite, smooth, real elementary category of its
39-case suite. Improper integrals, roots, derivatives and principal values
have separate functional tests. The performance comparison concerns integration
over the stated finite-domain corpus.

Each case runs at 128 and 512 relative bits. Success requires a finite real
enclosure whose **full width** is at most 2^-bits times the smaller endpoint
magnitude. Zero-straddling nonzero-width enclosures fail this relative contract.
Output is checked against an independently computed tighter enclosure. Every
case, precision, failure and timeout remains in the results.

Both libraries use RV32IM/ILP32, the same compiler, optimization options,
newlib, heap instrumentation and rv32emu. Each invocation has a 1,800-second
timeout; Xcal has at most 4,096 panels. FLINT uses its heap-based adaptive
integrator and its public default limits. These algorithm-specific limits are
reported separately; they are not asserted to represent equal amounts of work.
Timed-out runs have no instruction ranking. Timing ranks use retired target
instructions, not host wall time or RTL cycles.

Cold cost includes one complete process, expression/context construction,
integration, decimal output and cleanup. Repeated cost is the difference
between otherwise identical three-call and one-call processes divided by two.
FLINT is tuned independently for each case and precision over guard bits
4 through 16, 32 and 64. The valid candidate with the lowest cold instruction
count is selected; repeated calls use that same precision. Tuning cost is
excluded and all candidates are retained.

The results give coverage, cold instructions, repeated instructions, linked
code/data and peak heap. Win counts and geometric means use the common
successful set; failures remain listed separately. Family tables and a second
overall table with duplicate corner-peak functions counted once show how case
weighting affects the result. Sources, executable hashes, raw outputs and the
corpus hash accompany the measurements.

Sources: [Genz TESTPACK](https://people.math.sc.edu/Burkardt/c_src/testpack/testpack.html),
[Genz definitions](https://www.sfu.ca/~ssurjano/integration.html),
[FLINT 3.6.0 examples](https://github.com/flintlib/flint/blob/v3.6.0/examples/integrals.c).

## Public coverage outside the performance corpus

[`quadpack.json`](../xcal/data/quadpack.json) fixes all nine primary problems
in the upstream QUADPACK test module at commit
`ab42d50794280a8e7996f2ee4cda1f8753dfde5b`: QAG, QAGI, QAGP, QAGS, QAWC,
QAWF, QAWO, QAWS and QNG. Every problem runs at 128 and 512 bits on host,
standard RV32IM and the AXI backend. Thirty-four additional cases cover four
sine/cosine products, equal carrier frequencies, a constant-power analytic
disk, twelve rational-weight combinations, their ordinary-expression
counterparts and four parity reductions: 86 checks per backend, 258 total.

The target result must contain an independent tighter analytic enclosure
and meet both absolute and relative full-width conditions. References use
Beta/1F1/2F1, Bessel J0 and exponential-integral identities in host FLINT;
they are never linked into the target. The rounded decimal values in the
upstream tests are insufficient for this contract. For example, QAWF is
`sqrt(29*pi)-sqrt(21*pi)`, and QAWS is `pi*sin(5)*J0(5)`.

QAGP supplies its two interior singularities. The C example splits at those
points and their midpoint, then supplies regular factors and rational
exponents to `xc_expression_integrate_weighted_enclosed`. That shared API
derives the power substitution, incorporates the Jacobian, integrates and
sums the pieces on the target. The caller supplies interior singularities;
the library performs the endpoint regularization. The additional weight
cases vary both endpoints, reduced/unreduced exponents, polynomial factors
and exponential or oscillatory regular factors. Their independent identity
is `integral x^(a-1)(1-x)^(b-1) exp(z*x) dx = B(a,b) 1F1(a;a+b;z)`.

The supporting RV32 comparison also times QAWS against FLINT using two
regularizations: equal-weight power substitutions and the Chebyshev
substitution `x=(1-cos(pi*u))/2`. Both libraries receive the transformed
integrand; Xcal additionally exercises automatic extraction from the original
QAWS expression. The Bessel identity supplies only the independent oracle.
The two parameterizations represent one problem, separate from the 63-case
finite corpus, and FLINT receives the same work-precision tuning as before.

The QUADPACK results establish supported modes and certified answers; no
QUADPACK speedup is claimed. Its ordinary adaptive error estimate has a
different contract from a rigorous full-width enclosure. FLINT/Arb's
[rigorous arbitrary-precision integrator](https://arxiv.org/abs/1802.07942)
is the matched performance comparator. MPFI provides
[interval arithmetic over MPFR](https://doc.sagemath.org/html/en/reference/spkg/mpfi.html);
using it as an integration competitor would also require specifying and
implementing an integration/remainder algorithm.

| Public source | Measured coverage | Outside the present measurement |
|---|---|---|
| Genz TESTPACK | All six families on the fixed 1D parameter grid | Multidimensional cubature and additional random parameter populations |
| FLINT 3.6.0 integration examples | All nine finite, smooth, real elementary cases | The other 30 cases, classified in the manifest; many require complex paths or special functions |
| QUADPACK pinned test module | All nine primary routine problems | Additional Bailey/Catalan examples later in that module |
| SuiteSparse | 1138_bus, thermal1, bcsstk18 and G2_circuit; complete rows | The rest of the collection; nonsymmetric systems require a solver other than PCG |
| [Burkardt TEST_INT](https://people.sc.fsu.edu/~jburkardt/c_src/test_int/test_int.html) | No result claimed for its separate 57-problem corpus | Whole corpus |
| [Boost TOMS 748 tests](https://github.com/boostorg/math/blob/develop/test/test_toms748_solve.cpp) | Root regressions use analytic references in the current native suite | No performance comparison against the complete Boost root suite |

This inventory defines the sampling population for every conclusion. The
63-case speed/size result cannot be extended to all public integration
problems, and the root interface carries no fastest-root-solver claim.
The [application table](REPORT.md#applications-and-public-data) lists all
four complete matrix solves on both RV32 backends, their instruction counts,
and the separate full-row residual checks.

## Comparator refinement before the final replay

The preliminary run found that FLINT case 32 could return convergence with
full relative width about 1.57 times the required bound. The final wrapper
therefore tries a relative goal margin of 2 bits first, then 4 and 8 if none
of the 15 working-precision candidates meets the output contract. Every tried
candidate remains recorded. Selected cold and repeated executions run directly
with the chosen goal and precision; failed tuning is excluded from their cost.
The corpus, acceptance condition and resource limits remain unchanged.

Both ordinary `-O3` and matched link-time-optimized builds are evaluated.
LTO applies to Xcal and to FLINT/GMP/MPFR. This tests whether linker reachability
and compiler specialization can remove the apparent code-size advantage.

The cancellation case `sin(x)+exp(-200-x*x)` loses about 289 bits before
relative accuracy starts. FLINT's integrator adapts its absolute tolerance from
individual subinterval magnitudes, so increasing working precision alone does
not tighten the final relative enclosure after cancellation. If all 45 initial
combinations fail, the comparator tries extra local goal bits 128, 256, 512 and
1,024, with 32 further working bits for arithmetic. Thus a recovery candidate
uses goal=bits+extra and precision=bits+extra+32. The fastest valid candidate is
selected and all tuning cost is excluded. The corpus and output contract remain
unchanged.

The numerical cases and precision goals remain those committed before the
comparison. The initial 300-second process budget was extended uniformly to
1,800 seconds after the 512-bit oscillatory example exhausted it. This permits
complete cold/repeated measurements of the slow cases instead of dropping them
from speed ratios. Both libraries and every invocation use the same final cap;
host seconds are a run limit, while ranking still uses target instructions.

Genz callbacks retain their position, phase and denominator constants across
quadrature nodes and repeated integrations in both implementations. FLINT
rebuilds its cached constants only when a callback requests higher precision.
The nine upstream FLINT callbacks remain unchanged. Final guard selection and
instruction measurements use this cached-constant comparator throughout.

The algorithm revision reexecutes every Xcal case. Its unchanged FLINT results
are retained only after a rebuild has identical loaded ELF segments and entry
point, with matching compiler, library, source, generated-header, corpus and
runner hashes. The archive preserves the original executable, tuning attempts,
raw outputs and prior results hash. This equivalence check avoids spending the
same target instructions on an unchanged comparator; the auditor independently
checks the retained provenance and recomputes all ratios.

## QAWS: endpoint regularization and matched cost

The public QAWS problem is `integral_0^1 sin(10*x)/sqrt(x*(1-x)) dx`.
Its independent reference is `pi*sin(5)*J0(5)`. The ordinary Xcal entry
extracts the algebraic weights and combines the two mapped halves under
one shared weight. FLINT receives the same regularized integrand. A second
comparison gives both libraries the Chebyshev substitution
`x=(1-cos(pi*u))/2`; neither timed solver uses the Bessel identity.
Both results must enclose the reference and satisfy the same absolute and
relative full-width target. Each FLINT substitution gets fifteen precision
candidates, with the least costly valid first call selected.

| Bits | Library | Substitution | First call instructions | Repeated call instructions |
|---:|---|---|---:|---:|
| 128 | XCAL | power | 14,849,378 | 13,643,665.0 |
| 128 | FLINT | power | 16,959,727 | 3,977,206.0 |
| 128 | XCAL | Chebyshev | 30,093,012 | 28,455,324.0 |
| 128 | FLINT | Chebyshev | 25,592,537 | 2,335,218.0 |
| 512 | XCAL | power | 209,217,254 | 205,747,005.5 |
| 512 | FLINT | power | 732,327,796 | 130,045,109.5 |
| 512 | XCAL | Chebyshev | 177,053,430 | 174,619,788.0 |
| 512 | FLINT | Chebyshev | 663,848,992 | 61,552,076.5 |

Against the faster FLINT substitution, ordinary Xcal's first-call advantage
is 1.142 times at 128 bits and 3.173 times at 512 bits.
Repeated calls remove much of FLINT's dynamically generated quadrature-rule
cost and favor its compiled callbacks. Xcal's precomputed certified rules
reduce setup cost; its runtime expression evaluation remains in every call.
These are measurements for one public singular problem with two
parameterizations, kept separate from the 63-case finite corpus.

The power substitution keeps a polynomial variable map for arbitrary
rational weights. Chebyshev removes both square-root weights, but introduces
a cosine inside the regular factor. On a complex disk of radius r, cosine
can grow like exp(pi*r); composing it with sine or exponential can therefore
produce double-exponential growth in the analytic remainder bound. Removing
the endpoint branch and controlling the regular factor are distinct costs.
The ordinary entry uses the general power map; the table exposes the cost
of both valid parameterizations, including the faster explicit form.
