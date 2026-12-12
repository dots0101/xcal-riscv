# Xcal numerical library

One installed C library provides certified real calculus, binary64 vector
operations and sparse-system certificates. The [Chinese guide](../docs/CURRENT_GUIDE_ZH_TW.md)
introduces the API; the [report](../docs/REPORT.md) derives its bounds and
compares complete RV32 implementations.

| Directory | Responsibility |
|---|---|
| `include/` | Installed public headers |
| `src/calculus/` | Expressions, multiprecision bounds, integration, derivatives, roots and tails |
| `src/binary64/` | Scalar and vector floating-point operations |
| `src/linalg/` | Shared CSR solver and residual certificates |
| `src/reduction/` | Exact accumulation and integer-product backends |
| `src/internal/` | Private interfaces |
| `examples/` | CLI, installed C clients and coupled heat application |
| `tests/` | C contracts, numerical tests, RTL benches and comparator controls |
| `tools/` | Build, benchmark and evidence commands; independent references in `oracles/` |
| `rtl/`, `integrations/` | Selected hardware and course adapters |
| `data/` | Fixed cases, certificates and measured implementation pins |
| `results/calculus/` | Current evidence archive and manifest |
| `vendor/` | Pinned dependencies and licenses |

From this directory, `make build` builds the host library and CLI, `make test`
also executes its contracts and independent calculus checks, and `make verify`
audits the published evidence. Install development references from
`requirements-test.txt` before running the numerical Python tests.
`make package` installs the CMake package under `build/install`.

The [reproduction guide](../docs/REPRODUCE.md) covers RV32 software, CUSTOM-1,
official rv32emu with the actual Chisel/AXI peripheral, and the clocked CPU.
The current build and evidence audit also work from a source archive without
Git history. Complete matrix solves use one file-workflow driver across all
three backends; enable them with `reproduce_ecosystem.py --full-solves --rv32emu PATH`.
