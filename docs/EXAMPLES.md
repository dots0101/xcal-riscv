# A tour of Xcal

Build the [host tools](../README.md#build-and-run), then work in `xcal/`.
In the tables, replace `xcal` with `build/host/xcal`, or add `build/host`
to your PATH. Use `.exe` on Windows. The displayed values are rounded
for reading. The program writes decimal strings for the full bounds so
that a JSON reader can keep every digit.

## Read a result

```sh
build/host/xcal integrate 'exp(-x*x)' 0 1 128 --both
```

The Gaussian integral starts with `0.74682413281242702539`. The fields
`lower` and `upper` enclose the answer. With `--both`, the full width must
fit both an absolute and a relative tolerance of 2⁻¹²⁸. Here `panels` is
zero and `function_evaluations` is two. Xcal evaluated a primitive at
the endpoints. Changing the expression in the next table makes the
integrator construct and check a panel.

$$
\int_0^1 e^{-x^2}\,dx=\frac{\sqrt{\pi}}{2}\operatorname{erf}(1),\qquad
\int_0^1 e^{\sin x+x^2/3}\,dx\approx 1.876550129616.
$$

| Command | Value | What to look for |
|---|---:|---|
| `xcal integrate 'exp(-x*x)' 0 1 128 --both` | `0.746824132812` | Compare with √π erf(1)/2. |
| `xcal integrate 'exp(sin(x)+x*x/3)' 0 1 128 --both` | `1.87655012962` | One panel and 35 evaluations at this precision. |
| `xcal integrate 'sin(x)/(3+4*cos(x)^2)' 1.25 0.25 128 --both` | `-0.142093879594` | Reversed limits flip the sign. Substitute u = cos(x). |
| `xcal integrate 'x*sin(x)/(1+cos(x)^2)' 0 3.1415926535897932384626433832795028841971693993751 128 --both` | `2.46740110027` | The upper bound is close to π. Reflection includes the small interval between them. |

To repeat the [512-bit quadrature case](REPORT.md#3-general-integration-and-the-cost-of-building-rules),
run `build/host/xcal integrate 'exp(sin(x)+x*x/3)' 0 1 512 --relative`.
The same interval still takes one panel. The evaluation count rises to 100.

## Cancellation and derivatives

The expression language uses `x`, decimal literals, `pi`, `e` and `gamma`.
Write multiplication explicitly and use `^` for powers. Parentheses
make negative exponents unambiguous. The final integer in a derivative
command selects the order, which defaults to one.

| Command | Value | What to look for |
|---|---:|---|
| `xcal eval 'exp(x)-1' 1e-100 128 --relative` | `1.00000000000e-100` | Subtraction loses leading digits. Compare `working_bits` with `precision_bits`. |
| `xcal eval 'sinc(x)+exprel(x)' 0 128 --both` | `2` | Both removable singularities have value one at zero. |
| `xcal differentiate 'log(x)' 1e-100 128 1 --relative` | `1.00000000000e100` | The derivative is 1/x. The neighborhood stays on the positive side. |
| `xcal differentiate 'exp(sin(x))' 0.125 128 4 --both` | `-4.00300143752` | The fourth derivative is 4! times the fourth Taylor coefficient. |
| `xcal differentiate 'abs(x)' 0 128 1` | `exit 4` | The one-sided slopes disagree. |

## Singularities, infinite tails and principal values

In `integrate-weighted` the four integers specify two rational powers.
The command integrates the supplied regular factor times
`x^(p/q) (1-x)^(r/s)` on [0,1]. With both powers equal to −1/2 the
area is π. The oscillatory examples use convergence arguments described
in [Numerics](NUMERICS.md).

| Command | Value | Interpretation |
|---|---:|---|
| `xcal integrate 'log(x)/sqrt(x)' 0 1 128 --both` | `-4` | An integrable logarithmic endpoint. |
| `xcal integrate-weighted '1' -1 2 -1 2 128 --both` | `3.14159265359` | The beta integral with two singular endpoints. |
| `xcal integrate 'sin(x)/x' 0 inf 128 --both` | `1.57079632679` | The first member of the [Borwein sequence](BORWEIN.md). |
| `xcal integrate 'cos(x*x)' 0 inf 128 --both` | `0.626657068658` | The Fresnel integral √(π/8). |
| `xcal integrate '1/x' -1 1 128` | `exit 4` | Each side of the ordinary integral diverges. |
| `xcal pv 'exp(x)' -1 1 0 128 --both` | `2.11450175075` | The expression is the numerator of exp(x)/x. The pole is 0. |
| `xcal pv-infinity '(x+1)/(1+x*x)' 128 --both` | `3.14159265359` | Pair ±x before taking the limit. The odd part cancels. |
| `xcal pv-infinity 'x/(1+x*x)' 128 --absolute` | `0` | The interval straddles zero. Absolute width is useful here. |

## Roots and accuracy

| Command | Value | Interpretation |
|---|---:|---|
| `xcal root 'x^3-2' 1 2 128 --both` | `1.25992104989` | The bracket contains the cube root of 2. |
| `xcal root 'cos(x)-x' 0 1 128 --both` | `0.739085133215` | A fixed point of cosine. The output proves uniqueness on this bracket. |
| `xcal eval 'pi' 0 128 --estimate` | `3.14159265359` | Returns `value` and labels its guarantee as `estimate`. |
| `xcal eval 'x' 1 128 --both --relative` | `exit 2` | Conflicting accuracy requests are invalid. |

The [cube-root experiment](ROOTS.md#cube-root-of-two) raises the
precision of the first command to 2,048 bits and measures the cost
of bisection and interval Newton on the same bracket.

The default mixed policy switches to an absolute tolerance if the
enclosure contains zero. Strict relative accuracy there requires exactly
[0,0]. Exit 4 means the program could not certify the request. Check the
domain, the convergence of the integral and the work limit before
increasing precision.

## From an integral to a temperature

```sh
build/host/heat-pipeline 3 1
build/host/heat-pipeline 5 'exp(-x*x)'
```

The [heat example](../xcal/examples/heat_pipeline.c) solves
$-u''(x)=q(x)$ with $u(0)=u(1)=0$. The [discretization](ARCHITECTURE.md)
partitions [0,1]
into 2ᵏ intervals. It integrates the source around each interior node,
assembles the load vector and solves the tridiagonal system. The first
command uses seven unknowns. The exact center temperature for this load
is 1/8. A host run returned `0.12499999999999997` with a discrete error
bound of `3.33e-16` (rounded). The Gaussian load gives about
`0.0953448920` on the finer grid. The bound covers the discrete system.
Mesh refinement addresses the separate discretization error.

## Solve a matrix and check the saved answer

```sh
python tools/import_matrix.py examples/data/two_nodes.mtx build/two.xcsr --rhs examples/data/two_nodes_rhs.mtx
build/host/xcal solve build/two.xcsr build/two.mtx jacobi 1e-12
build/host/xcal verify build/two.xcsr build/two.mtx 1e-12
```

The equations are 2u − v = 1 and −u + 2v = 0. The saved Matrix Market
vector contains approximately (2/3, 1/3). The second command took two
iterations. The last command reads the file back, computes the residual
using exact products and sums, and reports a componentwise backward
error below 2.1 × 10⁻¹⁷. Try changing one component of a copy of the
vector and run `verify` on the copy.

For C callers, [the installed-package example](../xcal/examples/enclosed_client.c)
shows allocation, expression ownership and cleanup. The
[library map](../xcal/README.md) links the callback, vector and sparse APIs.
