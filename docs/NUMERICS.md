# Numerical methods and enclosure arguments

An enclosure carries two obligations. First, the mathematical operation
must be defined on the requested domain. Second, the combined effect of
input uncertainty, rounding and any omitted terms must fit between the
returned endpoints. The [examples](EXAMPLES.md) show how to request
each operation. The [execution path](ARCHITECTURE.md) links each step
to its implementation.

## Numerical interface

| Operation | Result and method |
|---|---|
| `eval` | Enclosure of a real expression at an enclosed argument |
| `differentiate` | Enclosed derivative from Taylor coefficients, through order 256 |
| `integrate` | Finite or improper integral with proved arithmetic, quadrature and tail bounds |
| `integrate-weighted` | Rational algebraic endpoint weights, including logarithmic regular factors |
| `pv` | Cauchy principal value of numerator(x)/(x-pole), with automatic divided-difference regularization |
| `pv-infinity` | Symmetric limit at infinity, evaluated from the paired integrand |
| `root` | Enclosed root in a continuous sign-changing bracket. Uniqueness reported when the derivative proves it |
| `solve`, `verify` | PCG for sparse symmetric positive-definite systems with Jacobi or IC(0). Exact residual certificates also accept general real CSR systems |

Expressions include arithmetic, rational powers, elementary trigonometric and
hyperbolic families, their inverses, `abs`, `rootn`, `cbrt`, `sinc`, `exprel`
and logarithmic integral `li`. Constants include pi, e and Euler's constant
(`gamma`). Decimal input is parsed directly at the working precision.

For requested bits b, `--absolute` requires full width ≤ 2^-b. `--relative`
requires full width ≤ 2^-b times the smaller endpoint magnitude. `--both`
requires both. Strict relative accuracy accepts a zero-containing result only
when it is exactly [0,0]. The default mixed policy uses both requirements away
from zero and absolute width across zero. Decimal output is rounded outward
and parsed back before acceptance.

`--estimate` and the binary64 callback APIs serve applications that need a
convergence estimate. The enclosed APIs include a mathematical remainder bound.
The return status distinguishes a certified answer from an unproved domain,
unproved tail or exhausted work budget. This is essential for such inputs as
1/x across zero, where the ordinary improper integral diverges and a
symmetric principal value exists. A custom callback must enclose the
function over each entire input interval.

The caller chooses the precision. Increasing precision requires additional
32-bit words and more work. Large products can use the software fallback.
A strict relative request for a nonzero answer near zero also needs enough
absolute precision to resolve that answer.

The root solver checks the two endpoints and accepts an exact endpoint
root. Otherwise it requires opposite signs. It contracts the bracket by
[interval Newton or bisection](ROOTS.md#four-runs-per-input), including
the final allowed update in the width check. The `unique_root` flag
requires a valid derivative enclosure excluding zero on the **initial**
bracket. A false flag leaves uniqueness undecided.

A derivative requires smoothness on a neighborhood of the input. A nonzero
argument uses its own binary scale for this probe, including below one.
At zero the probe has a positive absolute radius, so a corner at zero
cannot produce a one-sided derivative. The CLI can reparse uncertain
decimal points at higher precision after a domain failure. A caller's
interval is never shrunk by this retry policy.

## Expression evaluation

The parser represents each expression as a directed acyclic graph (DAG).
Repeated subexpressions share nodes. Constant values are cached at their
working precision. A transformation discards unreachable nodes before
evaluating the new graph.

### Input precision

Disjoint enclosures of the two endpoint images give a
directed lower bound on the range width. If it exceeds the largest tolerance
compatible with the requested accuracy, additional arithmetic precision cannot
repair that fixed input interval. The decimal-owning CLI then reparses its
input more accurately. For `x-0.1+1e-100` at x=0.1 and 128 bits, this removes
the ineffective escalation to 25,600 working bits. The same enclosed answer
is reached with 800 working bits.

### Analytic primitives

Polynomial and affine elementary forms, reciprocal
quadratics, even powers of sech and negative quadratic Gaussians have reusable
primitive constructors. For a reciprocal quadratic, completing the square
proves the denominator's sign and selects the appropriate real formula. For
sech, t=tanh(u) reduces the even-power integral to a polynomial recurrence.
Gaussian primitives use an interval erf implementation. The original domain
must be valid before endpoint evaluation can replace quadrature.

### Preserving the algebraic form

For affine u, a supplied `a*u^2+c`
keeps that form through primitive construction. Expanding it and then forming
the discriminant would recover c by subtracting large, nearly equal numbers.
The reciprocal primitive is `atan(sqrt(a/c)*u)/(c*sqrt(a/c)*u')` when its
real-domain conditions hold. The Gaussian primitive is
`exp(c)*sqrt(pi)*erf(sqrt(-a)*u)/(2*sqrt(-a)*u')` for a<0.
Expanded input polynomials retain the coefficient-based constructor.
Integer constant folding and neutral-element removal shorten the generated
DAG. Cancellation never removes an unproved domain restriction.

### Domain certificates and symmetry

Each node carries a conservative set
of possible signs on all real inputs. Composition proves, for example, that
`1/(1+x*x)` is defined everywhere, whereas `1/x` remains unproved. A successful
certificate replaces an entire wide-interval value evaluation before using
the fundamental theorem of calculus. Other expressions retain the interval
domain check. On finite symmetric bounds, linearity removes proved odd terms,
including products or quotients with an even factor. Thus
`sin(x)+exp(-200-x*x)` retains only the Gaussian contribution before numerical
evaluation. This avoids losing about 289 bits by subtracting the cosine
endpoints. The source must be defined on the whole real line for this
structural shortcut. Ordinary infinite convergence is checked separately.

### Elementary-function execution

Narrow atan inputs use one center value
and the bound |atan'|<=1. Three half-angle reductions put its positive argument
below 1/8. A fixed-point, rectangular-splitting polynomial evaluates
`atan(q)=q-q^3*(1/3-q^2/5+q^4/7-...)` with exact limb additions and truncated
products. For N terms on a grid u=2^(-32n), `64*N^2*u` bounds accumulated
arithmetic and truncation error. Input uncertainty adds its interval width.
Division by a small denominator computes `v=floor((2^32-1)/d)` once. For each
32-bit partial dividend t, `floor(t*v/2^32)` is the exact quotient or one less.
One comparison and correction recover both quotient and remainder. This avoids
repeated DIVU/REMU pairs in T4's iterative divider, as well as the software
64-bit quotient routine. Products dispatch to the existing
software or XACC integer kernel. Precision outside this reduced kernel's
range uses the arbitrary-precision evaluator.

The Gaussian erf series has positive terms, so one rounded recurrence and
an accumulated relative error bound replace per-term directed interval
operations. Its geometric tail remains enclosed. Since |erf'|<2, a narrow
input needs only one endpoint series evaluation. Tanh and sech use a single
negative exponential and rational reconstruction, with derivative bounds
propagating input uncertainty. Pi and log(2) seed the existing rounding cache
from 2048-bit integer floors proved by exact rational series. The ordinary
rounding-decision test and higher-precision fallback remain active.

These mechanisms build on established fixed-point and rectangular-splitting
methods described by [Johansson](https://fredrikj.net/math/elefun.pdf).
The implementation uses Xcal's 32-bit digits and RISC-V product backend.
`tools/generate_constants.py --check` independently reconstructs both constant
tables from rational bounds, without FLINT or host floating-point arithmetic.

## Integration rules

### Logarithmic endpoints

With x=u^q/h, log(x)=q log(u)-log(h). The Jacobian
and rational weight are transformed together. The primitive recurrence
I_n(u)=u log(u)^n-n I_(n-1)(u), I_0(u)=u, uses the continuous limit
u log(u)^n→0 at the endpoint. Tail bounds prove convergence before that limit
is used. This handles whole classes such as x^(-9/10) log(x)^n and avoids
hundreds of artificial panels near zero.

### Exponential logarithmic moments

For
`C*x^p*log(x)^k*exp(a*x+c)*cos(b*x+d)` on `[0,L]`, set x=L*t,
q=p+n+1 and z=(a+i*b)*L. The sine case uses the imaginary component instead.
The complex coefficients satisfy `c_0=exp(i*d)` and
`c_(n+1)=z*c_n/(n+1)`. Their exact weighted moments satisfy
`M_0(q)=1/q` and `M_j(q)=((log L)^j-j*M_(j-1)(q))/q`.
The result is `C*exp(c)*L^(p+1)*sum_n c_n*M_k(p+n+1)`.

The implementation first proves p>-1. For integer R≥|aL|+|bL|,
`|c_n|≤R^n/n!`. Replacing log L by |log L| and subtraction by addition
in the moment recurrence gives an absolute-integral bound J_k(q), decreasing
with q. After term N, when R<N+2, the omitted sum is bounded by
`R^(N+1)/(N+1)! * J_k(p+N+2) / (1-R/(N+2))`.
This geometric bound controls the factorial tail. Directed arithmetic
includes coefficient and summation errors. The final width test includes
all three contributions. Two guard bits per R
account for Taylor cancellation because e^R≤2^(2R) for R≥0. Large carriers use interval
subdivision when this extra precision exceeds the chosen direct-series budget.
Affine factors, fractional powers, logarithm powers, phase shifts and arbitrary
positive endpoints share the same rule. Degree k=0 includes algebraic weights
without logarithms. With z=0, the first term is the complete power integral.
Ten parameter regressions use FLINT
generalized hypergeometric references. The public QUADPACK oscillatory-log
case has a separate exponential-integral reference.

### Rational Mellin moments

A factored denominator with distinct negative
poles gives a second general reduction. For positive b_j, let
`c_j = 1 / product_(k != j)(b_k-b_j)` and
`S(a) = sum_j c_j*b_j^(a-1)`. Partial fractions, the
[beta integral](https://dlmf.nist.gov/5.12.E3) and the
[gamma reflection identity](https://dlmf.nist.gov/5.5.E3) give
`integral_0^inf x^(a-1)/product_j(x+b_j) dx = pi*S(a)/sin(pi*a)`.
The code first proves `0<a<n`, where n is the number of factors. This proves
absolute convergence at both endpoints, including one factor of log(x).
Differentiating with respect to a supplies that logarithmic moment. The
identity initially follows termwise for 0<a<1 and extends throughout the
convergence strip by cancellation of the residue sum.

At an integer a=m, the vanishing sum cancels the zero of the sine. The ordinary
moment is `(-1)^m*S'(m)` and the logarithmic moment is
`(-1)^m*S''(m)/2`. Half-integer sine and cotangent values are exact, so zero
moments remain exactly zero. Affine slopes and coefficients are retained.
The intervals for the positive offsets b_j must be disjoint. Repeated or unresolved poles
use the existing enclosed integration path. No benchmark identifier or
reference value participates in this recognition.

### Trigonometric substitution

For sin(x) H(cos(x)), integrate H from
cos(b) to cos(a). For cos(x) H(sin(x)), integrate H from sin(a) to sin(b).
These follow by composition with an antiderivative, even across turning
points. The expression graph must put every occurrence of x in H through
the required substitution. The recognizer requires a real-domain
certificate for the transformed kernel. It uses an available primitive
or a bounded polynomial integral.

For f(x) = L(x) sin(x) H(cos(x)), let L be affine and H even. Reflection
about π/2 leaves the sine and H factors unchanged. Pairing L(x) with
L(π−x) gives the constant 2L(π/2). With c = π−a, the exact identity is

    integral(a,b,f) = 2 L(π/2) integral(0,cos(a),H) + integral(c,b,f).

The last term lies in (b−c) times the interval extension of f on the
hull of b and c. Both factors are outward bounds, including when b−c
straddles zero. The trial uses a distance cutoff for cost only. A failed
proof or insufficient accuracy leaves the ordinary integration path
available. See [direct quadrature checks](../xcal/tools/test_reflection.py).

### Oscillatory moments

For x^m sin(w x^d) or cosine products, u=x^d gives
alpha=(m+1)/d. At alpha=-1/2, 0 or 1/2, the damped integral
Gamma(alpha)(epsilon-iw)^(-alpha) yields elementary limits. The implementation
checks the zero phase, power, frequency and exact cosine cancellation required
at zero. Product-to-sum uses equal carrier degree. A nondecaying zero-frequency
term rejects the shortcut. Other supported tails use integration by parts with
an explicit remainder bound. The tests check rejection of cos(x)/x at zero and
of sin(x)^2/x at infinity.

### Enclosed quadrature

Directed interval/Taylor arithmetic bounds an entire
panel. Certified Gauss nodes and weights, plus the analytic or derivative
remainder bound, enclose its integral. The controller increases order, precision
or subdivision according to the failed bound.

### Improper integrals and PV

Algebraic and exponential/Gaussian majorants
bound infinite tails. Rational power substitutions remove endpoint weights.
Logarithmic factors retain a proved tail. PV evaluates the regular divided
difference (f(x)-f(c))/(x-c) and adds f(c) log|(b-c)/(c-a)|. Taylor arithmetic
supplies the removable value at the pole without subtracting nearly equal
floating numbers. Symmetry is used only after the relevant ordinary or paired
integral has a valid convergence argument.

The [public integral harness](../xcal/tools/test_integrals.py) records
supplied breakpoints and changes of variables. The [Borwein example](BORWEIN.md)
shows how a Fourier reduction can turn a long product on an infinite
interval into a finite polynomial integral.
