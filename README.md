# Xcal: certified numerical computing on RISC-V

Xcal is an installable C numerical library, a command for solving and checking
external sparse systems, and a full-range exact binary64 reduction accelerator.
It runs standard RV32IM software without floating-point instructions on the current official `sysprog21/rv32emu`,
with actual Chisel/AXI accelerator RTL using this semester's MyCPU interface.

<!-- README_RESULTS_BEGIN -->

The complete 1,138-variable power-system solve takes **350,377,775 CPU cycles**: **7.29× faster** than the fastest measured exact-software alternative, with every solution value bit-identical. It costs **1.27% more cycles** than optimized ordinary FMA. The accelerator adds **4,523 LUTs** to the matched scalar-FPU CPU; all three physical seeds meet 25 MHz.

Three existing engineering datasets cover power, thermal FEM and structural mechanics. The complete **82,654-variable thermal solve with its original RHS** runs through official rv32emu and actual AXI RTL, including refinement to pass a conservative `1e-8` componentwise error bound. All inputs, complete outputs, competitors and measurement conditions are preserved in the report.

<!-- README_RESULTS_END -->

## Read one coherent account

- **[從零開始的中文講解](docs/CURRENT_GUIDE_ZH_TW.md)** — 手算例子、名詞、操作、成果、程式導讀與展示路線。
- **[Current English report](docs/REPORT.md)** — practical use, contributions, current-semester requirements, actual competitors, full results and reproduction.
- **[Earlier HackMD snapshot](https://hackmd.io/@dots0101/SydAbk7lXg)** — the pre-review `1038f01` report; use the two documents above for corrected evidence.

## Use your own data

With GCC/Clang, CMake, Ninja and Python installed:

```sh
cmake -S xcal -B xcal/build/library-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build xcal/build/library-host --parallel 4
python xcal/tools/import_matrix.py xcal/examples/data/two_nodes.mtx demo.xcsr --rhs xcal/examples/data/two_nodes_rhs.mtx
xcal/build/library-host/xcal solve demo.xcsr solution.mtx
xcal/build/library-host/xcal verify demo.xcsr solution.mtx
```

Use `xcal.exe` on Windows. Replace the two Matrix Market inputs with your
matrix and right-hand side. `verify` can check a solution produced by another
solver. A successful command returns a conservative componentwise backward-error
bound below the requested threshold; a failed certificate has a nonzero exit code.
The verifier accepts general finite square sparse matrices. The supplied PCG
solver requires symmetric positive-definite matrices.

The C API also provides an [adaptive FMA verifier](xcal/include/xc_verify_adaptive.h)
for ordinary CPUs. It computes a conservative error bound cheaply and falls
back to exact verification when necessary; the report compares both choices.

The [C client](xcal/examples/client.c) also demonstrates the installed
`Xcal::xcal` CMake package. Dense matrices, automatic differentiation, vector
calculus, finite/improper integration and explicit-pole Cauchy principal values
use the same library. Their numerical estimates and conditions are explained in
the report; exact accumulation does not make every numerical method exact.

## Verify the evidence or rebuild

```sh
cd xcal
python tools/check_review.py
python tools/reproduce_ecosystem.py
```

The first command audits the current review and its three historical controls,
including complete outputs and source provenance, without executing archived
binaries. The second builds and tests the
host package. The report provides the full official-rv32emu, RTL, performance
and physical-rebuild commands, with pinned inputs and tool requirements.

## Source and attribution

The target performs its numerical arithmetic. NumPy/SciPy and rational Python
oracles are development references, not hidden target-computation services.
Newlib supplies target I/O/allocation; bundled musl math is compiled to RISC-V.

AI assisted implementation, review and documentation. Exact accumulation,
PCG, iterative refinement, CVFPU, xsum, musl and rv32emu are existing work;
the report separates those foundations from the measured implementation and
integration contributions. Main-project code is [MIT licensed](LICENSE).
Third-party source, pins and licenses remain in [vendor](xcal/vendor).

[Current review evidence](xcal/results/review), [V5 controls](xcal/results/v5), [V4 controls](xcal/results/ecosystem) and
[controlled performance/physical evidence](xcal/results/optimized) contain the
complete outputs and receipts. Earlier documents retain historical experiments
and link back to the current report. `xcal/MANIFEST.sha256` identifies the
original ZIP snapshot, not this modified tree. The
[instructor email](docs/INSTRUCTOR_EMAIL_DRAFT.md) is a draft; it has not been sent.
