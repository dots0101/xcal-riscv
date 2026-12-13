# Xcal: shared exact arithmetic for certified calculus on MyCPU T4

Xcal runs real-expression evaluation, differentiation, integration and bracketed
root finding on RISC-V, returning outward-rounded bounds. The same library
solves sparse systems and certifies their residuals. Its optional XACC execution
unit shares a multiplier between exact binary64 dot products and multiprecision
integer products. MyCPU T4 is the production CPU for both software and hardware
configurations.

On the complete 1,138-unknown power-network solve, the standard T4 takes
1,833,918,934 cycles and T4+XACC takes 520,254,884: a 3.53× speedup with identical
complete outputs. Replacing only XACC with the public Polkadot parallel
accumulator reduces the cycle count to 511,368,917. However, that configuration
requires 85,453 ECP5 logic cells and exceeds the selected device's capacity;
T4+XACC uses 12,494 and routes above 25 MHz in three seeds. Thus the measured
hardware contribution is a practical area/latency point: 85.38% fewer logic
cells for 1.74% more application cycles than the matched parallel design.

## 1. Problem and intended use

Cancellation makes a small answer depend on bits discarded by intermediate
rounding. Repeating an ordinary calculation at a larger precision can help,
but does not itself establish an error bound. Xcal combines directed arithmetic
with bounds on differentiation, quadrature and infinite tails, then checks the
requested accuracy after the final result is printed.

Two applications use that arithmetic directly. A heat-source program integrates
a source function into a load vector, solves the resulting discrete system and
combines load, conversion and solve error. The file interface accepts sparse
matrices and right-hand sides, performs factorization and iterative solving on
the target, writes the complete solution vector and certifies every row.

The useful unit of reuse is `libxcal.a`, its installed C headers and the `xcal`
command. A user can deploy the software build on an ordinary RV32IM target and
select the same API on an extended MyCPU. There is no Python, FLINT, SymPy or
host numerical callback in a target run. Pinned libbf supplies 32-bit-limb
arithmetic, musl supplies binary64 elementary functions and software FMA, and
newlib supplies the bare-metal C runtime.

## 2. One architecture, two optimization layers

```mermaid
flowchart TD
    A[Expression CLI and installed C API] --> B[Evaluation, derivatives, integrals, roots]
    B --> C[Directed intervals and Taylor arithmetic]
    C --> D[Shared 32-bit-limb arithmetic]
    B --> E[Enclosed heat-source loads]
    E --> F[Sparse solve and residual certificate]
    F --> G[Exact binary64 reductions]
    D --> H[RV32 software or XACC product dispatch]
    G --> I[RV32 software or XACC exact accumulator]
    H --> J[MyCPU T4]
    I --> J
```

Software improvements apply before a backend is selected: expression sharing,
constant reuse, analytic primitives, endpoint transformations, quadrature
bounds, symmetry, square symmetry and sparse preconditioning. Hardware
improvements replace arithmetic kernels under those same algorithms.
The performance experiment therefore has three comparable layers:

| Layer | CPU and software | Question answered |
|---|---|---|
| Public software | FLINT or a public exact-reduction adaptation on standard T4 | Does Xcal's software improve a matched problem and accuracy contract? |
| Xcal software | Xcal on standard T4 | What works without custom hardware? |
| Xcal hardware | The same Xcal algorithms on T4+XACC | What additional benefit comes from the extension? |

The AXI integration is a transport for the same XACC RTL. Official rv32emu
executes the whole target program and steps the generated Chisel/AXI peripheral
at each transaction. This supports large application replays without simulating
all five pipeline stages for every integer instruction. Its retired-instruction
and peripheral-clock counters remain separate. Full CPU cycle claims use only
the clocked T4 model.

The repository contains one production core. The imported T4/shared course
modules, origin hashes and reconstruction patches live under
`xcal/integrations/mycpu/`. The previous independent CPU and FPU are removed.

## 3. Numerical interface

| Operation | Result and method |
|---|---|
| `eval` | Enclosure of a real expression at an enclosed argument |
| `differentiate` | Enclosed derivative from Taylor coefficients, through order 256 |
| `integrate` | Finite or improper integral with proved arithmetic, quadrature and tail bounds |
| `integrate-weighted` | Rational algebraic endpoint weights, including logarithmic regular factors |
| `pv` | Cauchy principal value of numerator(x)/(x-pole), with automatic divided-difference regularization |
| `pv-infinity` | Symmetric limit at infinity, evaluated from the paired integrand |
| `root` | Enclosed root in a continuous sign-changing bracket; uniqueness reported when the derivative proves it |
| `solve`, `verify` | PCG for sparse symmetric positive-definite systems with Jacobi or IC(0); exact residual certificates also accept general real CSR systems |

Expressions include arithmetic, rational powers, elementary trigonometric and
hyperbolic families, their inverses, `abs`, `rootn`, `cbrt`, `sinc`, `exprel`
and logarithmic integral `li`. Constants include pi, e and Euler's constant
(`gamma`). Decimal input is parsed directly at the working precision.

For requested bits b, `--absolute` requires full width ≤ 2^-b; `--relative`
requires full width ≤ 2^-b times the smaller endpoint magnitude; `--both`
requires both. Strict relative accuracy accepts a zero-containing result only
when it is exactly [0,0]. The default mixed policy uses both requirements away
from zero and absolute width across zero. Decimal output is rounded outward
and parsed back before acceptance.

`--estimate` and the binary64 callback APIs serve applications that need a
convergence estimate. The enclosed APIs include a mathematical remainder bound.
The return status distinguishes a certified answer from an unproved domain,
unproved tail or exhausted work budget. This is essential for such inputs as
1/x across zero: an ordinary improper integral diverges even when a principal
value exists. A finite sampling algorithm cannot certify every arbitrary
function; the callback contract requires valid enclosures over entire intervals.

Precision is caller-selected and is not capped at binary64 or at the XACC
kernel's 65-word range. Increasing precision increases limb storage and work.
A strict relative request for a nonzero answer near zero also needs enough
absolute precision to resolve that answer. Root finding requires a bracket;
it does not claim to enumerate all roots of an arbitrary expression.

## 4. General simplifications and their proofs

The parser interns a reusable expression DAG. Constant nodes and common
subexpressions are evaluated once per precision; unreachable transformed nodes
are removed. These optimizations depend on the expression's structure, not its
membership in a benchmark.

**Input precision.** Disjoint enclosures of the two endpoint images give a
directed lower bound on the range width. If it exceeds the largest tolerance
compatible with the requested accuracy, additional arithmetic precision cannot
repair that fixed input interval. The decimal-owning CLI then reparses its
input more accurately. For `x-0.1+1e-100` at x=0.1 and 128 bits, this removes
the ineffective escalation to 25,600 working bits; the same enclosed answer
is reached with 800 working bits.

**Analytic primitives.** Polynomial and affine elementary forms, reciprocal
quadratics, even powers of sech and negative quadratic Gaussians have reusable
primitive constructors. For a reciprocal quadratic, completing the square
proves the denominator's sign and selects the appropriate real formula. For
sech, t=tanh(u) reduces the even-power integral to a polynomial recurrence.
Gaussian primitives use an interval erf implementation. The original domain
must be valid before endpoint evaluation can replace quadrature.

**Logarithmic endpoints.** With x=u^q/h, log(x)=q log(u)-log(h); the Jacobian
and rational weight are transformed together. The primitive recurrence
I_n(u)=u log(u)^n-n I_(n-1)(u), I_0(u)=u, uses the continuous limit
u log(u)^n→0 at the endpoint. Tail bounds prove convergence before that limit
is used. This handles whole classes such as x^(-9/10) log(x)^n and avoids
hundreds of artificial panels near zero.

**Exponential logarithmic moments.** For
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
This is a geometric majorant of the factorial tail, not an estimate from
successive sums. Directed arithmetic includes coefficient and summation error;
the final full-width test still decides acceptance. Two guard bits per R
account for Taylor cancellation because e^R≤2^(2R) for R≥0. Large carriers use interval
subdivision when this extra precision exceeds the chosen direct-series budget.
Affine factors, fractional powers, logarithm powers, phase shifts and arbitrary
positive endpoints share the same rule. Degree k=0 includes algebraic weights
without logarithms; with z=0, the first term is the complete power integral.
Ten parameter regressions use FLINT
generalized hypergeometric references; the public QUADPACK oscillatory-log
case has a separate exponential-integral reference.

**Rational Mellin moments.** A factored denominator with distinct negative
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

At integer a=m, the vanishing sum cancels the sine's zero: the ordinary
moment is `(-1)^m*S'(m)` and the logarithmic moment is
`(-1)^m*S''(m)/2`. Half-integer sine and cotangent values are exact, so zero
moments remain exactly zero. Affine slopes and coefficients are retained;
pole intervals must be positive and separated. Repeated or unresolved poles
use the existing enclosed integration path. No benchmark identifier or
reference value participates in this recognition.

**Oscillatory moments.** For x^m sin(w x^d) or cosine products, u=x^d gives
alpha=(m+1)/d. At alpha=-1/2, 0 or 1/2, the damped integral
Gamma(alpha)(epsilon-iw)^(-alpha) yields elementary limits. The implementation
checks the zero phase, power, frequency and exact cosine cancellation required
at zero. Product-to-sum uses equal carrier degree. A nondecaying zero-frequency
term rejects the shortcut. Other supported tails use integration by parts with
an explicit remainder bound. Divergent cos(x)/x and sin(x)^2/x are negative
controls, not accepted oscillatory answers.

**Enclosed quadrature.** Directed interval/Taylor arithmetic bounds an entire
panel. Certified Gauss nodes and weights, plus the analytic or derivative
remainder bound, enclose its integral. The controller increases order, precision
or subdivision according to the failed bound. A change between successive
estimates is not used as a proof of truncation error.

**Improper integrals and PV.** Algebraic and exponential/Gaussian majorants
bound infinite tails. Rational power substitutions remove endpoint weights;
logarithmic factors retain a proved tail. PV evaluates the regular divided
difference (f(x)-f(c))/(x-c) and adds f(c) log|(b-c)/(c-a)|. Taylor arithmetic
supplies the removable value at the pole without subtracting nearly equal
floating numbers. Symmetry is used only after the relevant ordinary or paired
integral has a valid convergence argument.

These mechanisms operate on arbitrary supported expressions and live
parameters. The public test harness records supplied breakpoints and explicit
changes of variables. Reference answers never appear in target expressions.

## 5. XACC mechanisms and costs

A finite binary64 product needs up to 106 significant bits and can begin at
2^-2148. Each product has magnitude below 2^2048; fewer than 2^32 products
therefore have magnitude below 2^2080. In units of 2^-2148, a signed sum needs
4229 bits, or 133 whole 32-bit words. XACC retains the published 134-word
storage, including one word beyond that aligned bound, to preserve the
existing GET/SET indices. The 140-word context appends integer carry after
the previous 139 words rather than moving the floating-point state fields.
The 4288-bit format is not a minimum-storage claim. Validity and sign-extension
metadata let updates skip unused words, including this padding. The work
reductions come from digit updates, implicit sign extension, a bounded
normalization scan and reuse of readout normalization, while preserving every
bit required by the product range and count bound.

The same 53×53 multiplier handles binary64 products and R4 unsigned
`a*b+c+carry`. START removes a separate carry-reset transaction. The first
multiplication row initializes its output directly. Symmetric squares avoid
duplicate cross products. For larger limb arrays, 53-bit packing reduces the
number of issued products; zero chunks generate no commands. All arithmetic
remains exact before the caller's directed rounding.

This is a computational tradeoff with a concrete cause. A parallel 4288-bit
adder and alignment/readout network consumes resources proportional to a wide
active datapath. A digit engine reuses much smaller arithmetic and pays update
and scan cycles. The application's scalar operations, memory accesses and
preconditioner remain shared, so the full-solve penalty is smaller than the
worst isolated-accumulator latency ratio. Wider banking could exchange more
area and routing for throughput; it cannot eliminate data movement or provide
free parallel arithmetic.

A serial 27×27 multiplier saves DSPs but adds partial-product cycles. The
selected 53×53 implementation uses the same 13 DSPs as the matched public
parallel configuration and avoids that throughput loss. Native instructions
and AXI have different transfer costs, so their multiprecision dispatch
thresholds differ. One-limb arithmetic stays in RV32 registers; large products
retain software/NTT multiplication. Sending every operation through the device
would add overhead rather than make the architecture more unified.

| Complete CPU, external RAM excluded | ECP5 logic | Flip-flops | DSPs | Routed maximum MHz, seeds 1/2/3 |
|---|---:|---:|---:|---|
| Standard T4 | 6,837 | 1,493 | 4 | 43.14 / 45.09 / 45.11 |
| T4+XACC | 12,494 | 2,695 | 13 | 37.27 / 36.84 / 37.78 |

The extension therefore costs 5,657 logic cells and nine DSPs relative to the
ordinary CPU. All cycle comparisons use the common 25 MHz timing contract.
The routed critical paths also expose a cost beyond cycle counts: standard T4
is limited by operand forwarding, while the XACC seeds alternate between
accumulator readout and issue/redirect control. Routing contributes about
19.6–20.7 ns to those extended-CPU register paths, versus 12.4–13.4 ns for
the baseline. Additional pipeline registers would change the forwarding and
command-latency contract; a 25 MHz result does not establish a maximum-frequency
optimum or a board-specific timing guarantee.

[The instruction specification](../xcal/XACC_SPEC.md) defines all encodings,
rounding modes, flags, the 140-word context, forwarding and interrupt behavior.

## 6. Applications and public data

The four pinned SuiteSparse matrices cover power networks, thermal FEM,
structural analysis and circuit simulation: `1138_bus`, `thermal1`, `bcsstk18`
and `G2_circuit`. The last has 150,102 unknowns and 726,674 stored nonzeros after
expansion. Matrix conversion changes storage format only. The original RHS is
used when supplied; otherwise the benchmark uses b=ones and records that fact.
These are linear-system benchmarks, not a complete power-flow or SPICE simulator.

The target performs preconditioning, iterations, refinement and certification,
and writes every solution component. An independent host Fraction calculation
then checks every exact binary64 row residual and componentwise backward-error
bound. The host supplies file I/O during execution and independently checks
the completed solution; the numerical solver itself executes on the target.

| Public system | Unknowns | Stored nonzeros | Preconditioner | Iterations / refinement steps | Certified backward-error upper bound |
|---|---:|---:|---|---:|---:|
| 1138_bus | 1,138 | 4,054 | IC(0) | 125 / 0 | 7.10347e-9 |
| thermal1 | 82,654 | 574,458 | IC(0) | 563 / 1 | 3.40775e-9 |
| bcsstk18 | 11,948 | 149,090 | Jacobi | 1,843 / 0 | 9.13780e-9 |
| G2_circuit | 150,102 | 726,674 | IC(0) | 586 / 1 | 1.94693e-9 |

The table rounds upper bounds upward. The certificate bounds
`max_i |b_i-(Ax)_i| / (|b_i| + sum_j |A_ij*x_j|)` by 1e-8, using exact
products and directed final readout. This measures the componentwise relative
input perturbation needed to explain the computed solution. Translating it
into error in the solution requires information about the operator's inverse.

The coupled heat example covers source integrals, load conversion, sparse
solving and a discrete forward-error certificate. For its one-dimensional
Dirichlet operator, ||A^-1||_inf ≤ (n+1)^2/8, so that factor times the enclosed
load error plus residual bounds the discrete solution error. A continuum PDE
error additionally requires a discretization analysis; the output is named
`discrete_forward_error_upper` to identify the mathematical quantity.

## 7. Comparison protocol and evidence

[Public benchmark coverage](PUBLIC_BENCHMARK.md) records the complete suites,
normalizations, independent references and matched output requirements. The
performance corpus fixes all six one-dimensional Genz families at a 3×3
parameter grid, plus nine applicable public FLINT examples. Both sides use
RV32IM, the same compiler options and runtime, and the same relative enclosure
width. Cold execution and repeated-call throughput are reported separately.

FLINT receives a precision-guard search and an additional compiled analytic
implementation wherever a general closed form exists. The strongest valid
FLINT result remains in the comparison. A generic quadrature speedup is not
presented as a speedup over that stronger analytic competitor. Linked size,
peak heap, instruction counts and native CPU cycles answer different questions.

| RV32IM, all 63 cases | 128 bits | 512 bits |
|---|---:|---:|
| Strongest FLINT / Xcal, cold instruction geometric mean | 0.1045 | 0.1243 |
| Strongest FLINT / Xcal, repeated-call geometric mean | 0.1072 | 0.1432 |
| Xcal cold wins against strongest FLINT | 2/63 | 1/63 |
| General-quadrature FLINT / Xcal, cold geometric mean | 12.8436 | 72.5411 |

The strongest analytic software is faster overall. Xcal's linked client has
437,784 bytes of text and initialized data, versus 6,900,892 for the general
FLINT client. This records a footprint/performance choice, rather than a
calculus speed record. Compiled formulas remove dynamic DAG interpretation,
intermediate interval construction and domain dispatch; FLINT also supplies
specialized elementary-function algorithms. Xcal retains a runtime expression
interface and a compact limb implementation.

The extension also executes multiprecision calculus kernels. The following
complete programs use the same algorithm and print identical bounds on both
T4 configurations. [All arguments and XACC counts](CORE_RESULTS.csv) accompany
the measurements; positive percentages mean fewer cycles with the extension.

| Complete program | Standard T4 cycles | T4+XACC cycles | Cycles saved |
|---|---:|---:|---:|
| Polynomial integral, 128 bits | 301,783 | 303,567 | −0.59% |
| Expression evaluation | 3,266,655 | 3,157,647 | 3.34% |
| Fourth derivative, 256 bits | 2,739,672 | 2,704,227 | 1.29% |
| Cubic root, 1,024 bits | 4,167,787 | 3,612,963 | 13.31% |
| Gaussian integral, 512 bits | 11,899,328 | 10,675,643 | 10.28% |
| Reciprocal quadratic, 512 bits | 4,308,718 | 4,055,208 | 5.88% |
| Hyperbolic integral, 512 bits | 7,505,346 | 7,002,834 | 6.70% |
| Cauchy PV, 256 bits | 22,172,654 | 21,875,960 | 1.34% |
| Infinite integral, 256 bits | 5,311,520 | 5,262,947 | 0.91% |
| Weighted integral, 128 bits | 24,417,795 | 24,221,568 | 0.80% |
| Symmetric PV at infinity, 128 bits | 7,031,759 | 7,028,321 | 0.05% |
| Complete heat-source pipeline | 12,591,588 | 12,403,087 | 1.50% |

Integer multiplication is only part of interval evaluation. Parsing, division,
elementary functions, error bounds and control remain scalar work. An analytic
polynomial uses so few products that dispatch and carry-state setup cost more
than the saved multiply instructions; longer significands amortize those costs.
The complete public corpus independently measures this same hardware increment.
Across all 63 public cases at 128 bits, XACC improves 40 cases. The geometric
mean speedup is 1.0035×, with individual ratios from 0.9956× to 1.0793×.
At this precision, short limb arrays leave little product work to amortize
instruction issue and carry readout. The shared unit's large exact-reduction
gain therefore does not imply a comparable gain for low-precision calculus.
The [generated summary](PUBLIC_SUMMARY.json) retains both distributions.

The exact-software comparison gives public xsum an error-free TwoProduct
front end and tests floating expansions of lengths 2, 4 and 8. Out-of-range
products and signed-zero cases use the exact full-range fallback. Global dot
kernels change while CSR reduction, solving and certification remain shared;
this is an explicit hybrid comparison, not a claim that upstream xsum itself
implements full-range exact products.

| Complete 1138_bus solve | Retired instructions on official rv32emu |
|---|---:|
| TwoProduct + xsum | 1,522,584,204 |
| TwoProduct + two-term expansion + xsum spill | 1,813,123,397 |
| TwoProduct + four-term expansion + xsum spill | 1,871,289,683 |
| TwoProduct + eight-term expansion + xsum spill | 1,871,336,828 |

The fastest variant takes 2,088,476,768 cycles when replayed on T4. Xcal software
takes 1,833,918,934 cycles; adding XACC reduces that to 520,254,884, or 4.01×
faster than the strongest tested public-software adaptation. All complete
solution vectors agree bit for bit. Floating expansions require serial
error-free additions and comparisons; without an FPU, these expand into
integer software operations. The selected exact-integer path instead extracts
significands once and updates accumulator words. This explains why adding an
expansion before xsum hurts this RV32IM workload; it does not imply that
expansions are slower on machines with native FMA.

The public hardware comparison replaces only the accumulator in the same T4
netlist. Polkadot is pinned and unmodified, configured for 11 exponent bits,
52 fraction bits and 32 guard bits. Its values and flags are characterized
separately. Both solve the same complete system. The ECP5 comparison uses the
same device, package, speed grade, wrapper, synthesis flow and three seeds.
External RAM is excluded from both full-CPU boundaries. No board power or
silicon energy result is inferred from LUT counts.

## 8. Relation to prior work and the course

Exact accumulation is established work. Koenig et al.'s
[ARITH 2017 accelerator](https://davidbiancolin.github.io/papers/arith17.pdf)
already uses a 4288-bit complete register, segmented updates and metadata for
repeated bits on a RISC-V system. Its cache-connected throughput architecture
and reported ASIC results are not an ECP5 full-T4 comparison; its published
rounding interface uses truncation. Xcal's contribution is the verified
five-rounding-mode integration, shared multiprecision product path, precise
T4 execution and complete certified applications under one resource budget.

The [ARITH 2023 exact fused dot-product operators](https://arith2023.arithsymposium.org/papers/Exact%20Fused%20Dot%20Product%20Add%20Operators.pdf)
study parallel bounded-arity operators and bit compression. They establish
that eliminating redundant sign/alignment work is prior art. Their ASIC
area/delay numbers cannot be ranked against FPGA LUT counts. Public FP16/FP8
and single-precision accumulators also have different exponent ranges and
rounding contracts. The inventory distinguishes those contracts before any
performance comparison.

The [2026 course requirements](https://hackmd.io/@sysprog/arch2026-projects)
ask for a demonstrable state-of-the-art result, complete reproducible English
source/report/development materials, a personal presentation and an AI defense.
This project addresses the architecture requirement through MyCPU T4, custom
instruction design, hazards, traps, exact arithmetic, full applications and
matched resource/cycle measurements. Its numerical frontend exposes a reusable
application interface instead of making the CPU an isolated instruction demo.

Current listed topics include a compact exact FIR core, CFU integration, branch
prediction and Zve32x. Their published pages specify contracts and ambitious
comparison criteria. The [FIR project specification](https://hackmd.io/@sysprog/BkjGdD4xme)
provides a concrete comparison of evaluation depth:

| Evaluation requirement | FIR topic's stated target | Xcal's executed experiment |
|---|---|---|
| Exact contract | Fixed 31-tap filter with a bit-exact 45-bit accumulator | Full-range binary64 products, five final rounding modes, exact integer products and certified output widths |
| Hardware cost and timing | Matched Nangate45 flow; area ranking at three placement utilizations and a throughput requirement | Complete T4 boundaries, matched ECP5 flow, three route seeds, capacity and timing results for both CPU configurations and the public accumulator |
| Application benefit | At least 3× over the fastest correct RV32IM software on complete sample blocks | 4.01× over the strongest tested exact-software adaptation on the complete public power-network solve; additional full thermal, structural and circuit solves |

These establish comparable expectations for integration and evidence. The
different computations and technologies have separate performance metrics;
the FIR page states project targets rather than completed student measurements.
The student's own English video, defense and instructor topic confirmation are
separate course deliverables.

## 9. Reproduction and reading order

Start with the [Chinese guide](CURRENT_GUIDE_ZH_TW.md), then follow
[REPRODUCE.md](REPRODUCE.md) for the software, target, CPU and FPGA commands.
The [development log](DEVELOPMENT.md) records design decisions and evidence.
Public headers define ownership, accuracy and context requirements. The release
audit checks source/executable hashes, counters, full outputs, exact certificates
and physical reports without running archived executables.
