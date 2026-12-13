# When does π/2 change?

Start with the integral of sinc on the positive half-line. Multiply the
integrand by sinc(x/3), then by sinc(x/5), and keep adding odd
denominators. The first seven answers are all π/2. The eighth first differs
in the eleventh decimal place.

The same experiment with an extra cosine takes much longer to reveal
the change. Here `sinc(0) = 1` and `sinc(x) = sin(x)/x`. With `d = 2n+1`
as the last denominator, the two experiments are

$$
B_d=\int_0^\infty \prod_{j=0}^n
  \operatorname{sinc}\left(\frac{x}{2j+1}\right)\,dx,
\qquad
C_d=\int_0^\infty \cos(x)\prod_{j=0}^n
  \operatorname{sinc}\left(\frac{x}{2j+1}\right)\,dx.
$$

Since cos(x) sinc(x) = sinc(2x), the initial value of the second sequence
is π/4. The common formulation with `2 cos(x)` doubles every value of
C and leaves its relative deficit unchanged. See Hanspeter Schmid's
[Two curious integrals and a graphic proof](https://ems.press/content/serial-article-files/45494)
for a geometric illustration of the two thresholds.

## Run the experiment

From `xcal/`, after the [host build](../README.md#build-and-run), run

```sh
python examples/borwein.py --exe build/host/xcal --csv build/borwein.csv
python tests/test_borwein.py --csv build/borwein.csv
```

The first command computes 71 enclosures at 640 bits. The second checks
them using integer arithmetic and rational bounds on π. Add
`--exe build/host/xcal` to the second command to evaluate all 71 original
products at x = 1.25 against FLINT. This last check needs the
[development dependencies](../xcal/requirements-test.txt).

The table shows the last equal value and the next four values. Each
entry is the fractional decrease from the initial value. For example,
the first column of numbers gives `1 − B_d / (π/2)`.

| d | Plain deficit | d | Cosine deficit |
|---:|---:|---:|---:|
| 13 | 0 | 111 | 0 |
| **15** | **1.470628135006 × 10⁻¹¹** | **113** | **1.484870809191 × 10⁻¹³⁸** |
| 17 | 1.192038161516 × 10⁻⁸ | 115 | 5.151134683389 × 10⁻¹⁰⁹ |
| 19 | 9.337389056176 × 10⁻⁸ | 117 | 2.270941261963 × 10⁻⁹⁷ |
| 21 | 2.771366765144 × 10⁻⁷ | 119 | 2.910329030851 × 10⁻⁹⁰ |

The [complete CSV](BORWEIN.csv) stores both decimal endpoints. `overlap`
means that the numerical enclosures alone cannot separate the result
from the initial value. The exact volume calculation establishes equality
in those rows. Import the endpoint columns as text to preserve their digits.

## Why the pattern breaks

Let a = 1 for B and a = 2 for C. For each odd k from 3 to d, take an
independent uniform variable on [−1/k, 1/k] and call their sum S.
Its characteristic function is the product of the corresponding sinc
factors. Multiplication by sinc(ax) adds an independent uniform variable
on [−a,a]. Fourier inversion at zero gives the integral as

$$
I_d = \frac{\pi}{2a}\Pr(|S|\le a).
$$

The largest possible sum is `R = 1/3 + 1/5 + … + 1/d`. While R ≤ a,
the entire box of possible inputs lies inside the allowed band. The first
denominators that put a corner outside are 15 and 113. At 113 the
excess is only about 0.003287, and the corner is 56-dimensional.
The first 137 digits after the decimal point agree with π/4.
The first differing digit is the 138th.

## What Xcal integrates

For d = 1 the example calls the improper integrator directly. For
longer products the [driver](../xcal/examples/borwein.py) constructs an
equivalent finite integral. Let `w_k = 2/k` be the side lengths of the
box, `h = R − a` and `t₊ = max(t,0)`. A corner of height h has volume
`h₊^n / n!`. If it reaches a side of the box, inclusion-exclusion removes
the excess. Both corners contribute equally. The relative deficit is

$$
D = \frac{2}{n!\prod_k w_k}
\sum_{J}(-1)^{|J|}\left(h-\sum_{k\in J}w_k\right)_+^n.
$$

The driver supplies rational lengths and skips faces whose contribution
is zero. Xcal evaluates the powers and integrates the cross section on
[0,1], using the identity
$\int_0^1 x^{n-1}\,dx = 1/n$ to obtain the factorial above.
The program computes the deficit from the returned intervals before
converting the small difference to a display number.

The [integer check](../xcal/tests/test_borwein.py) rescales all lengths
to a common integer unit, computes successive finite differences of
the truncated power, and checks containment of the resulting rational
multiple of π. This experiment exercises a family-specific reduction.
The [mixed integral experiments](REPORT.md#3-general-integration-and-the-cost-of-building-rules)
measure general quadrature separately.
