# Arbitrary-precision elementary mathematics and calculus on RV32IM

The numerical core in this directory is **Fabrice Bellard's libbf 2025-06-03**,
included as source with its original MIT notices. The Xcal code adds portable
elementary compositions, generic numerical integration, Cauchy principal-value
regularization, a staged Newton solver, and a small RV32 runtime. All numerical
computation runs in the target executable; the host does not supply elementary
function values, quadrature samples, Euler's constant, or the root.

## Provenance and reproducible build

Upstream archive:
<https://bellard.org/libbf/libbf-2025-06-03.tar.gz>

Archive SHA-256:
`4b23394d67a4a3c3266a38b66831094523fffb5d01974a5c05a0327b36b0a340`

`manifest.json` records each included upstream file's SHA-256. The build checks
these hashes. Original upstream files are unchanged. For RV32, the build writes
a generated copy with an adapter for the `bf_get_limb` call to `bf_get_int32`:
the toolchain defines `int32_t` as `long int`, whereas that API takes `int *`.
A temporary `int` followed by assignment preserves the value without an
incompatible pointer conversion.

From the project root, with the RISC-V compiler and QEMU on `PATH`:

```sh
python3 tools/build_mp.py --target all --bits 128,256,512
python3 tests/test_mp.py --target --custom
python3 tools/bench_mp_newton.py
python3 tools/bench_mp_cache.py --bits 512
```

The build produces three archives:

| Archive | Execution |
|---|---|
| `build/libxc_mp.a` | Host C |
| `build/libxc_mp_rv32.a` | RV32IM, standard integer instructions |
| `build/libxc_mp_rv32_xcal.a` | RV32IM plus Xcal unsigned limb MAC |

All three use 32-bit limbs, permitting direct host/target output comparison.
The public `xc_mp.h` header selects that ABI even when the host compiler also
supports `__int128`; callers include it before a separately configured libbf
header.
Target builds use `-march=rv32im -mabi=ilp32 -ffreestanding -nostdlib -lgcc`.
They link no system libm and no target libc. `target/minilibc.c` provides memory
and string operations, a 2 MiB heap with segregated free lists and local
neighbor coalescing, integer/string formatting, and
ecall output. `libgcc` supplies ordinary compiler integer support routines.
There are no unresolved symbols in the linked target executables.

## Elementary-function coverage

`include/xc_mp.h` exposes an explicit precision in bits for every evaluation.
The `xc_mp_eval` operation enum covers arithmetic, powers and square root;
exp, exp2, expm1; log, log2, log10, log1p; all six trigonometric functions and
their inverses; and all six hyperbolic functions and their inverses.
`xc_mp_rootn` additionally implements signed integer roots, including cube
roots and negative-order reciprocal roots. Arbitrary finite compositions use
the same `bf_t` values and public operations.

Libbf implements the primitive transcendental functions. Local compositions
use guard precision and formulas that retain small quantities: expm1/log1p
have local series near zero; asinh/acosh/atanh and reciprocal inverses use
log1p-based identities; inverse secant/cosecant use atan2 and
sqrt((abs(x)-1)(abs(x)+1)) near the domain boundary. The source is in
`src/xc_mp.c`. Public operations accumulate the underlying arithmetic status
bits in their context. Status value 16 denotes ordinary inexact rounding.

| Status value | Meaning |
|---|---|
| 0 | Exact arithmetic |
| 1 | Invalid operation or rejected domain |
| 2 | Division by zero |
| 4 | Overflow |
| 8 | Underflow, including an exponentially small internal tail |
| 16 | Inexact rounding |
| 32 | Memory allocation failure |
| `1 << 24` | Numerical convergence was not reached |

Values are combined with bitwise OR. The mathematical result and arithmetic
status are separate outputs. For example, a Gaussian tail can round to zero
internally while its convergent integral remains accurately represented.

## One callback-based integrator

`xc_mp_integrate` accepts a callback, bounds, opaque user data, and a requested
precision. It implements nested tanh-sinh quadrature using

\[
x(t)=m+d\tanh\left(\frac{\pi}{2}\sinh t\right),\qquad
m=\frac{a+b}{2},\quad d=\frac{b-a}{2}.
\]

At each refinement, the previous sum is reused and only the new odd-indexed
nodes are evaluated. Successive approximations control refinement. A context
cache reuses normalized nodes and weights across intervals, functions, and
root iterations at identical working precision. Its conservative 1 MiB
allocation budget includes alignment and allocator headers; using the same
budget on host and RV32 keeps eviction decisions reproducible. The cache is
created during the measured execution and freed with its context.

The cache stores the stable distance `1-tanh(u)=2*exp(-2u)/(1+exp(-2u))`.
Nodes are formed from the appropriate endpoint and this distance. Tail
termination examines the actual weighted callback contributions. If a
singular endpoint is reached because its distance rounds away, the algorithm
retries at greater working precision. These choices retain the requested
digits for logarithmic and inverse-square-root endpoint singularities.
Context counters record every quadrature invocation, callback evaluation,
generated normalized node, cache reuse, and eviction.

Infinite intervals use this same integrator after a change of variables:

| Interval | Substitution | Jacobian |
|---|---|---|
| `[a,+infinity)` | `x=a+t/(1-t)`, `0<t<1` | `1/(1-t)^2` |
| `(-infinity,a]` | `x=a-t/(1-t)`, `0<t<1` | `1/(1-t)^2` |

Ordinary whole-line integration evaluates the negative and positive half-lines
independently and requires both to converge. This rejects
`integral(x/(1+x^2), -infinity, infinity)` as an ordinary integral. The separate
`xc_mp_integrate_infinity_pv` API explicitly integrates `f(t)+f(-t)` over the
positive half-line and returns its symmetric Cauchy principal value.

`xc_mp_integrate_pv` evaluates a simple-pole Cauchy principal value using

\[
\operatorname{PV}\int_a^b\frac{f(x)}{x-c}\,dx
=\int_a^b\frac{f(x)-f(c)}{x-c}\,dx
+f(c)\log\left|\frac{b-c}{a-c}\right|.
\]

The caller can provide a stable continuous quotient callback, including the
value at the pole. Otherwise the implementation forms the quotient and uses
a symmetric derivative with guard precision at the pole. Multiple explicitly
separated simple-pole terms can be added by linearity.

`xc_mp_integrate_laurent_pv` accepts a regular callback and an array of
`{pole, coefficient, order}` terms. An interior first-order term uses the
logarithmic correction above. For odd higher orders, the correction is the
endpoint difference of `(x-pole)^(1-order)/(1-order)`. A nonzero interior even
order of at least two is rejected because its Cauchy principal value diverges.
Thus the same API evaluates, for example, the principal value of
`1/x^3 + 1/x` on `[-1,2]` as `3/8 + log(2)`.

The convergence flag and precision specify the numerical computation.
Independent interval certification is provided separately in this project;
agreement of two numerical outputs is not treated as an interval proof.

## The logarithmic-integral root uses that integrator

The implemented identity, for positive x away from its pole, is

\[
\operatorname{li}(x)=\gamma+\log|\log x|
+\int_0^{\log x}\frac{\exp(t)-1}{t}\,dt.
\]

The quotient's removable value at zero is one. The call inside `xc_mp_li` is
an ordinary `xc_mp_integrate` call with an expm1-based callback. There is no
Ei/li lookup, special li series, stored root, or precomputed quadrature value.
For `log(x)<-1`, the implementation instead uses the equivalent stable
representation

\[
\operatorname{li}(x)=-x\int_0^\infty\frac{\exp(-u)}{u-\log x}\,du.
\]

This is another ordinary callback through the generic improper integrator.
It avoids cancellation between Euler's constant, a logarithm, and a large
negative integral when x is tiny. Euler's constant is computed with
Brent-McMillan sums at runtime, then cached by precision.

`xc_mp_root` is a general bracketed callback solver. It accepts a function,
an optional derivative, opaque data, bounds, and precision. A derivative
selects safeguarded Newton iteration; a null derivative selects bisection.
The li-specific wrapper supplies its two callbacks and bracket `[1.1,2]`.
The initial iterate is that bracket's midpoint. Other tests pass `x^3-2`,
`cos(x)-x`, and `integral(exp(-t^2),0,x)-1/2` through the same solver.

Working precision increases in stages. If a rounded Newton update equals the
current iterate at an intermediate precision, the solver retains that iterate
and increases precision. This avoids discarding already computed digits by
an unnecessary midpoint step. At 512 bits, the shipped run takes 12 Newton
steps. Including the two bracket checks and final residual check, it makes
15 quadrature calls and 12,823 callback evaluations. The Gaussian check goes
through the same integrator afterward. `tools/bench_mp_newton.py` changes only
the rounded-stall policy in a generated comparison copy: the corresponding
baseline takes 26 iterations and 33,249 li callback evaluations, with identical
printed numerical outputs. Retaining the intermediate iterate removes
61.43% of those evaluations.

## Xcal acceleration preserves every limb

The optional custom build substitutes `xcal_umac64(a,b,c)` in seven generated
multiply/carry sites: the two schoolbook multiplication loops, radix exponent
conversion, and four FFT reconstruction loops. It does not modify the archive.
The helper reconstructs the exact result of `uint64_t(a)*b+c` from
`xumac.lo` and `xumac.hi` instructions.

For base B=2^32 and unsigned limbs a,b,c in `[0,B-1]`,

\[
0\le ab+c\le (B-1)^2+(B-1)=B^2-B<B^2.
\]

Thus the low/high pair gives the entire exact 64-bit integer. In add-multiply,
the additional destination limb is bounded by B-1, so the complete sum is at
most B^2-1 and also fits. Replacing the expression preserves both the written
low limb and the propagated high carry for every input, without a numerical
approximation. Ordinary RV32IM builds remain available as the comparison.

The custom executables run in `build/rv32fast`, which interprets each actual
RV32/Xcal instruction and reports retired instructions. It does not substitute
host arithmetic routines for target functions. Retired instruction reduction
is measured separately from physical hardware timing. Architectural
`retired_instructions` excludes serviced ECALL traps; total executed
instructions and serviced ECALL counts are also recorded.

`tools/bench_mp_cache.py` compares the same final source and allocator with
`XC_MP_CACHE_NODES=0` and its default enabled. It verifies source and executable
hashes, includes first-use setup and teardown, and records three separate
figures: cache-only reduction, XUMAC-only reduction with caching enabled in
both programs, and their combined reduction. The result is in
`results/mp_cache_ablation.json`.

The final 512-bit benchmark includes li root solving, bracket and residual
checks, the Gaussian integral, Euler's constant, decimal output, and context
teardown. Its measured results are:

| Same-source configuration | Architectural retired instructions | Reduction from no-cache RV32 |
|---|---:|---:|
| RV32IM, node cache disabled | 19,160,340,120 | — |
| RV32IM, node cache enabled | 14,024,607,521 | 26.803974% |
| RV32IM + Xcal, node cache enabled | 12,453,564,706 | 35.003426% |

With caching enabled in both comparisons, XUMAC removes another 11.202045%
of retired instructions. The native program executes 1,047,260,088 XUMAC
instructions. Each configuration services 30 ECALL traps, recorded separately
and excluded from architectural retirement. Every numerical output is
identical. The cache generates 3,549 normalized nodes and reuses 3,579;
disabling it generates all 7,128 nodes again.

## Validation evidence

`results/mp_validation.json` contains the complete host/QEMU results. At
128, 256, and 512 bits, the root, Euler constant, Gaussian integral, status,
iteration count, and sample counters agree exactly between host and RV32IM.
The printed root contains respectively 32, 71, and 148 significant digits and
agrees with an independent mpmath calculation at 200 decimal digits.

The additional 60-case suite covers all operation enums, tiny expm1/log1p,
large argument reduction, negative large sinh, odd roots, exponential tails,
whole-line Gaussian and Cauchy integrals, generic roots with and without a
derivative, integral-defined roots, endpoint singularities, ordinary divergence
rejection, finite and infinite principal values, canonical Laurent terms, and
tiny-x li. The suite runs at 128, 256, and 512 bits on host and QEMU; the
128-bit suite and selected 512-bit regressions also execute the custom Xcal
instructions. Every numerical value is checked against its independent
reference. Source hashes and each tested executable's SHA-256 are recorded.

`tests/mp_heap.c` separately runs 10,000 actual-RV32 allocation, reallocation,
alignment, and byte-preservation operations, then requires the freed blocks
to coalesce into one nearly full-size allocation. Its result is in
`results/mp_heap.json`.

The binary64 source library and its much broader IEEE-754 test
suite are documented separately under `vendor/musl-1.2.5`.
