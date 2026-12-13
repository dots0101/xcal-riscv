# From an expression to a RISC-V instruction

Consider `xcal integrate 'exp(-x*x)' 0 1 1024 --both`. The command
requests an enclosure of a definite integral. Three decisions determine
the work. The parser builds a reusable representation of the function.
The integrator selects a method whose error it can bound. The arithmetic
backend carries out the required products on the chosen processor.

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

## 3. Representing large products

The multiprecision library uses arrays of 32-bit words on both host
and RV32. A 1,024-bit significand already needs 32 words before guard
bits. The [multiplication backend](../xcal/src/reduction/xc_mp_acc.c)
selects a packed product when it fits, uses integer carry operations
for the outer rows of larger products, and falls back to software
outside the supported range.

The sparse solver uses the same hardware for another purpose. A row
dot product may contain large terms that nearly cancel. XACC aligns
each full binary64 product in a 134-word fixed-point accumulator and
rounds once at readout. This lets the [solver](../xcal/src/linalg/xc_sparse.c)
and the [residual checker](../xcal/src/linalg/xc_verify.c) use the same
arithmetic contract across processor configurations.

## 4. Where the processor enters

| CMake backend | Execution path | Measurement |
|---|---|---|
| `software` | Standard integer instructions on T4 or rv32emu | T4 cycles or interpreter instruction counts, recorded separately |
| `custom1` | Integer registers and the XACC execution unit in MyCPU T4 | Simulated pipeline cycles and XACC operation counts |
| `mmio` | The rv32emu guest drives a memory-mapped AXI adapter | Target instruction counts and bus clocks |

The [T4 integration](../xcal/integrations/mycpu/README.md) issues a custom
operation when it reaches the memory stage. The processor waits for
completion before committing the result. The [instruction specification](../xcal/XACC_SPEC.md)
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
