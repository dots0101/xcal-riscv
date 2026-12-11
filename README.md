# Xcal: certified calculus on RISC-V

Xcal evaluates real expressions, differentiates them, integrates finite and
improper integrals, computes Cauchy principal values, and encloses bracketed
roots. One installed C library and one command run on a host or RV32IM.
The target computes its own answers; Python and FLINT are development oracles
and competitors.

On six tested 512-bit certified integrals, the native RV32IM FLINT 3.6.0
integration port needs **1.24–16.10× as many cold-process instructions as Xcal**.
Its linked code and initialized data occupy **343,736 bytes versus 6,892,636 bytes**.
FLINT wins the repeated-call comparison. Both results, complete outputs,
memory measurements and exact comparison conditions are in the
[English report](docs/REPORT.md).

The existing XACC accelerator also computes full integer products for
multiprecision arithmetic. This connects the calculus library to the project's
RISC-V extension and Chisel/AXI hardware. Complete clocked-CPU experiments
measure the effect on numerical programs, separately from rv32emu instruction
counts.

The [heat-source example](xcal/examples/heat_pipeline.c) connects these pieces:
certified cell integrals become sparse-system loads, then the solver combines
load uncertainty and exact residuals into a forward-error bound. The same
public C API runs up to 4,095 unknowns on native and RV32/AXI targets.

## Start here

- **[從零開始的中文導讀](docs/CURRENT_GUIDE_ZH_TW.md)**: purpose, examples, accuracy, architecture and results.
- **[English report](docs/REPORT.md)**: algorithms, comparisons, course alignment and reproduction.
- **[Installed C example](xcal/examples/enclosed_client.c)** and [public API](xcal/include/xc_expression.h).

```sh
cmake -S xcal -B xcal/build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/library-host --parallel 4
ctest --test-dir xcal/build/library-host --output-on-failure
xcal/build/library-host/xcal integrate 'exp(-x*x)' 0 1 128 --both
xcal/build/library-host/xcal integrate '1/sqrt(x)' 0 1 128 --both
xcal/build/library-host/xcal pv 'exp(x)' -1 1 0 128 --both
xcal/build/library-host/xcal root 'x^3-2' 1 2 128 --both
```

Use `xcal.exe` on Windows. A successful certified command prints lower and
upper decimal bounds and the satisfied accuracy policy. `--absolute`,
`--relative` and `--both` specify the error requirement. The full interval width
is bounded by the requested tolerance; the printed endpoints are checked too.
`--estimate` explicitly selects the earlier approximate algorithms.

## Verify and reuse

```sh
cd xcal
python tools/gauss_tables.py
python tools/check_review.py
python -m pip install -r requirements-highprec.txt
python tools/test_calculus.py
cmake --install build/library-host --prefix build/install
```

The receipt audit requires repository history (`git clone`, not a source ZIP).
It checks current calculus evidence and exports the pinned matrix-era revision
to verify its own historical receipts. Neither audit executes archived binaries.
The functional test executes the newly built program and checks it against
independent FLINT enclosures.

The same archive retains binary64 vector/matrix operations and the external
sparse-system `solve`/`verify` commands. Their earlier power-system and thermal
results are preserved at [the measured matrix revision](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/docs/REPORT.md).

## Attribution

Directed rounding, interval/Taylor arithmetic, Gauss quadrature, tail estimates,
libbf, musl, FLINT, GMP, MPFR and exact accumulators are established work.
The report identifies Xcal's implementation, compact certified tables,
RISC-V integration and measured improvements. AI assisted implementation,
testing, review and documentation. Project code is [MIT licensed](LICENSE);
upstream licenses and source pins remain in [vendor](xcal/vendor).

The [HackMD page](https://hackmd.io/@dots0101/SydAbk7lXg) is an earlier snapshot.
The [instructor email](docs/INSTRUCTOR_EMAIL_DRAFT.md) remains an unsent draft.
