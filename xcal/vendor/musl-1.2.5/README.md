# Included binary64 elementary mathematics

This directory contains the actual portable C implementation bodies of the
selected double-precision functions from musl 1.2.5. They are compiled into
`libxc_math.a` / `libxc_math_rv32.a`; no system `libm` is used to implement them.

Upstream: https://musl.libc.org/releases/musl-1.2.5.tar.gz

Upstream source archive SHA-256:
`a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4`

The release archive was retrieved from Debian's upstream orig archive mirror.
Its SHA-256 matched the Debian Sources index. `manifest.json` records the
original paths and hashes of each unmodified upstream file. `COPYRIGHT` and
each file's original license notices are retained. The algorithms are credited
to their upstream authors, including Sun, FreeBSD contributors, Arm, and musl.

## Local adaptation

- `adapter/rename.h` namespaces public symbols as `xc_*` and internal symbols
  as `xc_private_*` at compile time. Upstream function bodies are unchanged.
- The small private `math.h`, `endian.h`, and `fp_arch.h` headers supply exactly
  the portable types, constants, and declarations used by this subset. They
  remove the need for a target libc installation.
- `adapter/compositions.c` implements integer-degree real roots, arbitrary-base
  logarithms, and reciprocal trigonometric/hyperbolic function families using
  the included primary functions. It also handles real branches and extreme
  inputs where a naive reciprocal would overflow.

The binary64 implementation uses nearest-even arithmetic. Build flags disable
unsafe fast-math and implicit multiply-add contraction. The RV32IM build uses
GCC's software floating-point runtime (`libgcc`) for basic IEEE arithmetic and
integer helpers; the transcendental functions themselves are the C bodies here.

All functions use the real principal branch. Domain errors return NaN, poles
return signed infinity where defined, and overflow/underflow follow binary64
arithmetic. There is no global `errno`, no heap allocation, and no mutable
library state. Roots of negative numbers are real for odd integer degree.

## Function coverage and implementation

The public interface contains 56 functions: 41 upstream primitives and numerical
helpers plus 15 compositions implemented for this project.

| Family | Included functions | Main mechanism |
| --- | --- | --- |
| Powers and roots | `pow`, `powi`, `sqrt`, `cbrt`, `rootn` | Exponent decomposition, table-based logarithm/exponential, integer Goldschmidt square-root iterations with a final rounding decision; reduced-exponent real roots |
| Exponentials | `exp`, `exp2`, `expm1` | Range reduction, table lookup, short polynomial kernels, explicit overflow/subnormal handling |
| Logarithms | `log`, `log2`, `log10`, `log1p`, `logbase` | Significand/exponent decomposition, table/rational approximations, stable near-one formulas |
| Trigonometric | `sin`, `cos`, `tan`, `sec`, `csc`, `cot` | Small argument kernels and multiword argument reduction for large binary64 inputs |
| Inverse trigonometric | `asin`, `acos`, `atan`, `atan2`, `asec`, `acsc`, `acot` | Range transformations, rational kernels, quadrant handling, stable endpoint identities |
| Hyperbolic | `sinh`, `cosh`, `tanh`, `sech`, `csch`, `coth` | Exponential/expm1 formulas selected for magnitude and cancellation behavior |
| Inverse hyperbolic | `asinh`, `acosh`, `atanh`, `asech`, `acsch`, `acoth` | Square-root and log1p identities with stable near-boundary and extreme-input branches |
| Supporting operations | `hypot`, `floor`, `ceil`, `trunc`, `round`, `fabs`, `copysign`, `fmod`, `remainder`, `remquo`, `scalbn`, `scalbln`, `frexp`, `ldexp`, `nextafter`, `fmax`, `fmin`, `fdim` | Scaling, exact bit manipulation, integer remainders, controlled rounding |

Arithmetic combinations and compositions of these primitives form the ordinary
real elementary-function language. A finite floating-point implementation maps
that language to binary64 values, including its defined NaN/infinity and branch
semantics. The public API does not use symbolic antiderivative tables.

### Stable derived formulas

Near `abs(x)=1`, evaluating `acos(1/x)`, `asin(1/x)`, `acosh(1/x)`, or
`atanh(1/x)` directly amplifies the error introduced by the rounded reciprocal.
The local implementations instead use:

- `asec(x) = atan2(sqrt((abs(x)-1)*(abs(x)+1)), sign(x))` near the endpoint;
- `acsc(x) = sign(x)*atan2(1,sqrt((abs(x)-1)*(abs(x)+1)))` near the endpoint;
- `asech(x) = log1p(((1-x)+sqrt((1-x)*(1+x)))/x)` near one;
- `acoth(x) = sign(x)*log1p(2/(abs(x)-1))/2`.

For integer-degree roots, first write `abs(x)=m*2^e` using `frexp`, then split
`e=q*n+r`. The evaluation is `2^q * exp2((r+log2(m))/n)`. This prevents the
rounded representation of `1/n` from being multiplied by the full large
logarithm of the input. Degrees two and three select their dedicated kernels.

The source contains magnitude branches to avoid overflow in the identities
themselves. `results/math_stability.json` records reproducible regression cases
and the improvement over the naive reciprocal compositions.

## Rebuild

```sh
python3 tools/build_math.py --target host
python3 tools/build_math.py --target rv32
python3 tests/test_math.py --samples 256 --target
```

Use `include/xc_math.h` from application code. Native and target builds expose
the same function names. Full function declarations are included in that file.

The validation script uses mpmath at 110 decimal digits and exact Python
fractions for remainders. Its target mode compiles the same source bodies into
an RV32IM ELF and runs the complete corpus with QEMU. It verifies binary64
results against the validated host build bit for bit, allowing only NaN payload
differences. The corpus includes signed zero, subnormals, domain boundaries,
large trigonometric arguments, exponent extremes, and random values.
