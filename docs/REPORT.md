# Xcal: certified numerical calculus on RV32IM

Xcal computes real function values, derivatives, definite and improper
integrals, Cauchy principal values and bracketed roots. Its C API returns an
interval containing the answer and checks the requested error tolerance.
The same library runs on a host, standard RV32IM, or RV32 with the XACC exact
accumulator connected through CUSTOM-1 instructions or AXI.

Across 63 fixed public Genz/FLINT problems at 128 and 512 relative bits,
Xcal and FLINT 3.6.0 satisfy every output contract in both matched RV32IM
builds. Xcal's integration client uses **390,908 bytes of linked text and data,
94.34% less than FLINT**; matched LTO preserves a 94.79%
reduction. At 512 bits, FLINT's cold instruction count is **4.70 times
Xcal's by geometric mean** (4.67 with LTO). The 128-bit cold ratio
is 1.451; FLINT leads repeated-call throughput. On the complete clocked
CPU, reusing XACC for integer products
reduces root-solving cycles by **20.97%** and Gaussian-integration cycles
by **13.46%**, with identical output bounds.

The intended use is a small native numerical component whose caller needs an
error bound: a threshold decision near a root, an integral affected by
cancellation, or an uncertain source term in a simulation. The
[heat example](../xcal/examples/heat_pipeline.c) carries enclosed source
integrals through a sparse linear solve to a final temperature error bound.

## Numerical interface

```sh
xcal eval 'x-0.1+1e-100' 0.1 128 --both
xcal differentiate 'sin(x)*log(1+x)' 0.25 128 3 --both
xcal integrate 'exp(-x*x)' 0 1 128 --both
xcal integrate '1/sqrt(x)' 0 1 128 --both
xcal integrate 'sin(x)/x' 0 inf 128 --both
xcal pv 'exp(x)' -1 1 0 128 --both
xcal pv-infinity 'x/(1+x*x)' 128 --both
xcal root 'x^3-2' 1 2 128 --both
```

Expressions use one variable `x`, decimal/scientific notation, parentheses,
`+ - * /`, and right-associative powers `^` or `**`. Powers bind more tightly
than a leading sign: `-x^2` means `-(x^2)`. Constants are `pi`, `e` and
`gamma` (the Euler–Mascheroni constant).

| Function group | Names |
|---|---|
| Arithmetic | `add`, `sub`, `mul`, `div`, `pow`, `abs`, `sqrt`, `cbrt`, `root(value,n)` |
| Exponentials/logarithms | `exp`, `exp2`, `expm1`, `log`/`ln`, `log2`, `log10`, `log1p`, `li` |
| Trigonometric | `sin`, `cos`, `tan`, `sec`, `csc`, `cot`; inverses `asin`, `acos`, `atan`, `asec`, `acsc`, `acot`; `atan2` |
| Hyperbolic | `sinh`, `cosh`, `tanh`, `sech`, `csch`, `coth`; inverses `asinh`, `acosh`, `atanh`, `asech`, `acsch`, `acoth` |
| Removable singularities | `sinc(x)=sin(x)/x`, `exprel(x)=(exp(x)-1)/x`, both equal to 1 at zero |

`li` denotes the real logarithmic integral. Each operation checks its real
domain. Custom C functions supply interval Taylor coefficients through the
[`xc_taylor_function` contract](../xcal/include/xc_enclosure.h).

`pv numerator a b c` integrates `numerator(x)/(x-c)` in the Cauchy principal
value sense. `pv-infinity` takes the symmetric limit over [-R,R]. Ordinary
improper integration checks the two tails separately. For example,
`x/(1+x*x)` has symmetric principal value zero and divergent one-sided tails.

For output [L,U], W=U-L and requested precision b:

| Policy | Acceptance condition |
|---|---|
| `--absolute` | W <= 2^-b |
| `--relative` | W <= 2^-b min(abs(L),abs(U)), with zero excluded or [L,U]=[0,0] |
| `--both` | Both conditions above |
| Default `mixed` | Both when zero is excluded; absolute width when zero is included |

The CLI accepts requested precisions from 32 to 1,000,000 bits and derivative
orders from 0 to 256.

Decimal inputs denote exact decimal numbers. The CLI reparses them when
working precision increases. C callers supply intervals with their own input
uncertainty. Printed decimal endpoints are rounded outward and checked again.
Successful results have `guarantee: enclosure`; the explicit `--estimate`
mode uses the library's approximate algorithms. Invalid domains, unproved
tails and exhausted work budgets return a nonzero status.

Root queries take a bracket and return a root enclosure. `unique_root` records
whether the derivative test establishes uniqueness in that bracket. The
library provides numerical answers rather than symbolic antiderivatives or
enumeration of every root of an arbitrary expression.

## One implementation stack

```text
CLI / installed C application
  expression graph → interval elementary functions and Taylor coefficients
  integration / differentiation / PV / root enclosure
  32-bit-limb multiprecision arithmetic
    RV32IM integer arithmetic OR XACC complete integer products

heat source integrals → bounded binary64 loads → shared CSR PCG
  exact residual + load uncertainty → temperature error bound
```

`libxcal.a` contains both scalar calculus and binary64 vector/sparse APIs.
Static linking extracts the operations used by an application. The target
dependencies are the pinned libbf arithmetic implementation, selected musl
math routines and newlib allocation/I/O. Python, SymPy and host FLINT supply
independent reference answers. The competing FLINT integration library is
separately cross-compiled and executes on RV32IM under the same runner.

The source tree follows the numerical dependencies:

```text
xcal/
  include/                 installed public C headers
  src/calculus/            expressions, balls, intervals, error control, tails
  src/binary64/            scalar and vector binary64 operations
  src/linalg/              shared CSR solver and residual certificates
  src/reduction/           exact accumulation and integer-product adapters
  src/internal/            private interfaces shared by these modules
  examples/                CLI and installed-library applications
  tests/                   API contracts, RTL benches and competitor controls
  tools/                   build, measurement and evidence commands
    oracles/               independent development references
  data/                    fixed corpora, certified tables and source pins
  rtl/                     selected CPU, XACC and AXI implementations
  integrations/            course MyCPU/Chisel and official rv32emu adapters
  vendor/                  pinned target dependencies and their licenses
  results/calculus/        current source-bound evidence and manifest
```

The expression parser creates an opaque, topologically ordered graph. Each
unary/binary node has its required earlier operands; evaluators rely on that
construction invariant. Parsing records constant subtrees and polynomial
degree. Each expression owns reusable point and analytic-disk workspaces.
Constant caches are committed only after a successful evaluation at the new
precision. Failure leaves them invalid, including when retrying an older
precision. Taylor arrays are allocated only when that path is selected.

Point evaluation uses one arbitrary-precision center and a 30-bit outward
radius. Gauss nodes, paired function values, weights and the panel sum stay
in this representation until one final export to directed endpoints. Public
enclosures, Taylor coefficients, tail bounds and callbacks retain the common
interval interface. Context destruction releases all caches. A context and
its expressions belong to one caller at a time; hardware accumulator sharing
requires serialized ownership or a saved context.

Interval addition, subtraction and sign-known multiplication reuse output
buffers when their operand dependencies permit it. Cross-endpoint aliases
retain temporaries. Negation swaps endpoint ownership. These choices follow
the read/write dependencies, rather than allocating scratch storage for every
operation. Software squaring initializes each output region when its first
triangular product row writes it, eliminating a separate full-array clear.

The binary64 PCG entry points share one whole-row exact reduction and one
iteration engine. The Jacobi path retains its 6n-word workspace and accepts
unsorted or duplicate CSR entries; IC(0) requires sorted, unique columns.
Immutable matrix data is checked at entry. Certified iterations check the
new solution before residual evaluation and reuse the resulting certificate.
Application arrays use uninitialized storage only where every element is
assigned before its first read.

## Error bounds and arithmetic cost

### Finite integration

Each panel combines a quadrature value, directed arithmetic error and a proved
remainder. For analytic expressions, complex disks establish a valid analytic
domain. An inscribed Bernstein ellipse gives the Gauss remainder bound

`64 h M / [15 (rho^2-1) rho^(2n-2)]`,

where h is panel half-width, M bounds the function on the ellipse and n is
the node count. The implementation selects 16, 24, 32, 48, 64, 96 or 128 nodes
and adapts the disk radius. The bound is
[Trefethen's Theorem 19.3](https://people.math.ethz.ch/~hiptmair/Seminars/RAP_22/TRE13.pdf#page=153),
written for n nodes; the theorem uses n+1 nodes.

To see the constant and exponent, expand the normalized integrand in Chebyshev
polynomials: its coefficients satisfy `abs(a_k)<=2M rho^-k`. Gauss integrates
degrees below 2n exactly, and symmetry cancels odd terms. For even k>=2n>=4,
`abs(integral T_k)=2/(k^2-1)<=2/15`, while positive weights summing to two give
`abs(Q_n(T_k))<=2`. Summing `(64/15)M rho^-(2n+2j)` over j>=0 and multiplying
by h gives the stated remainder. Interval Taylor integration handles the
other supported expression paths.

The controller sums all panel enclosures and checks the requested full-width
condition. A relative request first needs an absolute work budget in the
answer's scale. A range bound supplies an initial scale; the quadrature centers
then refine it even when a loose remainder makes the full enclosure cross
zero. These estimates schedule work. The final enclosure alone decides
acceptance. Arithmetic precision increases when rounding dominates; subdivision
and tighter panel remainders address truncation error.

A max-heap selects the largest-error panel in O(log N) work per split,
replacing an O(N) scan. The global lower sum subtracts the old lower endpoint
and adds the two new lower endpoints with downward rounding; the upper sum
uses upper endpoints and upward rounding. Subtracting a parent's upper bound
from the lower sum would double-count uncertainty. Each inexact sum contributes
an ulp to a separate roundoff budget. Precision or global-budget changes refresh
the totals, so incremental updates cannot hide accumulated rounding.

This distinction matters for `integral_0^10000 x^1000 exp(-x) dx`, whose answer
is about 4.02387e2567. Requiring an absolute 2^-128 remainder would spend
thousands of unnecessary mantissa bits on a 128-bit relative request.

For localized hyperbolic peaks, inversion uses the geometry of `cosh` directly.
For real center c and disk radius R, if abs(c)>R then

`abs(cosh(z)) >= sinh(abs(c)-R)`.

For R<=1, `abs(cosh(u+iv))^2 = sinh(u)^2+cos(v)^2 >= cos(R)^2`.
Either positive bound proves analyticity of `sech` and bounds its magnitude.
The same rule handles `g/cosh(f)^n` for positive integer n. Taking a loose disk
around `cosh` and then inverting that disk loses this information and forces
needless subdivision far from a peak. The public three-spike case exercises
the direct bound.

The Gauss table stores 2,304-bit node brackets and 2,048-bit weight brackets
as binary limbs. `tools/gauss_tables.py` checks all 408 nodes with exact integer
Legendre sign tests, derivative variation bounds and weight bounds, then checks
the generated C bytes. The 408 disjoint brackets establish completeness for
the selected rules.

Only positive Gauss nodes and weights are stored at runtime. Evaluating
`f(m+d)+f(m-d)` shares one offset and one weight multiplication. Loading a
table copies only the words needed for the requested precision; the discarded
suffix is included in the interval. The 11 radius ratios and seven orders
also define 77 geometry factors. The generator proves dyadic upper bounds on
`64/[15(rho^2-1)rho^(2n-2)]` using rational arithmetic and a certified lower
square-root bound. Panel evaluation therefore multiplies a proved constant
instead of repeatedly computing powers, square roots and divisions.

### Center/radius evaluation

For balls A±r and B±s, the implementation encloses addition with radius r+s
and multiplication with `|A|s+|B|r+rs`, plus the center's rounding allowance.
For division, with `d=|B|-s>0` and rounded center C≈A/B, a sufficient radius
is `(r+|C|s+rounding*|B|)/d`. Every radius operation rounds upward using a
30-bit mantissa and a wide exponent; 30×30-bit products fit in uint64_t.
The precision of a bound need not equal the precision of the enclosed value.
This is the established [Arb ball-arithmetic design](https://arxiv.org/abs/1611.02831),
implemented here over the same 32-bit-limb arithmetic used by RV32 and XACC.

Real sin and cos are 1-Lipschitz, so their propagated input radius is r.
For exp, `exp(r)-1<=2r` for 0<=r<=1 gives radius `2r exp(A)`; log uses the
derivative bound `r/(A-r)` when A-r>0. For sqrt,
`|sqrt(A+d)-sqrt(A)|<=|d|/sqrt(A)` over nonnegative inputs. Directed magnitude
bounds and one ulp for the center complete each enclosure. Unsupported or
wide cases use the common interval implementation.

These identities reduce evaluations, but their runtime also depends on the
center algorithm. A direct upstream exp/log call repeats argument reduction;
the bounded-series path reuses reduced constants. Controlled RV32 trials on the public Gaussian cases
showed direct exp saving about 2–3% at 192 working bits and using 27–30% more
instructions at 576 bits. The archived pair of 68-execution development
trials retains source snapshots, executables and complete outputs. Direct log
likewise favored the lower-precision CLI trial over the cached series. The selected point path
uses direct exp through 192 working bits and log through 256; sqrt uses the
single-center bound whenever its domain test holds. Both alternatives retain
their proofs. These cutoffs affect scheduling, never acceptance of an answer.

### Elementary functions

A point enclosure needs an error bound, rather than the unique correctly
rounded last bit in a prescribed direction. The upstream faithful-rounding
contract returns one of the two adjacent p+4-bit values. An allowance of one
ulp on each side encloses the exact result, including binade boundaries; the
endpoints then round outward to p bits. This removes Ziv retries from the point
path. Exact zero arguments retain their exact values. Zero or exceptional
rounded outputs use the directed fallback.

Logarithms reduce around cached `log(j/32)` and evaluate a bounded atanh series.
Exponentials at medium precision use `x=m log(2)+16q`, with `0<=q<=1/16`.
After enclosing `exp(q)`, four directed squares and an exact power-of-two scale
recover `exp(x)`. The reduction itself uses an interval for log(2). A 30-bit leading-word
fixed-point estimate proposes the integer m; an interval check of the reduced
argument determines whether it is usable. This removes a full-precision
division from scheduling without making the estimate part of the proof.

The Taylor polynomial is evaluated in blocks of four or six terms. Within a
block, factorial ratios are small exact integers. Horner evaluation between
blocks uses q^m, so full multiprecision products grow approximately with the
block count plus block size, rather than the number of Taylor terms. With N
terms, the omitted tail is below `2/(16^N N!)`. All terms are positive; each
term's arithmetic path has at most 4N roundings. For unit roundoff bounded by
u=2^-p, `gamma_(4N)<8Nu`; the implementation uses the wider absolute allowance
64Nu, adds `2 width(q)` for input uncertainty and includes the tail. The
remaining cases use the upstream directed elementary implementation.

Exact integer powers use repeated squaring. An exponent n/2 with integral n
uses a square root followed by integer powers, preserving the positive-real
domain condition and avoiding a logarithm/exponential pair. Polynomial degree
and constant-subtree status are determined when parsing the expression.

Integer squares compute each off-diagonal limb product once, double their
sum and add the diagonal: n(n+1)/2 distinct products replace n^2 products.
Sign-known interval multiplication and division compute their two extremal
endpoints directly. Division therefore avoids a rounded reciprocal followed
by additional products. These reductions preserve complete products and
outward bounds.

### Improper integrals and principal values

An omitted endpoint or infinite tail needs a majorant over its entire domain.
Supported structures include polynomial/rational functions, exponential decay,
logarithmic and algebraic endpoints, and specified oscillatory forms.
Oscillatory monomial-phase tails use substitution and repeated integration by
parts with an explicit remainder. Rational reciprocal transformations can
turn an infinite tail into a finite interval. Original divisor-domain checks
remain attached to expressions after algebraic cancellation.

Finite PV uses a regularized divided difference and a logarithmic correction,
with enclosures for the pole value and derivatives. Infinite PV pairs
`f(x)+f(-x)` and proves the paired tail converges. The API reports an unproved
tail when these structural rules do not apply.

## RISC-V arithmetic and the hardware crossover

For an integer A split into 53-bit pieces,

`A=sum a_i 2^(53i)`,
`A B=sum a_i b_j 2^(53(i+j))`.

Scale each operand by 2^-1074, the least positive binary64 value. The low
53-bit chunk is its own binary64 encoding: its first 52 bits are subnormal,
and bit 52 enters the first normal binade. Higher chunks use normal encodings.
The product scale is 2^-2148, exactly XACC's accumulator unit, so integer
readback starts at bit zero and needs no shifting or word stitching.

A 65-word input has at most 2,080 bits; its largest scaled bit has exponent
2079-1074=1005, within binary64's finite range. A 66-word input could require
exponent 1037 and overflow. The adapter therefore accepts at most 65 words
per operand and retains every output bit. Larger products use the ordinary
or NTT multiplication path.

For input lengths a and b, the dense hardware path issues
`ceil(32a/53)*ceil(32b/53)` product operations, plus chunk conversion and a+b
word reads. Software uses integer limb products with no device transfer.
Consequently hardware benefit depends on operand size and access cost.
The selected crossover and its measurements are recorded with the CPU results.
This operation-count argument explains the size dependence; measurements set
the crossover for the implemented CPU and bus.

Zero chunks are packed out once before the product loop. For an aliased
square, diagonal products occur once and off-diagonal products occur once
with one operand doubled. The doubling remains exactly representable,
including the subnormal-to-normal boundary; the maximum exponent becomes
1006, still finite. The dense square needs m(m+1)/2 device products instead
of m², where m=ceil(32a/53).

The selected CUSTOM-1 crossover is 13 words for squares and 16 for other
products; MMIO uses 24 because transfers add bus transactions. A 72-execution
clocked-CPU sweep measures both paths, squares and general products, random
and all-ones data, and nine sizes surrounding these thresholds. At 13 words,
hardware squares improve random data by 1.18× and all-ones data by 1.08×;
at 12 words all-ones hardware squares are slower. Carry propagation therefore
sets the conservative boundary, rather than the favorable random case alone.

All 4,225 rectangular sizes plus 65 aliased squares, each with random,
all-ones, zero and sparse data, produce 17,160 complete products matching
independent integer multiplication.
The executions use official rv32emu attached to the actual V13 Chisel/AXI
peripheral. Complete programs also run on the clocked V13 CPU.

| Whole program | Software cycles | CUSTOM-1 cycles | Cycle change |
|---|---|---|---|
| Root x^3−2, 1,024 bits | 15,135,406 | 11,961,309 | -20.97% |
| Gaussian integral, 512 bits | 122,981,614 | 106,428,602 | -13.46% |
| Finite PV, 256 bits | 77,659,184 | 75,620,667 | -2.62% |
| Cauchy improper integral, 256 bits | 42,120,793 | 42,119,029 | -0.00% |
| Coupled heat solve, 7 unknowns | 80,280,398 | 79,530,771 | -0.93% |

The hybrid backend must inspect actual limb lengths because constants,
cancellation and working-precision changes produce different operand sizes
within one expression. Small products retain the software algorithm but pay
this dispatch check. The complete-program counts include that cost; workloads
with mostly short products obtain little benefit. The software-only build removes the dispatch when
an application consistently uses short operands. Both builds expose the same API.

The software and hardware output bytes match for every CPU pair. Both
executions use the same physical CPU, with XACC present. The cycle difference
measures the benefit of using that existing exact-reduction unit for complete
integer products. The adapter adds software packing/readback and reuses the
unit's datapath; it adds no new hardware block. The hardware is unchanged from
the pinned physical experiment: the complete CPU uses
27,752 LUTs and meets its 25 MHz placement/routing conditions over three seeds.
CPU cycles, peripheral clocks and emulator retired instructions have separate
columns and meanings.

## Public comparison

The [protocol](PUBLIC_BENCHMARK.md) and
[machine-readable corpus](../xcal/data/public_calculus.json) were committed as
`a71ef65` before these measurements. All six Genz families use the complete
fixed c/w grid (54 rows), followed by all nine finite, smooth, real elementary
cases from FLINT 3.6.0's public integration example. Both 128- and 512-bit
relative-width goals are tested. The manifest also classifies all 39 upstream
FLINT cases. Genz family 3 is independent of w; its three repeated parameter
rows remain visible, and results are also broken down by family.

The competitor is native RV32IM FLINT 3.6.0 with GMP 6.3.0 and MPFR 4.2.2.
Both programs use the same compiler, optimization options, newlib, runner and
heap instrumentation. FLINT receives its original upstream callbacks for the
nine example cases and direct C callbacks for Genz. Both receive the known
breakpoint for piecewise Genz functions. An identically zero piece is eliminated
for both. Genz constants are cached by both implementations; the FLINT cache
is rebuilt only when a callback requests more precision. The FLINT settings
come from complete tuning of this cached-constant comparator. This revision
reexecutes Xcal and retains the unchanged FLINT measurements after rebuilding
and checking loaded ELF segments, source pins, libraries, compiler and runner.
The archive preserves the original ELF, tuning attempts and raw logs.
Xcal retains its general expression parser.

The FLINT port omits the unused LLL module because newlib lacks its floating
environment support. A dispatch into an omitted routine exits with status 77.
The integration algorithms are unchanged. Each case and precision is tuned
over 15 FLINT work margins, with tighter relative goals and precision
recovery up to 1,024 extra local-goal bits plus 32 arithmetic bits when needed.
The valid candidate with the lowest cold instruction count is selected; repeated
calls use the same precision. All tuning cost is excluded. Ordinary -O3 and matched whole-library
LTO builds both run the complete corpus. References use analytic antiderivatives where available and
an independent higher-precision Arb computation for the two oscillatory cases.

| Build | Bits | Both pass | Cold F/X GM | Xcal cold wins | Repeated F/X GM | Xcal repeated wins |
|---|---|---|---|---|---|---|
| O3 | 128 | 63/63 | 1.451 | 41/63 | 0.313 | 4/63 |
| O3 | 512 | 63/63 | 4.697 | 58/63 | 0.631 | 8/63 |
| O3 + LTO | 128 | 63/63 | 1.416 | 41/63 | 0.306 | 4/63 |
| O3 + LTO | 512 | 63/63 | 4.666 | 58/63 | 0.627 | 8/63 |

F/X is FLINT instructions divided by Xcal instructions; values above one
favor Xcal. GM is the geometric mean. The full [252-row results CSV](PUBLIC_RESULTS.csv)
includes evaluations, heap and the selected FLINT precision for each case.

With duplicate corner-peak functions counted once (57 unique cases):

| Build | Bits | Both pass | Cold F/X GM | Repeated F/X GM |
|---|---|---|---|---|
| O3 | 128 | 57 | 1.305 | 0.294 |
| O3 | 512 | 57 | 4.081 | 0.614 |
| O3 + LTO | 128 | 57 | 1.273 | 0.286 |
| O3 + LTO | 512 | 57 | 4.053 | 0.611 |

By public problem family:

| Build | Bits | Family | Both pass | Cold F/X GM | Repeated F/X GM |
|---|---|---|---|---|---|
| O3 | 128 | Genz oscillatory | 9 | 1.547 | 0.670 |
| O3 | 128 | Genz product peak | 9 | 3.015 | 0.550 |
| O3 | 128 | Genz corner peak | 9 | 3.959 | 0.567 |
| O3 | 128 | Genz Gaussian | 9 | 1.388 | 0.164 |
| O3 | 128 | Genz C0 | 9 | 0.804 | 0.179 |
| O3 | 128 | Genz discontinuous | 9 | 0.983 | 0.176 |
| O3 | 128 | FLINT examples | 9 | 0.668 | 0.269 |
| O3 | 512 | Genz oscillatory | 9 | 3.945 | 1.436 |
| O3 | 512 | Genz product peak | 9 | 14.575 | 0.817 |
| O3 | 512 | Genz corner peak | 9 | 17.884 | 0.807 |
| O3 | 512 | Genz Gaussian | 9 | 6.100 | 0.503 |
| O3 | 512 | Genz C0 | 9 | 2.140 | 0.405 |
| O3 | 512 | Genz discontinuous | 9 | 2.384 | 0.384 |
| O3 | 512 | FLINT examples | 9 | 1.577 | 0.535 |
| O3 + LTO | 128 | Genz oscillatory | 9 | 1.473 | 0.633 |
| O3 + LTO | 128 | Genz product peak | 9 | 2.979 | 0.551 |
| O3 + LTO | 128 | Genz corner peak | 9 | 3.915 | 0.571 |
| O3 + LTO | 128 | Genz Gaussian | 9 | 1.367 | 0.161 |
| O3 + LTO | 128 | Genz C0 | 9 | 0.782 | 0.173 |
| O3 + LTO | 128 | Genz discontinuous | 9 | 0.949 | 0.169 |
| O3 + LTO | 128 | FLINT examples | 9 | 0.657 | 0.266 |
| O3 + LTO | 512 | Genz oscillatory | 9 | 3.876 | 1.409 |
| O3 + LTO | 512 | Genz product peak | 9 | 14.492 | 0.814 |
| O3 + LTO | 512 | Genz corner peak | 9 | 17.793 | 0.805 |
| O3 + LTO | 512 | Genz Gaussian | 9 | 6.092 | 0.503 |
| O3 + LTO | 512 | Genz C0 | 9 | 2.133 | 0.403 |
| O3 + LTO | 512 | Genz discontinuous | 9 | 2.372 | 0.383 |
| O3 + LTO | 512 | FLINT examples | 9 | 1.564 | 0.531 |

Cold cost includes a full one-call process. Repeated cost is
`(three-call instructions - one-call instructions)/2`. Linked size includes
text and initialized data; peak heap is newlib program-break growth, including
allocator overhead and retained free blocks. Stack use is separate.

| Build | Method | Text + data bytes | BSS bytes | Median peak heap | Maximum peak heap |
|---|---|---|---|---|---|
| O3 | xcal | 390,908 | 396 | 51,104 | 1,693,600 |
| O3 | flint | 6,900,892 | 44,752 | 202,144 | 353,696 |
| O3 + LTO | xcal | 417,344 | 396 | 51,104 | 1,693,600 |
| O3 + LTO | flint | 8,015,692 | 44,704 | 200,272 | 355,920 |

These are the integration benchmark executables. The complete software CLI,
including derivatives, roots, PV and sparse-file commands, occupies 516,176
bytes of text and initialized data. A C application links the functions it uses.

For the 512-bit oscillatory example, Xcal uses 1,693,600 heap bytes
and 139,602 function evaluations; FLINT uses
300,448 bytes and 72,467 evaluations.
Xcal retains panel endpoints and error estimates so a changed global
relative budget can refine earlier panels. This storage grows with panel
count and working precision. Cached rules and allocator retention also
contribute to the measured heap. Code space and working memory therefore
have separate deployment budgets.


The six earlier development integrals remain a regression comparison under
their original absolute-and-relative contract. The public corpus is the
primary comparison. The evidence archive retains every tuning candidate,
failed run, complete output, executable, source hash and resource measurement.

The measured frontier is linked deployment size and cold integration cost
for this fixed public real-calculus corpus on RV32IM. FLINT 3.6.0 is the latest
stable release in the [upstream release list](https://flintlib.org/downloads.html)
as of December 12, 2026; 3.7 is in development. Cold and repeated results answer
different deployment questions and both are included.

Linker maps explain much of the space difference: FLINT complex-polynomial
routines reference generic-ring contexts whose method tables retain polynomial,
matrix and special-function code. Section garbage collection and matched LTO
preserve a substantial part of that reachable graph. Xcal specializes its
target core to real calculus. Maps, ELF sections and library hashes accompany
the results, so the dependency explanation can be checked independently.

The following cost inventory separates eliminated work from remaining mechanisms:

| Cost | Mechanism and implementation |
|---|---|
| Repeated node evaluation | One high-precision center plus a small outward radius; constant caching; ball values stay inside the quadrature loop. |
| Panel administration | Max-heap selection and directed incremental totals replace repeated full scans; rounding has a separate budget. |
| Analytic geometry | 77 certified fixed factors and cached disk constants replace repeated roots, powers and divisions. |
| Rule storage and symmetry | Half-sized node/weight buffers, precision-limited table loads, paired nodes and one weight product per pair. |
| Integer products | Shared nonzero packing, triangular squares and first-write initialization remove zero tests, duplicate products and redundant clearing. |
| Repeated-call throughput | FLINT uses compiled callbacks and reusable dynamic rules; Xcal walks a runtime expression graph. Ball arithmetic has already been adopted, so endpoint duplication no longer explains the remaining difference. |
| Oscillatory subdivision | A complex disk containing the real panel includes a larger imaginary extent than a directly bounded thin ellipse. Since sin(ωz) grows exponentially with that extent, the disk proof can require more panels. Complex ellipse/rectangle arithmetic expands the representation, branch rules and proof core. |
| Peak heap | Retained panel endpoints and errors grow with panel count and precision; a changed relative budget may require refining earlier panels. The heap table measures this separately from code space. |
| Hardware dispatch | Encoding, transfers and readback compete with integer multiply cost. Measured 13/16/24-word thresholds follow the square/general-product/bus operation counts. |
| Table precision | Certified finite tables remove runtime rule construction over their supported range; higher precision uses Taylor integration with a different operation count. |

The target therefore suits compact native components that need certified
answers, especially occasional high-precision integrations. For sustained
integration streams, the repeated-call and memory columns determine the better
choice. The disk geometry and dynamic expression interface explain when these
remaining costs dominate.

The 110,976 bytes of fixed node/weight limbs replace runtime construction of
seven rules. This is an explicit space/setup exchange within a target library
whose complete linked footprint remains measured. The coefficients contain
quadrature rules, not stored answers to benchmark problems.

Relative to the previous published [65e9bca implementation](https://github.com/dots0101/xcal-riscv/tree/65e9bca0c52e14953843c311c95c345e79b1bc32), the combined software changes reduce work across the same complete corpus. Values below are previous/current instruction ratios; the CSV retains the previous counts alongside each current case. The individual mechanisms are derived above, while this table measures their combined effect.

| Build | Bits | Cold improvement GM | Repeated improvement GM |
|---|---|---|---|
| O3 | 128 | 1.553 | 1.597 |
| O3 | 512 | 1.476 | 1.483 |
| O3 + LTO | 128 | 1.549 | 1.591 |
| O3 + LTO | 512 | 1.477 | 1.484 |


[Arb](https://arxiv.org/abs/1802.07942) establishes general rigorous integration;
its [ball arithmetic](https://arxiv.org/abs/1611.02831) is a mature performance
baseline. [CEA VXP/VRP](https://riscv-europe.org/summit/2025/media/proceedings/2025-05-13-RISC-V-Summit-Europe-10h00-DOMBEK-slides.pdf)
and [EPAC](https://arxiv.org/abs/2604.12715) establish RISC-V extended-precision
hardware for scientific workloads. Xcal's contribution is the measured native
implementation and reuse of one exact accumulator across integer products and
scientific reductions. Cross-chip FPGA/ASIC area and frequency numbers are
not interchangeable with this matched RV32 experiment.

## From calculus to a certified heat solve

The [heat client](../xcal/examples/heat_pipeline.c) solves the
finite-volume discretization of `-u''=q(x)` with zero boundary temperatures.
For h=2^-k and n=2^k-1, it encloses each source-cell integral and forms
`b_i=h*integral(q)`. It retains quadrature and binary64 conversion error,
solves the CSR tridiagonal system with the shared PCG implementation, then
certifies the exact residual.

For `A=tridiag(-1,2,-1)`, A^-1 is nonnegative and its row sums are
`i(n+1-i)/2`. Their maximum on these grids is `(n+1)^2/8`. Hence

`||x_computed-x_exact_discrete||_inf <= ((n+1)^2/8)*(residual_upper+load_error_upper)`.

The final arithmetic is rounded upward. This bound includes quadrature,
conversion and solution error for the discrete equations; a continuous PDE
error estimate additionally requires a mesh/model analysis.

Constant, polynomial, positive and negative Gaussian loads test grids from
7 to 4,095 unknowns. An independent FLINT oracle constructs the center
temperature from analytic antiderivatives and the exact inverse. Host, RV32
software and actual AXI executions agree byte for byte. A smaller case runs
on the complete clocked CPU.

The certified solver tests its requested componentwise backward-error bound
at each iterate. The ordinary PCG API uses its normwise residual criterion;
both call the same iteration implementation. The adaptive residual verifier
first tries an ordinary-FMA error bound and uses exact accumulation when that
bound is insufficient. This preserves the cheaper path when it can establish
the requested certificate.

## Validation, reproduction and course connection

The [evidence manifest](../xcal/results/calculus/manifest.json) binds current
sources, executable bytes, complete outputs and receipts. Functional coverage
includes 299 host cases at 128/256/512 bits, 113 RV32 software cases and 113 AXI
cases; five C API contracts; 6,912 point-enclosure checks against higher-precision
directed references; 6,331 elementary checks against independent
upstream algorithms; 1,024 square patterns and sign/alias arithmetic checks;
18 heat-pipeline runs; serial and parallel RTL handshake/rounding tests; eight application workloads over 14 AXI runs; and 20
external matrix-file workflows. Matrix residuals
are checked row by row with exact rational arithmetic, including corrupted
solutions and false-zero controls. Linux GCC and Clang CI also run AVX2,
AddressSanitizer and UndefinedBehaviorSanitizer configurations.

The [reproduction guide](REPRODUCE.md) contains the complete build, benchmark
and hardware commands. `check_review.py` audits historical experiments at their measured revision,
then checks the current archive.
Earlier matrix performance results and hardware ablations are accessible in
[Git history](https://github.com/dots0101/xcal-riscv/tree/1038f018ad8cc86af903e36cc9435561bbd180d0).

The [2026 course specification](https://hackmd.io/@sysprog/arch2026-projects)
requires a demonstrable comparative advance, public English report/development
log and reproducible source, plus a personally voiced 25-minute presentation
and 20-minute AI defense before January 19, 2027. The
[current assignment](https://hackmd.io/@sysprog/2026-arch-homework3) uses
Chisel 7, RV32, MyCPU, AXI and rv32emu/Verilator. This project implements the
course AXI peripheral interface and executes real RV32IM applications with
the official emulator. Complete CPU measurements identify the project's V13
CPU explicitly. The [FIR](https://hackmd.io/@sysprog/BkjGdD4xme) and
[GQA](https://hackmd.io/@sysprog/BkOA-0Ug7g) specifications provide comparable
examples of workload, correctness, competitor and whole-system requirements.

The [development log](DEVELOPMENT.md) records implementation decisions and
the measurements that tested them. AI assisted implementation, testing and
documentation. Mathematical algorithms, third-party software and hardware
sources retain their attribution and licenses.
