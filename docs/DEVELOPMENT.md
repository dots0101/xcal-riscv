# Development and verification

OpenAI Codex assisted with implementation, review, experiment automation and
documentation. The following records explain the resulting design decisions
and the independently checkable tests.

## 2026-12-13 · Final implementation review

Starting from bf6d10a, Codex reproduced boundary failures, added C and
independent numerical tests, implemented trigonometric substitution and
corrected the handling of repeated Jacobi entries. The new study rebuilds
the sparse clients and checks their hashes against the CLI tests. The RTL
was unchanged. We reused the five Verilator models and 15 routing records
and reran the workload measurements. See [review findings](FINAL_REVIEW.md)
for the measured differences, outstanding limits and reproduction commands.

## 2026-12-13 · Calculus and the shared multiplier

The working tree continued from the published f98339e experiments. Codex
assisted with integration, implementation, testing, analysis and writing.
The old archives describe 386 calculus checks. A development checker still
expected 398 after tests had grown to 428. Each generation now has its own
source manifest and independent offline checks.

1. Recovered the unfinished fixed-point series, exact constant generator,
   sign and domain analysis, exponential moments and stronger FLINT controls.
   Protected the fixed-point alignment against extremely small exponents.
   The installed-client test now creates a missing result directory.
2. Removed a 65-word product cliff on custom-1. The shorter low product fits
   the packed core and IMAC adds the high rows. An 81-word input still falls
   back. Compared with ordinary RV32IM on adversarial boundary patterns.
3. Tested the algorithm and hardware separately with a one-byte selector.
   Built and routed IMAC-only, exact-only and full-scan controls alongside
   standard T4 and XACC. This exposed the clock penalty and the small
   incremental cost of IMAC on an existing exact accumulator.
4. Added eight seeded mixed expressions to eight exploratory inputs. At
   index 8, 128 bits, more internal precision alone failed the width test.
   Increased FLINT's stopping goal by ten additional bits for this input.
   Giving FLINT offline nodes reversed the cold-start result.
5. Rebuilt a dedicated MPFR/GMP comparison under the same 1 MiB limit.
   Sweeping eight working precisions reduced the 512-bit advantage from
   1.39× to 1.25×. A low-precision regression remains visible.
6. Retained all original application results and six intermediate studies.
   Fresh CPU, numerical and routing receipts live under [study](../xcal/study/).
   The release checker binds measurements to the tested source bytes.

## Earlier development through f98339e

## Architectural decisions

The production CPU is MyCPU T4, with the course's shared decode, arithmetic,
CSR and memory modules. The baseline blanks were completed for this project
and tested against the original course specifications. Reconstruction patches
and source origins are distributed with the integration. The independent CPU
and FPU used during earlier development have been removed.

XACC is optional at elaboration. Disabled hardware is eliminated, including
the third register operand path. Enabled hardware commits commands in MEM,
with forwarding, dependency stalls and precise interruption. An integer
multiply/add/carry operation reuses the existing 53×53 multiplier. The exact
floating accumulator and integer carry remain independently saved state.

The software exposes one archive and one CLI. Calculus uses interval/Taylor
arithmetic and 32-bit limbs; sparse applications use exact binary64 reductions.
Both select software or the same XACC arithmetic unit underneath. AXI is a
transport for that unit and official rv32emu executes every numerical step of
the full application.

## General algorithm improvements

Expression DAG sharing and primitive construction remove repeated evaluation.
The primitive rules cover affine elementary functions, reciprocal quadratics,
even sech powers and quadratic Gaussians. Rational power substitutions retain
their Jacobian and simplify logarithmic endpoint factors. Mellin moments and
product-to-sum identities use explicit convergence and carrier checks.

Rational Mellin moments retain affine denominator factors, prove endpoint
convergence, and evaluate their residue sum with directed arithmetic. Parameter
differentiation handles a logarithmic factor. Integer removable limits and
exact half-integer trigonometric values prevent division by zero and preserve
exact zero answers. This removes the large truncation-and-quadrature cost of
the public QUADPACK infinite-integral example at high precision.

Finite exponential/trigonometric logarithmic moments integrate the singular
weight analytically and recur only over smooth carrier coefficients. A
factorial-tail majorant bounds the omitted terms. This removes the high-order
subdivision cost in QUADPACK's oscillatory-log case; phase, fractional power,
logarithm degree and endpoint regressions use independent FLINT references.
A shape check rejects unsupported factors before allocating multiprecision
coefficient arrays. The arithmetic extractor then proves the parameters only
for a candidate carrier, avoiding failed polynomial construction on rational
functions handled by other rules.

Input uncertainty is separated from arithmetic uncertainty. Disjoint endpoint
images prove a lower bound on an expression's range. If that bound already
exceeds the requested tolerance, the CLI reparses its decimal input at higher
precision rather than repeatedly increasing arithmetic precision on a fixed
wide interval.

The integer kernel initializes its first multiplication row directly, uses
square symmetry and packs longer operands into 53-bit chunks. Zero chunks
are skipped. Native and MMIO dispatch thresholds account for their different
transfer costs; one-limb and sufficiently large products use software.

## Correctness discoveries

The RV32 cross-toolchain's newlib `fma` emitted separate multiply and add
operations. That breaks error-free TwoProduct under cancellation. The public
adaptive verifier and exact-software comparison now use the pinned musl FMA,
with a narrow wrapper correcting its negative-underflow zero-addend sign.
Independent exact arithmetic checks the target implementation.

Protocol review covers malformed encodings, every rounding mode, specials,
full exponent range, backpressure, flush/reset, context save/restore and
integer carry. AXI tests independently delay address/data channels and check
strobes and invalid accesses. Corrupted solutions and finite-precision false
zeros must fail the same public file interface used for successful solves.

## Comparison decisions

FLINT receives a precision search and compiled analytic formulas wherever
applicable. Public xsum receives error-free products, four expansion choices
and exact fallback before full-system comparison. The public parallel hardware
is installed in the same T4 by replacing only the accumulator module.

These choices prevent attribution errors: a software shortcut is measured on
standard T4 first, and XACC's additional cycles are measured with the same
algorithm. The published hardware area boundary contains the complete CPU
and excludes external RAM equally. Placement failure is retained as a capacity
result; it does not yield an invented routed frequency.

## Release verification

The final numerical build runs the functional, public integration, root and
heat suites on host, standard T4, T4+XACC and official rv32emu+AXI. Complete
public matrix solves retain every solution component and every exact row
check. The clocked T4 replay separately measures application cycles.

Long matrix replays retain their executed ELF files. When calculus changes do
not affect a solver, the release binds the retained result to byte-identical
solver/reduction/runtime arithmetic objects; it never labels an old ELF as a
new one. Rebuilt performance clients must have identical loadable segments
before a measurement is retained. The release checker independently validates
those identities alongside numerical outputs and raw hardware reports.

The review passes cover numerical contracts and reuse, CPU/RTL correctness and
cost, then structure and documentation. Production code, comparison adapters,
test oracles and measured artifacts have distinct directories. Current results
replace the previous core's evidence; Git history remains available for the
development history without keeping obsolete implementations in the source tree.
