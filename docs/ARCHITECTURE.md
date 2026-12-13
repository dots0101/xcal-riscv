# Two numerical paths through one multiplier

Consider the steady heat problem $-u''(x)=q(x)$ with $u(0)=u(1)=0$.
The [heat client](../xcal/examples/heat_pipeline.c) needs both a calculus
routine and a linear solver. With spacing $h=2^{-k}$ and interior points
$x_i=ih$, it forms

$$
b_i=h\int_{x_i-h/2}^{x_i+h/2}q(x)\,dx,\qquad
-u_{i-1}+2u_i-u_{i+1}=b_i .
$$

The integral has a multiprecision error bound. The matrix has binary64
entries. At the handoff the client bounds the difference between each
stored load and both endpoints of its enclosure. After solving, it
combines the load error and the residual to bound the discrete solution.
The [worked example](EXAMPLES.md#from-an-integral-to-a-temperature)
uses $q(x)=1$ and $q(x)=e^{-x^2}$.

[Architecture diagram](../README.md#xcal-on-mycpu-t4) ·
[Source map](../xcal/README.md#find-the-implementation) ·
[Processor integration](../xcal/integrations/mycpu/README.md)

For a standalone integral, run `xcal integrate 'exp(-x*x)' 0 1 1024 --both`.
The same expression evaluator serves both clients.

## 1. Parsing and ownership

[The file client](../xcal/examples/xcal_tool.c) dispatches calculus
commands to [calculus_command.c](../xcal/examples/calculus_command.c).
`parse_request` separates trailing accuracy switches from positional
arguments. `solve_enclosed` keeps the decimal text available while
choosing the input precision. `print_bounds` rounds outward and reads
the strings back to check the requested width.

[The expression parser](../xcal/src/calculus/xc_expression.c) stores the
expression as a directed acyclic graph. In `exp(-x*x)` both references
to x share an input node. A node records its operation, children and
available facts about degree and sign. These facts support domain checks
and substitutions. A failed recognition leaves the original graph
available for numerical integration.

The caller owns the context and the compiled expression. Cached
constants, temporary values and any cached primitive belong to that
expression. A C client can compile once and evaluate at many points.
[enclosed_client.c](../xcal/examples/enclosed_client.c) shows the
cleanup order.

## 2. Choosing a numerical method

The finite integral in this example uses the identity

$$
\int_a^b e^{-x^2}\,dx =
\frac{\sqrt{\pi}}{2}\left(\operatorname{erf}(b)-\operatorname{erf}(a)\right).
$$

Two endpoint evaluations replace a panel calculation. For
`exp(sin(x)+x*x/3)` the graph yields no supported primitive. The
integrator subdivides the interval or raises its order until the sum
of arithmetic and truncation bounds fits the requested width.

| Operation | First place to read | Responsibility |
|---|---|---|
| Point value | [xc_point.c](../xcal/src/calculus/xc_point.c) | Evaluate the graph at a given precision. |
| Derivative | [xc_taylor.c](../xcal/src/calculus/xc_taylor.c) | Propagate a vector of Taylor coefficients. Coefficient k is the derivative divided by k!. |
| Bracketed root | [xc_enclosure.c](../xcal/src/calculus/xc_enclosure.c) | Contract a bracket with interval Newton or bisection. Track uniqueness separately. |
| Finite and improper integrals | [xc_tail.c](../xcal/src/calculus/xc_tail.c) | Dispatch finite pieces, transformed endpoints, oscillatory moments and tail bounds. |
| Reflected moments | [xc_trig_integral.c](../xcal/src/calculus/xc_trig_integral.c) | Map endpoints through sine or cosine and enclose a residual interval after reflection. |
| Quadrature | [xc_gauss.c](../xcal/src/calculus/xc_gauss.c) and [xc_analytic.c](../xcal/src/calculus/xc_analytic.c) | Evaluate bounded Gauss rules and establish a remainder bound. |

A callback may also supply its own interval Taylor coefficients.
They must enclose the function over the entire supplied interval.
[The numerical arguments](NUMERICS.md) explain the assumptions behind
the error estimates and the conditions for accepting an enclosure.

## 3. How the multiplier is shared

### Long integer products

The multiprecision library stores significands in 32-bit words. For a
short product, the native backend can issue `IMAC.START` and `IMAC`.
Each instruction returns the low word of $ab+c+\mathrm{carry}$ and keeps
the high word for the next step.

For a long product the [packing code](../xcal/src/reduction/xc_mp_acc.c)
can instead split the integers into chunks of at most 53 bits.

$$
A=\sum_i a_i2^{53i},\qquad
B=\sum_j b_j2^{53j},\qquad
AB=\sum_{i,j}a_ib_j2^{53(i+j)} .
$$

The backend encodes each nonzero chunk with its position. The value
$a_i 2^{53i-1074}$ is exactly representable in binary64. Each product
therefore carries a common factor of $2^{-2148}$, the accumulator's
unit. Reading the words with `GET` before rounding recovers the complete
integer product. Squaring evaluates each off-diagonal product once
and doubles it. The packed path handles up to 65 input words. Additional
carry rows extend the native path to 80 words. Larger inputs fall back
to software.

### Exact dot products

For a row of a sparse matrix, the inputs already are binary64 numbers.
The unit aligns their complete products in a 134-word (4,288-bit)
fixed-point accumulator. A dot product reads the rounded sum once.
The [solver](../xcal/src/linalg/xc_sparse.c) uses those reductions in
matrix-vector products and conjugate-gradient updates. Its scalar updates
still round in binary64. The [verifier](../xcal/src/linalg/xc_verify.c)
checks the final vector against the original rows using directed bounds.

These [recorded counters](../xcal/study/measurements.zip) show the
difference between the paths. `PRODUCT` feeds the shared accumulator.
`IMAC` includes starts of new carry chains.

| Complete T4 run | PRODUCT | IMAC | Record inside the archive |
|---|---:|---:|---|
| Gaussian integral, 2,048 bits | 666,138 | 180,650 | `rtl/gauss-2048-auto.log` |
| Cube root of two, 2,048 bits | 187,432 | 77,657 | `rtl/root-2048-auto.log` |
| `bcsstk04` solve, zero added waits | 304,012 | 0 | `sparse/bcsstk04-0-xacc/console.txt` |

The first two rows use the [production CLI](ISA.csv).
The [sparse solve](SPARSE.csv) uses a Jacobi preconditioner. Its 69
iterations end with a componentwise backward error below $10^{-8}$.

## 4. Where the processor enters

| CMake backend | Execution path | Measurement |
|---|---|---|
| `software` | Standard integer instructions on T4 or rv32emu | T4 cycles or interpreter instruction counts, recorded separately |
| `custom1` | Integer registers and the XACC execution unit in MyCPU T4 | Simulated pipeline cycles and XACC operation counts |
| `mmio` | The rv32emu guest drives a memory-mapped AXI adapter | Target instruction counts and bus clocks |

The [T4 integration](../xcal/integrations/mycpu/README.md) issues a custom
operation when it reaches the memory stage. The processor waits for
completion before committing the result. The native and AXI paths
are alternative integrations of [the same execution unit](../xcal/rtl/README.md). The [instruction specification](../xcal/XACC_SPEC.md)
defines operand encoding, carry state, context handling and exceptions.

## Changing the implementation

* Keep public C declarations in `include/`. Shared implementation types
  belong in `src/internal/`. A new primitive needs a domain test, a
  positive case and a similar expression that must fall back.
* Follow the root [.clang-format](../.clang-format) for project C code.
  Keep the public `xc_` prefix for library entry points and use file-local
  helpers for a single implementation. Use clang-format 20 with four
  spaces, a 100-column limit and the existing include order. Leave
  generated tables and upstream code byte-for-byte intact.
* Use descriptive helper names in experiment scripts. Keep numerical
  oracle code in `tools/oracles/` and comparator code in `study/` or
  `benchmarks/`. Format new Python with Black at 100 columns.
* Add CLI examples to the [command tables](EXAMPLES.md).
  [test_examples.py](../xcal/tests/test_examples.py) executes the rows
  directly and checks the displayed digits and error statuses.
* Compare numerical results before measuring speed. The [study guide](../xcal/study/README.md)
  describes how to rebuild controls, run paired measurements and
  regenerate the source manifest when experimental inputs change.
