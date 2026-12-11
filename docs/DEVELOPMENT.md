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
stores a previously computed integral answer.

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
6,257 cases, including large exponents and log(2) boundaries, against independent
upstream directed evaluations.

## Exact products and the course hardware

XACC's accumulator unit is 2^-2148. Scaling each integer operand by 2^-1074
therefore aligns its product with bit zero. The first 53-bit chunk is directly
its binary64 bit pattern, including subnormals. Other chunks are normal.
Readback needs exactly a+b words, with no shifted reconstruction. This also
raises the maximum input from 63 to 65 words while preserving complete products.

All 65 by 65 rectangular sizes run with random, all-ones, zero and sparse data:
16,900 full products checked against independent integer multiplication through
the actual AXI RTL. Complete CPU experiments compare final software and
CUSTOM-1 outputs byte for byte. The adapter checks its size contract once.
CUSTOM-1 uses a 16-word crossover; AXI retains 24 because each product and read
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
instruction count for a completed execution. Identical completed FLINT runs
retain their exact executable and original source snapshot. The audit verifies
its compiled inputs, generated headers, library hashes and numerical corpus
against the final build before accepting that reuse.

Both libraries also run with LTO, including GMP and MPFR. FLINT's default
archive packaging merges objects with ld -r, which corrupts LTO sections when
LTO is supplied only through CFLAGS. Its --enable-lto option selects individual
objects; a response file handles the long archive argument list on Windows.
The numerical algorithms are unchanged.

## One current documentation path

The README, Chinese guide, English report and reproduction guide describe the
same API and measured revision. Superseded refinement reports and their renderers
were removed from the active tree. Historical experimental evidence remains
pinned for comparison. AI assisted implementation, tests, review and writing;
established mathematics and upstream software retain their attribution.
