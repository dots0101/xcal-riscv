# Bundled libbf and the Xcal adapter

This directory preserves Fabrice Bellard's **libbf 2025-06-03** sources and
MIT notices. Upstream archive:
[libbf-2025-06-03.tar.gz](https://bellard.org/libbf/libbf-2025-06-03.tar.gz).
Archive SHA-256: `4b23394d67a4a3c3266a38b66831094523fffb5d01974a5c05a0327b36b0a340`.
`manifest.json` records the original files' hashes.

The current build is the repository's single
[CMake package](../../CMakeLists.txt), producing `libxcal.a`. Include
`xc_mp.h` before a separately configured `libbf.h`: Xcal selects a stable
32-bit-limb ABI on both hosts and RV32. The original vendor files stay intact;
CMake generates `libbf_portable.c` with explicit local adaptations:

- Convert through an `int` temporary in `bf_get_limb`, since the RV32
  toolchain's `int32_t` and libbf's `int *` API are different pointer types.
- Skip `memcpy` for limb-free values (zero, infinity and NaN). Null arguments
  are undefined in C even when the requested copy length is zero.
- Require 64-bit limbs for upstream's AVX2 NTT, whose moduli are 50 bits wide.
  A host compiler enabling AVX2 does not change Xcal's 32-bit-limb ABI; these
  builds use the matching integer NTT while retaining the host's ISA options.
- For CUSTOM-1 or AXI-MMIO builds, dispatch eligible basecase integer products
  to `xc_mp_acc.c`. Smaller products retain the software implementation.
- For software squares of at least eight words, compute off-diagonal products
  once, double their sum, and add the diagonal. The exact result is unchanged;
  this requires no scratch allocation. Eligible hardware products retain
  priority. General multiplication and the NTT keep their upstream algorithms.

The target executes expression parsing, arithmetic, error bounds, integration,
principal values and roots itself. Newlib provides target allocation and I/O;
Python/FLINT/SymPy are development references, not runtime numerical services.
See the [current report](../../../docs/REPORT.md) for the algorithms, numerical
contracts, comparison results and complete build commands, or the
[Chinese guide](../../../docs/CURRENT_GUIDE_ZH_TW.md) for a walkthrough.

The `target/` runtime and the old multiprecision archive names are retained
for reproducible historical experiments. They are not the current build path.
Historical commands explicitly replay their pinned revision.
