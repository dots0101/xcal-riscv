# Comparison implementations

These dependencies belong to the public comparisons. Production `libxcal.a`
uses the dependencies under `vendor/`.

| Component | Source and license | Integration |
|---|---|---|
| xsum | Pinned source, upstream notices and [license](xsum/LICENSE) under `xsum/` | `exact_dot.c` supplies error-free products, optional expansions and full-range fallback. |
| Polkadot | Pinned RTL and [license](polkadot/LICENSE) under `polkadot/` | `adapter.sv` replaces only the accumulator in the same T4. |
| FLINT 3.6.0 | [Original source archive](https://flintlib.org/download/flint-3.6.0.tar.gz), LGPL-3.0-or-later | Public quadrature and compiled analytic formulas. Its `examples/integrals.c` is public domain. |
| MPFR 4.2.2 | [Original source archive](https://ftp.gnu.org/gnu/mpfr/mpfr-4.2.2.tar.xz), LGPL-3.0-or-later | FLINT's arbitrary-precision floating-point dependency. |
| GMP 6.3.0 | [Original source archive](https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz), LGPL-3.0-or-later option | FLINT/MPFR's integer dependency. |

The [LGPL v3](licenses/LGPL-3.0.txt) and its accompanying
[GPL v3](licenses/GPL-3.0.txt) texts are included. These licenses apply to
the corresponding linked benchmark executables in the release evidence;
the repository's MIT license does not replace third-party terms.

[`build_calculus_competitor.sh`](../tools/build_calculus_competitor.sh)
downloads and verifies each original source archive, then builds the static
libraries. [`benchmark_public.py`](../tools/benchmark_public.py) and
[`benchmark_analytic.py`](../tools/benchmark_analytic.py) link the published
[general](../tests/benchmark_public.c) and
[analytic](../tests/benchmark_public_analytic.c) clients, target runtime and
fail-fast stubs for unused LLL functions. Each build receipt records the
actual link command and library hashes. These sources and commands can rebuild
the executables with modified dependency libraries; there is no signing or
installation restriction on replacement executables.
