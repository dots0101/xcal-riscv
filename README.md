# Xcal: certified calculus on RISC-V

Xcal evaluates real expressions, computes derivatives, finite and improper
integrals, Cauchy principal values and bracketed roots. One installed C library
and one command return checked lower and upper bounds on a host or RV32IM.

Across 63 fixed public Genz/FLINT problems at 128 and 512 relative bits,
Xcal and FLINT 3.6.0 satisfy every output contract in both matched RV32IM
builds. Xcal's integration client uses **412,680 bytes of linked text and data,
94.02% less than FLINT**; matched LTO preserves a 94.54%
reduction. At 512 bits, FLINT's cold instruction count is **4.86 times
Xcal's by geometric mean** (4.84 with LTO). The 128-bit cold ratio
is 1.507; FLINT leads repeated-call throughput. On the complete clocked
CPU, reusing XACC for integer products
reduces root-solving cycles by **21.08%** and Gaussian-integration cycles
by **13.52%**, with identical output bounds.

The [public comparison](docs/REPORT.md#public-comparison) includes every case,
cold and repeated calls, memory measurements and matched LTO builds.
The project combines a compact target library
with the existing CUSTOM-1 and Chisel/AXI exact accumulator.

The [heat-source client](xcal/examples/heat_pipeline.c) connects enclosed
source integrals to sparse-system loads. Its final temperature certificate
combines integration, binary64 conversion and linear-solve error. The same
public C API runs up to 4,095 unknowns on host, RV32 software and actual AXI RTL.

## Start here

- [從零開始的中文導讀](docs/CURRENT_GUIDE_ZH_TW.md): examples, accuracy and architecture.
- [English report](docs/REPORT.md): mathematical bounds, implementation and results.
- [Reproduce the experiments](docs/REPRODUCE.md) and [development log](docs/DEVELOPMENT.md).
- [Installed C example](xcal/examples/enclosed_client.c) and [public API](xcal/include/xc_enclosure.h).

```sh
cmake -S xcal -B xcal/build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/library-host --parallel 4
ctest --test-dir xcal/build/library-host --output-on-failure
xcal/build/library-host/xcal integrate 'exp(-x*x)' 0 1 128 --both
xcal/build/library-host/xcal integrate '1/sqrt(x)' 0 1 128 --both
xcal/build/library-host/xcal integrate 'sin(10*x)/sqrt(x*(1-x))' 0 1 128 --both
xcal/build/library-host/xcal pv 'exp(x)' -1 1 0 128 --both
xcal/build/library-host/xcal root 'x^3-2' 1 2 128 --both
```

Use `xcal.exe` on Windows. `--absolute`, `--relative` and `--both` specify the
full enclosure-width requirement. Decimal endpoints round outward and are
checked again after printing. `--estimate` selects approximate computation.

## Verify and reuse

```sh
python xcal/tools/gauss_tables.py
python xcal/tools/check_calculus.py
python -m pip install -r xcal/requirements-test.txt
python xcal/tools/test_calculus.py
cmake --install xcal/build/library-host --prefix xcal/build/install
```

The evidence audit runs from a source archive and checks measured sources,
executables, complete outputs, routed CPU reports and numerical certificates.
The functional test executes the newly built program against
independent FLINT enclosures. Python, SymPy and FLINT are development tools;
the target library uses pinned libbf, musl routines and newlib.

The library also exposes binary64 vector/matrix operations and the sparse-file
`solve`/`verify` commands. The [application inventory](docs/REPORT.md#applications-and-public-data)
includes the current power-network, thermal, structural and 150,102-unknown
circuit datasets, with the execution scope of each result. The
[coverage inventory](docs/PUBLIC_BENCHMARK.md#public-coverage-outside-the-performance-corpus)
also records the nine primary QUADPACK problems and public suites outside
the performance claim.

## Attribution

Directed rounding, interval/Taylor arithmetic, Gauss quadrature, tail estimates
and exact accumulators build on established work. The report describes Xcal's
implementation, certified tables, RISC-V integration and measured improvements.
AI assisted implementation, testing and documentation. Project code is
[MIT licensed](LICENSE); upstream licenses and pins are in [vendor](xcal/vendor).

[Instructor email draft](docs/INSTRUCTOR_EMAIL_DRAFT.md).
