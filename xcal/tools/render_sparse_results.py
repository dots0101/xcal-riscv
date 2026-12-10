#!/usr/bin/env python3
"""Render the practical sparse-application report from measured receipts."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    j=json.loads((ROOT/'results/sparse/engineering.json').read_text())
    checked=json.loads((ROOT/'results/sparse/checked.json').read_text())
    cycles=checked['xacc_cycles'];baseline=checked['fma_xsum_cycles']
    lines=['# External engineering matrices and complete RV32 execution','',
      'Xcal now solves externally supplied sparse systems, rather than only generated small heat examples. '
      'The reusable C implementation adds whole-row exact products/sums and an optional standard IC(0) incomplete '
      'Cholesky preconditioner. A standalone executable accepts converted Matrix Market data and exports every solution entry.','',
      '**Scope:** the largest completed problem has 82,654 unknowns and 574,458 nonzeros, with its original thermal-load RHS, '
      'on the host C implementation. The clocked RISC-V execution solves the separate 1,138-unknown power-system matrix. '
      'These are not interchangeable claims. IC(0), PCG and exact reductions are established methods; this experiment '
      'does not establish global SOTA or instructor acceptance.','',
      '## Data and independent checking','',
      '| Dataset | Unknowns | Nonzeros | RHS used |','|---|---:|---:|---|']
    for case in j['cases']:
        lines.append(f"| [{case['name']}]({case['source']}) | {case['n']:,} | {case['nnz']:,} | {case['rhs']} |")
    lines+=['','`thermal1` is an unstructured finite-element steady-state thermal problem. `bcsstk18` is a structural '
      'stiffness matrix from the R.E. Ginna power station. `1138_bus` is a power-system admittance matrix. '
      'The latter two archives contain no RHS; their all-ones benchmark load is explicitly synthetic. '
      'Solving these linear systems is not a complete power-grid or structural-analysis application.','',
      'Every reported residual is independently recomputed over **all rows** using Python Fraction products and sums '
      'of the binary64 inputs and output values. The final residual norm uses binary64. The test is '
      '`norm(b - A*x) / norm(b) <= 1e-8`. The standalone C solver does not call Python/SciPy; they are experiment tools. '
      'Full solutions, dataset SHA-256 values and outcomes are retained, including failed methods.','',
      '## Host comparison','',
      '| Dataset | Method | Iterations | Exact relative residual | Tolerance met | Median CPU seconds |',
      '|---|---|---:|---:|---|---:|']
    for case in j['cases']:
        for r in case['runs']:
            seconds=r['solve_cpu_seconds_median'];duration=f'{seconds:.4f}' if seconds else '< timer resolution'
            method=r['method']+(' (factorization rejected)' if r['method']=='Xcal ic0' and r['status'] else '')
            lines.append(f"| {case['name']} | {method} | {r['iterations']} | {r['relative_true_residual_exact']:.4e} | {'yes' if r['meets_rtol'] else 'no'} | {duration} |")
    lines+=['','The original load of `thermal1` is solved with 512 IC(0)-PCG iterations, versus 1,280 Jacobi-PCG iterations. '
      'The factorization is computed by Xcal. The SciPy same-IC(0) comparator uses those same factors with SciPy '
      'triangular solves and ordinary floating-point CG. Its solve time excludes shared factor setup, which is recorded '
      'separately in the receipt. Xcal timing includes its own factor setup.','',
      '**Competing wins and failures:** SciPy is substantially faster on the host for these matrices. IC(0) without '
      'shifts fails on `bcsstk18`; Xcal returns a domain error before iteration, and the independently checked Jacobi '
      'solve succeeds. SuperLU’s default direct solution on that ill-conditioned matrix misses the selected residual '
      'threshold; this is a retained outcome, not proof that direct solvers are intrinsically less accurate. '
      'No broad numerical-accuracy or speed superiority is inferred.','',
      f"Timing uses {j['repeats']} repeated runs, one BLAS thread and process CPU time. Short SciPy calls can fall below "
      'the Windows timer resolution. Concurrent CAD/RTL work existed, so these are diagnostic measurements, not a '
      'controlled machine-performance ranking. The receipt contains every sample and environment version.','',
      '[Experiment receipt](../xcal/results/sparse/engineering.json), '
      '[complete solution archive](../xcal/results/sparse/solutions.zip), '
      '[independent kernel tests](../xcal/results/sparse/validation.json).','',
      '## Complete RISC-V application','',
      f'The clocked RV32IM core solves all **1,138 unknowns** of `1138_bus` with IC(0), '
      f'**{checked["iterations"]} iterations**, and an independently checked relative residual of '
      f'**{checked["relative_true_residual_exact"]:.4e}**. The ELF computes its own factorization, triangular solves, '
      'matrix-vector products, CG updates and convergence checks. Only the original matrix/load data is prepared on '
      'the host. All 1,138 solution values match the host C implementation bit for bit.','',
      '| Whole application | Cycles | All output bytes equal |','|---|---:|---|',
      f'| XACC exact reductions | {cycles:,} | yes |',
      f'| Guarded CVFPU TwoProduct + xsum | {baseline:,} | yes |','',
      f'XACC uses **{100*(1-cycles/baseline):.2f}% fewer cycles** in this matched exact-value experiment '
      f'({baseline/cycles:.3f}× baseline/XACC cycle ratio). This extends the earlier small heat result to an external '
      'engineering matrix. It does not establish faster host solving or global SOTA.','',
      'The comparison keeps the solver, factorization, input, tolerance and stopping rules identical. The generated '
      'CVFPU benchmark copy replaces only the reduction adapter; its gather capacity is derived from the actual '
      'maximum sparse-row length. Overflow of that capacity traps. Guarded TwoProduct falls back to the full-range '
      'software reference for unsafe exponents and signed-zero cases. It provides exact values, not the full XACC '
      'exception-flag contract. Scalar floating-point arithmetic remains software on both RV32 configurations.','',
      'Both runs use the same zero-wait memory model. FPGA internal-clock closure, simulation host duration and '
      'application cycles are different measurements; no board wall-clock time is claimed. The 82,654-variable '
      'host result is not represented as an RTL run.','',
      '[Verification](../xcal/results/sparse/checked.json), '
      '[XACC execution](../xcal/results/sparse/target_execution.json), '
      '[CVFPU execution](../xcal/results/sparse/fma_execution.json), '
      '[actual ELFs, inputs and full outputs](../xcal/results/sparse/target_artifacts.zip).','',
      '## Use and reproduce','',
      'The host solve executable only requires the C runtime and bundled numerical code. Matrix Market conversion '
      'uses Python’s standard library. SciPy/NumPy are required only for the independent comparison.','',
      'Download each archive once from the Matrix Market link on the three dataset pages above; retain the cache '
      'under `xcal/build/datasets`. Do not repeatedly download during benchmarking.','',
      '```sh','cd xcal','python tools/build_sparse.py --rv32-math',
      'python tools/prepare_sparse.py build/datasets/thermal1.tar.gz --name thermal1 --output build/sparse/thermal1.xcsr',
      './build/sparse/sparse_solve build/sparse/thermal1.xcsr build/sparse/thermal_solution.mtx ic0',
      'python tests/test_sparse.py --library build/sparse/xc_sparse.so',
      'python tools/benchmark_sparse.py --executable build/sparse/sparse_solve --library build/sparse/xc_sparse.so',
      '# First build the clocked cores and pinned xsum object using reproduce_refinement.py.',
      'python tools/run_sparse_target.py','python tools/compare_sparse_fma.py',
      'python tools/check_sparse.py','python tools/render_sparse_results.py','```','',
      'On Windows, use `.exe` and `.dll` suffixes. Set `CC`, `RISCV_CC`, `RISCV_AR`, `RISCV_NM` and the documented '
      'tool paths as needed. Rebuild the math archive before target experiments; do not reuse historical checked-in '
      'binaries. `check_sparse.py` also verifies the published artifacts without rebuilding or downloading datasets.','',
      'The original `xc_pcg` remains as the earlier block-reduction experiment. The new `xc_sparse_pcg` and '
      '`xc_spmv_exact` have whole-row accumulation. Standalone SpMV is invariant to row-entry ordering; the solver '
      'requires sorted unique CSR columns. This is not a claim of bitwise invariance under arbitrary equation '
      'permutations, because factorization and scalar updates have their own ordering.']
    (ROOT.parent/'docs/SPARSE_APPLICATIONS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Rendered complete sparse application report')


if __name__=='__main__':main()
