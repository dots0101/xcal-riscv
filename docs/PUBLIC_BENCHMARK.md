# Public integration benchmark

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
