> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# External engineering matrices and complete RV32 execution

Xcal now solves externally supplied sparse systems, rather than only generated small heat examples. The reusable C implementation adds whole-row exact products/sums and an optional standard IC(0) incomplete Cholesky preconditioner. A standalone executable accepts converted Matrix Market data and exports every solution entry.

**Scope:** the largest completed problem has 82,654 unknowns and 574,458 nonzeros, with its original thermal-load RHS, on the host C implementation. The clocked RISC-V execution solves the separate 1,138-unknown power-system matrix. These are not interchangeable claims. IC(0), PCG and exact reductions are established methods; this experiment does not establish global SOTA or instructor acceptance.

## Data and independent checking

| Dataset | Unknowns | Nonzeros | RHS used |
|---|---:|---:|---|
| [1138_bus](https://sparse.tamu.edu/HB/1138_bus) | 1,138 | 4,054 | benchmark b=ones; no physical load supplied |
| [thermal1](https://sparse.tamu.edu/Schmid/thermal1) | 82,654 | 574,458 | original dataset RHS |
| [bcsstk18](https://sparse.tamu.edu/HB/bcsstk18) | 11,948 | 149,090 | benchmark b=ones; no physical load supplied |

`thermal1` is an unstructured finite-element steady-state thermal problem. `bcsstk18` is a structural stiffness matrix from the R.E. Ginna power station. `1138_bus` is a power-system admittance matrix. The latter two archives contain no RHS; their all-ones benchmark load is explicitly synthetic. Solving these linear systems is not a complete power-grid or structural-analysis application.

Every reported residual is independently recomputed over **all rows** using Python Fraction products and sums of the binary64 inputs and output values. The final residual norm uses binary64. The test is `norm(b - A*x) / norm(b) <= 1e-8`. The standalone C solver does not call Python/SciPy; they are experiment tools. Full solutions, dataset SHA-256 values and outcomes are retained, including failed methods.

## Host comparison

| Dataset | Method | Iterations | Exact relative residual | Tolerance met | Median CPU seconds |
|---|---|---:|---:|---|---:|
| 1138_bus | Xcal jacobi | 1023 | 9.8586e-09 | yes | 0.2130 |
| 1138_bus | Xcal ic0 | 151 | 8.0997e-09 | yes | 0.0600 |
| 1138_bus | SciPy Jacobi CG | 1042 | 9.8928e-09 | yes | 0.0156 |
| 1138_bus | SciPy CG with same Xcal IC0 factors | 153 | 7.6301e-09 | yes | 0.0781 |
| 1138_bus | SciPy SuperLU direct | 0 | 8.1058e-11 | yes | < timer resolution |
| thermal1 | Xcal jacobi | 1280 | 9.7724e-09 | yes | 22.2780 |
| thermal1 | Xcal ic0 | 512 | 9.6275e-09 | yes | 17.1600 |
| thermal1 | SciPy Jacobi CG | 1280 | 9.8469e-09 | yes | 0.9219 |
| thermal1 | SciPy CG with same Xcal IC0 factors | 512 | 9.7062e-09 | yes | 13.1094 |
| thermal1 | SciPy SuperLU direct | 0 | 6.0331e-15 | yes | 0.3438 |
| bcsstk18 | Xcal jacobi | 1983 | 9.9905e-09 | yes | 7.4440 |
| bcsstk18 | Xcal ic0 (factorization rejected) | 0 | 1.0000e+00 | no | 0.0030 |
| bcsstk18 | SciPy Jacobi CG | 1991 | 9.5170e-09 | yes | 0.2188 |
| bcsstk18 | SciPy SuperLU direct | 0 | 5.4355e-07 | no | 0.1406 |

The original load of `thermal1` is solved with 512 IC(0)-PCG iterations, versus 1,280 Jacobi-PCG iterations. The factorization is computed by Xcal. The SciPy same-IC(0) comparator uses those same factors with SciPy triangular solves and ordinary floating-point CG. Its solve time excludes shared factor setup, which is recorded separately in the receipt. Xcal timing includes its own factor setup.

**Competing wins and failures:** SciPy is substantially faster on the host for these matrices. IC(0) without shifts fails on `bcsstk18`; Xcal returns a domain error before iteration, and the independently checked Jacobi solve succeeds. SuperLU’s default direct solution on that ill-conditioned matrix misses the selected residual threshold; this is a retained outcome, not proof that direct solvers are intrinsically less accurate. No broad numerical-accuracy or speed superiority is inferred.

Timing uses 3 repeated runs, one BLAS thread and process CPU time. Short SciPy calls can fall below the Windows timer resolution. Concurrent CAD/RTL work existed, so these are diagnostic measurements, not a controlled machine-performance ranking. The receipt contains every sample and environment version.

[Experiment receipt](../xcal/results/sparse/engineering.json), [complete solution archive](../xcal/results/sparse/solutions.zip), [independent kernel tests](../xcal/results/sparse/validation.json).

## Complete RISC-V application

The clocked RV32IM core solves all **1,138 unknowns** of `1138_bus` with IC(0), **151 iterations**, and an independently checked relative residual of **8.0997e-09**. The ELF computes its own factorization, triangular solves, matrix-vector products, CG updates and convergence checks. Only the original matrix/load data is prepared on the host. All 1,138 solution values match the host C implementation bit for bit.

| Whole application | Cycles | All output bytes equal |
|---|---:|---|
| XACC exact reductions | 1,927,360,696 | yes |
| Guarded CVFPU TwoProduct + xsum | 4,404,080,168 | yes |

XACC uses **56.24% fewer cycles** in this matched exact-value experiment (2.285× baseline/XACC cycle ratio). This extends the earlier small heat result to an external engineering matrix. It does not establish faster host solving or global SOTA.

The comparison keeps the solver, factorization, input, tolerance and stopping rules identical. The generated CVFPU benchmark copy replaces only the reduction adapter; its gather capacity is derived from the actual maximum sparse-row length. Overflow of that capacity traps. Guarded TwoProduct falls back to the full-range software reference for unsafe exponents and signed-zero cases. It provides exact values, not the full XACC exception-flag contract. Scalar floating-point arithmetic remains software on both RV32 configurations.

Both runs use the same zero-wait memory model. FPGA internal-clock closure, simulation host duration and application cycles are different measurements; no board wall-clock time is claimed. The 82,654-variable host result is not represented as an RTL run.

[Verification](../xcal/results/sparse/checked.json), [XACC execution](../xcal/results/sparse/target_execution.json), [CVFPU execution](../xcal/results/sparse/fma_execution.json), [actual ELFs, inputs and full outputs](../xcal/results/sparse/target_artifacts.zip).

## Use and reproduce

The host solve executable only requires the C runtime and bundled numerical code. Matrix Market conversion uses Python’s standard library. SciPy/NumPy are required only for the independent comparison.

Download each archive once from the Matrix Market link on the three dataset pages above; retain the cache under `xcal/build/datasets`. Do not repeatedly download during benchmarking.

```sh
cd xcal
python tools/build_sparse.py --rv32-math
python tools/prepare_sparse.py build/datasets/thermal1.tar.gz --name thermal1 --output build/sparse/thermal1.xcsr
./build/sparse/sparse_solve build/sparse/thermal1.xcsr build/sparse/thermal_solution.mtx ic0
python tests/test_sparse.py --library build/sparse/xc_sparse.so
python tools/benchmark_sparse.py --executable build/sparse/sparse_solve --library build/sparse/xc_sparse.so
# First build the clocked cores and pinned xsum object using reproduce_refinement.py.
python tools/run_sparse_target.py
python tools/compare_sparse_fma.py
python tools/check_sparse.py
python tools/render_sparse_results.py
```

On Windows, use `.exe` and `.dll` suffixes. Set `CC`, `RISCV_CC`, `RISCV_AR`, `RISCV_NM` and the documented tool paths as needed. Rebuild the math archive before target experiments; do not reuse historical checked-in binaries. `check_sparse.py` also verifies the published artifacts without rebuilding or downloading datasets.

The original `xc_pcg` remains as the earlier block-reduction experiment. The new `xc_sparse_pcg` and `xc_spmv_exact` have whole-row accumulation. Standalone SpMV is invariant to row-entry ordering; the solver requires sorted unique CSR columns. This is not a claim of bitwise invariance under arbitrary equation permutations, because factorization and scalar updates have their own ordering.
