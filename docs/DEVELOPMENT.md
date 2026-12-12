# Development record

Xcal connects certified real calculus to a native RV32IM numerical library and
one exact accumulator shared by multiprecision products and sparse reductions.
This record explains changes that affect the current implementation. Earlier
hardware designs and matrix experiments remain reproducible at
[1038f01](https://github.com/dots0101/xcal-riscv/tree/1038f018ad8cc86af903e36cc9435561bbd180d0).

## Numerical contracts before acceleration

The first calculus interface used convergence estimates. The current enclosed
API instead propagates directed intervals, Taylor coefficients and explicit
quadrature/tail bounds. Decimal input is parsed at each working precision;
printed endpoints are rounded outward and checked against the requested full
width. Absolute, relative, both and mixed policies share this acceptance code.
A derivative query checks an open neighborhood so an absolute-value corner
cannot be returned as a one-sided derivative. Root uniqueness has a separate
flag from root containment.

Tail analysis preserves the original expression's divisor domain even when
an algebraic transformation cancels factors. Ordinary improper integration
checks each tail separately; symmetric principal values pair the two tails.
These distinctions are exercised by positive and rejection tests.

## A shared application and solver

The heat example integrates user-supplied source expressions over cells, passes
bounded loads into CSR PCG and combines load uncertainty with the exact
residual. For its discrete operator, the infinity-norm inverse bound is
(n+1)^2/8. This makes the final temperature certificate traceable to the input
integrals, conversion and solve.

The vector API's former PCG loop accumulated rows in separately rounded
32-product blocks. It now calls the same exact-row core as the sparse API,
preserving its 6n Jacobi workspace and unsorted/duplicate-entry contract.
IC(0) retains its sorted unique-column requirement. A shared private reduction
interface replaces duplicated software/CUSTOM-1/MMIO dispatch. CSR validation
occurs at public entry; certified iterations reuse immutable matrix data and
check new solution values before computing their certificate.

This application exposed a stopping-rule defect: a normwise PCG criterion could
stop before the promised componentwise certificate was satisfied. Certified
and ordinary PCG now share the iteration engine while applying their respective
stopping conditions. The public adaptive verifier first tries an FMA error
bound and requests exact accumulation only when needed.

## Removing repeated work

An expression owns a reusable point-evaluation workspace. Parsing records
constant-subtree status and polynomial degree. Constants are reused only at
the same precision; changing precision invalidates them before evaluation.
A regression alternates both precision and the value of x on the same object.

Gauss panels allocate a single function value; Taylor arrays are created only
when that method is used. Interval initialization already produces exact zero,
so separate zero assignments and pre-zeroed array allocation were removed where
all fields are initialized. Integer powers use repeated squaring; exact
half-integer powers use a square root and integer powers. Neither optimization
stores a previously computed integral answer. The interval-power routine also
serves tail bounds, replacing a duplicate implementation.

Failure injection checks a cached decimal literal across a failed precision
upgrade and successful retry. It exposed an unchecked initial allocation in
upstream libbf's parser. The generated portability patch routes that failure
through the existing cleanup; the pinned upstream source remains unchanged.
Cache precision is committed only after successful value construction.

Bare-metal RV32 builds now use direct static addressing. The original shared
host-library setting also enabled PIC on RV32, introducing GOT loads although
these target executables have fixed addresses. Host builds retain PIC; RV32
builds remove it. The final comparison rebuilds both benchmark configurations and executes
the complete corpus with the resulting target binaries.

Known signs identify the two extremal products or quotients of an interval.
The implementation calculates these endpoints directly. Limb squaring computes
each off-diagonal product once and doubles it, replacing n^2 distinct products
with n(n+1)/2. High-precision NTT multiplication remains available for larger
operands.

## Public cases changed the error controller

The original six development integrals did not test the breadth needed for a
performance claim. The 63-case Genz/FLINT manifest and protocol were committed
as a71ef65 before the public comparison. All parameter combinations and every
finite smooth real elementary example from FLINT 3.6.0 were included.

The factorial integral exposed an absolute budget tied to unit scale despite
a relative request. The three-spike integral exposed a budget that failed to
follow the answer scale after subdivision. Panels now retain their quadrature
centers, update the global absolute budget from the integral estimate and check
the final requested contract independently. Precision increases when arithmetic
rounding dominates; subdivision addresses the quadrature remainder.

For reciprocal powers of cosh, generic disk propagation lost useful information
by including zero. Direct bounds use
|cosh(u+iv)|^2 = sinh(u)^2 + cos(v)^2. A disk separated from the imaginary axis
has the sinh lower bound; a radius at most one also has a positive cosine
bound. These identities prove analyticity and bound the reciprocal without
case-specific integral answers.

## Bounded elementary arithmetic

Logarithm reduction uses cached directed log(j/32) values and a bounded atanh
series. The exponential reduces x to m log(2)+16q, with 0 <= q <= 1/16, then
evaluates its positive Taylor polynomial in blocks. Small factorial ratios
replace many full multiprecision products. The implementation carries explicit
rounding, input and tail allowances before four outward squares and a binary
scale. The derivation is in the [report](REPORT.md).

The difficult oscillatory case made the cost of point enclosures visible.
A larger direct trigonometric-polynomial trial gave only a small improvement.
The retained implementation is shorter: one upstream faithful evaluation at
p+4 bits, one ulp of allowance on each side, then outward p-bit endpoints.
Faithfulness bounds the error by adjacent representable values, including
binade crossings, so correct-rounding retries are unnecessary for this API.
The expanded tests cover quadrant boundaries, signs and limb boundaries.

The first reduction test revealed that libbf's integer-rounding operation can
report underflow when a fraction rounds to integer zero. That status is
irrelevant for this particular integer reduction and is handled locally; the
ordinary arithmetic underflow checks remain. The elementary contract now checks
6,331 cases, including large exponents and log(2) boundaries, against independent
upstream directed evaluations.

Interval negation now swaps endpoint ownership in place; interval addition
reuses its endpoint buffers and libbf's existing alias handling. Both preserve
the result checks. An isolated RV32 comparison reduced the tested instruction
counts by 0.04–0.31% and the integration executable by 432 bytes, with unchanged
heap peaks. Sixty-four directed-reference cases cover overlapping operands,
zero, large and tiny values, and changing limb sizes. The final replay includes
these storage changes.

## Exact products and the course hardware

XACC's accumulator unit is 2^-2148. Scaling each integer operand by 2^-1074
therefore aligns its product with bit zero. The first 53-bit chunk is directly
its binary64 bit pattern, including subnormals. Other chunks are normal.
Readback needs exactly a+b words, with no shifted reconstruction. This also
raises the maximum input from 63 to 65 words while preserving complete products.

All 65 by 65 rectangular sizes run with random, all-ones, zero and sparse data:
17,160 rectangular and aliased-square products checked against independent integer multiplication through
the actual AXI RTL. Complete CPU experiments compare final software and
CUSTOM-1 outputs byte for byte. The adapter checks its size contract once.
CUSTOM-1 uses 13 words for squares and 16 for general products; AXI retains 24 because each product and read
requires bus transactions. The operation counts and measured end-to-end effects
are reported together.

## Strengthening the competitor

FLINT uses its original example callbacks, the same RV32IM target and output
contract, and per-case precision tuning whose cost is excluded. A near-limit
output in the oscillatory example led to trying stricter relative goals. The
cancellation example loses about 289 bits. FLINT sets its integration tolerance
from subinterval magnitudes, so extra arithmetic precision alone cannot recover
the global relative goal. Failed initial candidates also trigger tighter local
goals of 128, 256, 512 and 1,024 extra bits, each with 32 further arithmetic bits. These changes give
the competitor more opportunity to satisfy the contract; no case was removed.

The initial 300-second invocation budget was extended uniformly to 1,800 seconds
when the 512-bit oscillatory case exhausted it. All numerical cases and goals
stay fixed. This includes the slow results in the comparison; it changes no
instruction count for a completed execution. The final replay also gives
FLINT reusable Genz constants at the requested callback precision. Both
competitors retain constants across nodes and calls. This changes FLINT's
executable, so all final candidates and measurements are executed anew.

Both libraries also run with LTO, including GMP and MPFR. FLINT's default
archive packaging merges objects with ld -r, which corrupts LTO sections when
LTO is supplied only through CFLAGS. Its --enable-lto option selects individual
objects; a response file handles the long archive argument list on Windows.
The numerical algorithms are unchanged.

## Whole-program effect of the algorithm and structure revision

Relative to the [previous published implementation, 65e9bca](https://github.com/dots0101/xcal-riscv/tree/65e9bca0c52e14953843c311c95c345e79b1bc32),
the same five programs on the same V13 clocked CPU use fewer cycles:

| Program | Software cycle reduction | CUSTOM-1 cycle reduction |
|---|---|---|
| Root x^3−2, 1,024 bits | 7.95% | 11.65% |
| Gaussian integral, 512 bits | 12.33% | 16.70% |
| Finite PV, 256 bits | 3.15% | 5.70% |
| Cauchy improper integral, 256 bits | 54.25% | 54.41% |
| Coupled heat solve, 7 unknowns | 27.44% | 27.97% |

The old and current evidence archives retain the complete cycle logs and
accuracy checks. These percentages compare successive implementations; the
report separately compares software and CUSTOM-1 within the current revision.
Improving software can reduce the relative hardware speedup while making both
versions faster, as the Gaussian case demonstrates.

## Removing per-node and per-panel administration

Analytic disk workspaces and constant subtrees now live with each expression.
The exact generator certifies 77 geometry factors, removing panel-local roots,
powers and divisions. Gauss storage retains positive nodes only, loads just
the precision needed, and evaluates symmetric pairs with one weight product.
A max-heap and directed incremental totals replace full panel scans; an
explicit roundoff budget preserves the final enclosure guarantee.

The point evaluator adopts Arb's center/radius design over the existing libbf
backend. A 30-bit outward magnitude tracks error while the center carries the
requested precision. Gauss computation stays in balls until the panel export.
6,912 comparisons against higher-precision directed references cover compound
expressions, three precisions and nearby input values. Cache failure, precision
changes, reversed bounds and half-integer powers have dedicated contracts.

Direct single-center exp/log/sqrt bounds were compared with the existing
bounded-series implementation. Direct log favored the lower-precision CLI trial; direct exp
saved about 2–3% at 192 working bits and used 27–30% more instructions at 576
bits in the public Gaussian cases. The two archived 68-execution trials retain
the exact source snapshots and executables for this design experiment.
The retained cutoffs follow that argument-reduction cost, with the same
enclosure contract on both paths. Sqrt keeps its single-center bound wherever
the positive-domain check applies. The experiment also exercised in-place
half-integer powers: libbf transcendental calls require distinct storage, so
that case uses a temporary and transfers its allocation once.

Integer hardware products now pack nonzero chunks once, and squares issue
only triangular products. Software squares initialize output on first write.
The complete public corpus is replayed for each final Xcal build; unchanged
FLINT measurements retain their exact original executable, tuning attempts
and raw logs after loaded-segment identity checks. This avoids recomputing an
unchanged competitor while preserving independent provenance checks.

## Module boundaries and maintenance

The active source tree groups calculus, binary64 operations, linear algebra
and exact reduction, with private headers in one internal directory. Public
headers and the installed ABI remain stable. All application replays link the
same CMake-produced archive. The libbf adaptation is isolated in one CMake
module; development oracles reside under `tools/oracles`.

Obsolete scripts, duplicate reports, old result directories, the earlier demo,
tracked build products and unused competitor source bundles were removed.
Git retains their measured revisions. Development dependencies now share one
version-pinned requirements file used by the reproduction guide and CI.
The selected CPU builds directly from an explicit source list; the current
Chisel elaboration reproduces the three measured HDL files byte for byte.
The rebuilt CPU produces the same root enclosure, 11,961,309 cycles and
2,738,728 retired instructions as the retained simulator.

Project C and Python sources follow the repository formatting conventions.
Pinned vendor sources and measured HDL keep their source identity. GCC's
static analyzer found one infeasible missing-operand path in the opaque
expression evaluator; unary operand presence is established by graph
construction. No per-node null check was added to duplicate that invariant.
Numerical contracts, exact oracles, compiler/sanitizer CI and full target
replays check the executable paths.
