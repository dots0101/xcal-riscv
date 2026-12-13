# Binary64 mathematics from musl 1.2.5

The unmodified portable C bodies in this directory compile into the single
installed `libxcal.a`. `manifest.json` records original paths and SHA-256
hashes. `COPYRIGHT` and the individual license notices retain attribution to
musl, Sun, FreeBSD, Arm and other upstream authors.

The original archive is [musl 1.2.5](https://musl.libc.org/releases/musl-1.2.5.tar.gz),
SHA-256 `a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4`.
The separately retrieved FMA file is pinned to the same release and recorded
in the manifest.

## Adaptation

`adapter/rename.h` namespaces exported functions as `xc_*` and private helpers
as `xc_private_*`. The private headers provide the declarations used by this
subset. `compositions.c` implements integer roots, arbitrary-base logarithms
and reciprocal trigonometric/hyperbolic functions from the included primitives.
Near branch boundaries it uses factored products, `atan2` and `log1p` to avoid
amplifying reciprocal rounding. Integer roots split the binary exponent before
evaluating the fractional power, avoiding overflow in intermediate identities.

`xc_fma` wraps the pinned integer-significand FMA implementation. For a zero
addend and two nonzero operands, a single multiplication supplies the correctly
rounded product and its zero sign. This corrects the upstream composition
`x*y+z`, which can change a negative underflowed zero to positive zero after
adding +0. The original upstream body remains unchanged. The target FMA suite
checks 11,331 exact rational references, including cancellation and subnormals.

The public header provides 57 functions: 42 upstream primitives/helpers and
15 compositions. Families include powers and roots, exponential/logarithmic,
trigonometric/hyperbolic and inverse functions, FMA, scaling, remainders,
rounding, sign and magnitude operations. Declarations are in `include/xc_math.h`.

## Arithmetic and use

Binary64 calculations use nearest-even arithmetic. Compiler flags disable
unsafe fast-math and implicit contraction. RV32IM uses libgcc's software
floating-point operations; the elementary functions and FMA execute the C
bodies included here. There are no host numerical callbacks.

Domain errors return NaN, poles return signed infinity where defined, and
overflow/underflow follow binary64 arithmetic. The subset has no global errno,
heap allocation or mutable library state. Odd integer roots of negative inputs
use the real branch.

Build through the repository's CMake project and include `xc_math.h`. Consumers
link `Xcal::xcal`; no separate math archive is needed. The arbitrary-precision
enclosure implementation uses its own directed interval algorithms above the
pinned 32-bit-limb libbf substrate.
