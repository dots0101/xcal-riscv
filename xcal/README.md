# Using the Xcal library

Run the commands below in `xcal/`. The [quick start](../README.md)
builds the command-line tools from the repository root.

The same C interface runs on the host, standard RV32 and MyCPU T4 with
XACC. Use [the execution guide](../docs/ARCHITECTURE.md) to trace a load
integral through a sparse solve. The expression and enclosure APIs return
bounds when successful. The binary64 quadrature APIs report error estimates.
For matrix products, the exact reduction rounds once per dot product.

## Install a C client

```sh
cmake -S . -B build/host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_MP_EXAMPLES=ON
cmake --build build/host --parallel 4
cmake --install build/host --prefix build/install
build/host/enclosed-example
```

A separate CMake project can use the installed package with
`-DCMAKE_PREFIX_PATH=/absolute/path/to/xcal/build/install`. Copy
[enclosed_client.c](examples/enclosed_client.c) into that project and
use the following `CMakeLists.txt`.

```cmake
cmake_minimum_required(VERSION 3.20)
project(example LANGUAGES C)
find_package(Xcal CONFIG REQUIRED)
add_executable(example enclosed_client.c)
target_link_libraries(example PRIVATE Xcal::xcal)
```

The client creates an `xc_mp_context`, parses decimal endpoints,
compiles the expression and calls `xc_integrate_enclosed_bounds`.
Its callback supplies interval Taylor coefficients. For expressions
with improper endpoints or a recognizable primitive, use
`xc_expression_integrate_enclosed`. Check the return status before
reading an interval. Destroy expressions and clear their intervals
before ending the context that owns them.

## Choose an interface

| Task | Public header | Entry point or example |
|---|---|---|
| Compile and reuse an expression | [xc_expression.h](include/xc_expression.h) | `xc_expression_create`, `xc_expression_destroy` |
| Supply a custom Taylor callback | [xc_enclosure.h](include/xc_enclosure.h) | `xc_evaluate_enclosed`, `xc_root_enclosed` |
| Estimate an integral at variable precision | [xc_mp.h](include/xc_mp.h) | [Multiprecision demo](examples/mp_demo.c) |
| Integrate binary64 callbacks | [xcalculus.h](include/xcalculus.h) | [Scalar client](examples/calculus_client.c) |
| Vector integration and derivatives | [xc_vector.h](include/xc_vector.h) | [Vector checks](tests/test_vector.py) |
| Solve a symmetric positive-definite system | [xc_sparse.h](include/xc_sparse.h) | `xc_sparse_pcg`, [heat pipeline](examples/heat_pipeline.c) |
| Check a solution against the original rows | [xc_verify.h](include/xc_verify.h) | [File client](examples/xcal_tool.c) |
| Accumulate exact binary64 products | [xc_acc.h](include/xc_acc.h) | [Reduction implementation](src/reduction/xc_acc.c) |

## Find the implementation

* `src/calculus/` owns parsing, interval arithmetic, derivatives, roots,
  quadrature and improper integrals. The [execution path](../docs/ARCHITECTURE.md)
  follows a request through these files.
* `src/binary64/` provides scalar and vector routines. `src/linalg/` owns
  sparse solving and certificates. They share `src/reduction/`.
* `src/internal/` holds private interfaces. Code outside the library
  should include the installed headers in `include/`.
* `rtl/` implements the arithmetic unit and the AXI adapter.
  [MyCPU](integrations/mycpu/README.md) integrates it into T4.
  `integrations/rv32emu/` provides the target runtime and simulator bridge.
* `examples/` contains clients. `tests/` exercises contracts. `tools/`
  contains builders, data importers and numerical oracles.
  [study/](study/README.md) contains the comparative experiments and
  [data/](data/) supplies their fixed inputs.
* [vendor/](vendor/) contains production dependencies. [benchmarks/](benchmarks/README.md)
  contains comparison implementations and their licenses.

## Development

`make build` uses Ninja and writes to `build/library-host`. `make test`
adds the native contracts, numerical references and executable guide
examples. Install `requirements-test.txt` before running it. `make verify`
checks the archived evidence and `make package` installs the library in
`build/install`. The [build guide](../docs/REPRODUCE.md) covers target
builds and hardware tests.
