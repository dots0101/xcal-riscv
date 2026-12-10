> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Xcal: exact binary64 reductions for reusable numerical applications on RV32

The current result is a complete 1,138-unknown external power-system matrix solve in **356,402,015 cycles**, **8.28× faster** than guarded CVFPU TwoProduct/xsum with the same hardware scalar floating point and all returned values bit-identical. It costs **3.01% more cycles** than optimized ordinary FMA while retaining the exact-product-sum contract. The [current application and architecture report](OPTIMIZED_APPLICATIONS.md) contains the full ranking, V1–V4 ablations, current physical costs, independent verification and artifacts.

Reusable numerical APIs, a clocked RV32IM processor, AXI access and a generated Chisel peripheral complement the application result. The [external engineering report](SPARSE_APPLICATIONS.md) includes the 82,654-unknown original-RHS thermal problem on the host. The earlier [64-application comparison](REFINEMENT_RESULTS.md) and [hardware integration stage](HARDWARE_INTEGRATION.md) remain as labeled evidence; their original area counts are not paired with the new scalar-FPU cycle counts.

The strongest measured exact-value alternative is the lazy length-2 expansion filter at **2,567,457,939 cycles**. The current V4 result is **7.20× faster than that best measured baseline**; the separate guarded-xsum comparison is 8.28×. All four lazy expansion lengths (1/2/4/8) have complete application results.

## 1. The actual problem and contribution

An inner product computes `sum(x[i] * y[i])`. It appears in matrix multiplication, numerical integration, residual norms and iterative solvers. Ordinary floating-point multiplication and addition round their intermediate results. Their answer can depend on reduction order, and cancellation can destroy small but meaningful terms. A fused multiply-add removes one intermediate rounding, but a sequence of FMAs still rounds after every step.

XACC retains every bit of every finite binary64 product and their sum, then rounds once at readout. For example, a dot containing `1e300*1e300 + 1 - 1e300*1e300` returns 1 rather than losing the answer to overflowing intermediate products. The accumulator represents an integer times 2^-2148, using 134 32-bit words. Its width covers all binary64 products and up to UINT32_MAX accepted terms. Count exhaustion reports invalid rather than wrapping. It implements five rounding modes, subnormals, infinities, canonical NaNs, signed zeros, and IEEE exception flags at readout.

Exact/Kulisch accumulation, error-free transforms, reproducible reductions and reproducible PCG are established ideas. **The contribution is their specific RV32 implementation, integration, cost reduction, reusable software path and measured comparison, not invention of exact accumulation.** See [Kulisch accumulator hardware](https://hal.science/hal-01488916/file/kulisch-acc-2017.pdf), [reproducible PCG](https://arxiv.org/abs/2005.07282), and [ExBLAS](https://github.com/riakymch/exblas) for prior work. RISC-V's [RVBNA draft](https://github.com/riscv/riscv-isa-manual/blob/main/src/unpriv/rvbna.adoc) is also relevant but has a different numerical contract.

Original work in this refinement consists of:

* A synthesizable CUSTOM-1 exact accumulator, serial 27×27 multiplication, word-serial carry/rounding logic, and context access; software and RTL implementations have the same specified semantics.
* Integration into the existing RV32IM core, including decode, stalls, retirement, reset and disabled-extension traps. Target C emits real custom instructions.
* An AXI4-Lite peripheral and standard-load/store C driver, plus a Chisel wrapper using the unmodified public 2026 MyCPU bundle. Eight full applications run with all custom decoders disabled on the Xcal MMIO platform.
* Reusable vector quadrature, endpoint-aware tanh-sinh, explicit-pole principal values, forward-AD JVP/Jacobian, matrix products and a CSR PCG solver, all running as target code.
* A CUSTOM-2 adapter and scalar ABI for **unmodified upstream CVFPU FMA, add/subtract/multiply/divide/sqrt**; this adapter is ours, the floating-point unit is not. Plain FMA and guarded FMA-TwoProduct+xsum comparisons use that real hardware.
* Independent-reference tests, application workloads, whole-CPU cost ablations, and an accelerated Verilator harness cross-checked against Icarus.

musl, LibBF, CVFPU, common_cells, xsum, NumPy, SciPy and mpmath retain their attribution and licenses. Vendoring upstream source is dependency control, not a claim that it was authored here.

## 2. Architecture and where RISC-V is used

```mermaid
flowchart LR
    A[Application: integration, matrices, heat equation] --> B[Reusable numerical C API]
    B --> C[RV32IM ELF]
    C --> D[Clocked RV32IM processor]
    D --> E[CUSTOM-1 XACC: exact binary64 dot]
    D --> F[CUSTOM-0: fixed point and unsigned limb MAC]
    D --> G[CUSTOM-2 CVFPU scalar arithmetic and FMA]
    B --> H[Bundled musl target transcendental functions]
    I[Independent host references] -. compare outputs .-> C
```

The processor fetches and executes the complete ELF, including loads, control flow, scalar arithmetic, application setup and output. Host references do not replace target computation. Current optimized configurations enable the same CVFPU scalar arithmetic in both XACC and software-exact competitor cores; the earlier refinement used separate XACC/FMA configurations with software scalar arithmetic. This is an RV32IM core with integer-register custom instructions, **not a complete RV32D implementation**: it has no floating-point register file, standard D instruction decode, privileged OS or interrupt scheduler.

XACC handles exact reductions; scalar add/subtract/multiply/divide now execute in CVFPU through the RV32 integer-register ABI. A hardware sqrt instruction is independently tested; bundled `xc_sqrt` retains its software algorithm using accelerated scalar arithmetic. Transcendental algorithms, quadrature control and assembly remain target code. The [84.2% instruction profile and successive ablations](OPTIMIZED_APPLICATIONS.md) explain the changes and their whole-application effect.

The [XACC ISA](../xcal/XACC_SPEC.md) specifies all encodings and state. Hardware state has 139 accessible words. A native dot clobbers this state; callers sharing the accelerator must save/restore it. The current bare-metal core has no asynchronous interrupts. The software exact-dot implementation is reentrant. This is not an OS context-switch benchmark.

## 3. Numerical capability and its limits

| Capability | Public API / method | Contract and boundary |
|---|---|---|
| Sum, dot, GEMV, GEMM | `xc_sum64`, `xc_dot64`, `xc_gemv`, `xc_gemm` | Exact products and sum per dot, one RNE readout; arbitrary strides and matrix dimensions subject to memory |
| Multivariable derivatives | `xc_jvp`, `xc_jacobian` | Forward automatic differentiation through user-supplied dual-number expressions; no finite-difference step |
| Vector calculus | `xc_divergence`, `xc_curl3` | Derived from a Jacobian; matrix-valued outputs can be flattened |
| Vector/matrix-valued definite integral | `xc_integrate_vector` | Shared GK7/15 nodes; all component tolerances must pass; caller-owned workspace |
| Improper integral | `xc_integrate_vector_improper` | Finite/infinite limits; two whole-line tails are checked separately |
| Local Cauchy principal value | `xc_integrate_vector_pv` | Explicit finite simple poles and residues, stable regular part supplied by caller |
| Integrable endpoint singularities | `xc_integrate_tanh_sinh` | Callback receives endpoint distances even when the coordinate rounds to an endpoint |
| Sparse linear solve | `xc_sparse_pcg`, `xc_spmv_exact` | Jacobi or IC(0) for sorted SPD CSR; whole-row exact SpMV, caller workspace, true-residual verification; legacy `xc_pcg` remains available |
| Multiprecision | Existing LibBF path | 128/256/512-bit kernel on RV32, unsigned limb MAC acceleration; distinct from XACC |

These are numerical APIs, not a complete symbolic algebra system. There is no automatic discovery of arbitrary singularities, general Hessian/reverse-AD engine, complex calculus, or general nonsymmetric solver. PCG checks obvious invalid structure, diagonal and curvature conditions; it does not prove an arbitrary supplied matrix is SPD.

Ordinary improper integration and principal value must not be confused. For example, the symmetric cancellation of `x/(1+x*x)` at infinity does not make its two one-sided integrals converge. The ordinary-integral negative control rejects that interpretation. The finite-pole API requires a representation

`regular(x) + sum(residue[i] / (x - pole[i]))`.

The analytically integrable pole terms are added with logarithms. For `exp(x)/(x-c)`, the regular part is evaluated with `expm1(x-c)/(x-c)`, including its limiting value, to avoid subtracting two nearly equal exponentials. Arbitrary even-order poles are not silently reclassified as Cauchy principal values.

GK and tanh-sinh error estimates are **heuristic estimates, not certified interval enclosures**. Exact dot products do not make the integrand, discretization, transcendental functions or entire solver exact. The older tanh-sinh/`xc_pcg` CSR routines use exact small blocks with rounded block results. The new `xc_spmv_exact` and `xc_sparse_pcg` use one exact reduction for each whole sparse row, with no 32-entry block rounding. The existing host FLINT/Arb certificate frontend is separate and does not certify these new target APIs.

## 4. Applications and validation

The lists below document the first refinement stage. The current scalar-FPU/V4 tests and external complete-solution comparisons are in [the optimized report](OPTIMIZED_APPLICATIONS.md).

The eight target applications cover a cancellation-sensitive dot, an 8×8 matrix product, a variable-density quadratic finite-element mass matrix, Jacobian/divergence/curl, a two-endpoint beta integral, an interior-pole exponential principal value, three improper exponential moments, and a complete steady heat equation solve.

The heat problem is `-(exp(0.7*x) u')' = f`, with zero Dirichlet endpoints. Target code assembles a conservative centered CSR discretization and solves it using PCG. A manufactured solution `sin(pi*x)` distinguishes discretization error from algebraic solver error. NumPy independently solves the same discrete system. A 31/63/127-unknown mesh sweep checks approximately fourfold error reduction when mesh spacing halves. This is a reproducible numerical physics benchmark, not a field-data validation or a production thermal simulator.

The validation layers are independent where that matters:

1. Python arbitrary rational arithmetic checks 4,304 exact-dot vectors and 21,520 rounding results, including overflow boundaries, subnormals, signed zeros and NaNs.
2. Icarus drives both multiplier variants through the public hardware handshake: 882 vectors, 8,900 products, 40,805 commands each. It tests stalls, malformed encodings, context round trips, reset/flush and count overflow. An intentionally wrong expected result must be rejected.
3. Numerical APIs are compared with high-precision mpmath, SciPy QUADPACK QAWC, SciPy sparse direct solves, and exact rational matrix products. Tests include explicit failure cases rather than only pleasant inputs.
4. The full CPU runs 64 application/backend pairs. The 48 non-CVFPU pairs also match the instruction interpreter's output bytes and retired-instruction counts. A prior 48-run Icarus/Verilator calibration matched cycles, retirement, exits, ECALLs and bytes; it is explicitly labeled as the pre-review candidate.
5. The final CPU has fresh standard-ISA/reset/trap tests, XACC memory-wait and in-flight-reset tests. CVFPU integration has 1,507 independent rational FMA checks and 123 guarded exact-dot checks.

There is no full formal proof of the new XACC or complete CPU ISA compliance certification. The earlier project's local proofs do not establish those broader claims.

## 5. Competitors and fair interpretation

Eight reduction implementations run the same application source and compiler optimization level:

| Backend | What it computes |
|---|---|
| Software exact | Full exact binary64 products and sum, one rounding |
| Native XACC | Same contract using custom hardware |
| Sequential | Rounded products and sequential rounded additions |
| Neumaier | Compensated sum of already-rounded products |
| xsum small / large | Upstream exact sum of already-rounded products |
| CVFPU FMA | One rounding per multiply-add, not a globally exact dot |
| CVFPU + xsum | TwoProduct residuals accumulated by xsum; exponent guard and full-range software fallback |

CVFPU is pinned to `d50d385226d916ef7fc10c6c629591b5d4be32ef`, common_cells to `1281545696eb3fcba50ec5b4275993476a3c710e`, and xsum to `b766b3e104cdbd6769c8df033fb430700fce32dd`. The CVFPU configuration is FP64, RNE, three distributed pipeline registers. The CPU is blocking, so the FMA is not evaluated at its pipelined throughput on an out-of-order or vector processor. The comparison is relevant to this particular small core, not all possible CVFPU integrations.

The guarded FMA+xsum implementation checks product exponent range before using the error-free transform, and falls back for extreme exponents and special values. It matches exact-dot numerical values on tested cases, including signed zero via fallback, but does not expose the XACC IEEE flag interface. In contrast, plain xsum dot computes exact sums of rounded products. The cancellation failures of sequential and plain FMA remain in the results.

All application costs include startup, runtime data generation, load/store traffic, setup/readout, application control and output ECALLs. Generic-cell comparisons use the same Yosys/Slang/ABC flow. Separate ECP5 device experiments include mapping, placement, routing, global clock resources and automatically assigned package I/O. Their external-memory timing is unconstrained and they are not board measurements. **Cycles are not nanoseconds, and generic cells are not square micrometres.**

## 6. Comparison with the 2026 project expectations

The [course project page](https://hackmd.io/@sysprog/arch2026-projects), rechecked after its December 10 update, requests a demonstrable SOTA result, reproducible public source, English reporting/development logs, a personally narrated illustrated video of at least 25 minutes, and a recording of a full AI-agent defense of at least 20 minutes. [The presentation outline](DEMO_AND_DEFENSE.md) maps the actual evidence to those sessions; it is not a recording. The following instructor-edited pages were read as standards, not treated as evidence that every student has completed them:

| Reference specification | Standard extracted | Xcal evidence / remaining gap |
|---|---|---|
| [FIR](https://hackmd.io/@sysprog/BkjGdD4xme) | Frozen numeric contract, strong competitors, matched-throughput post-route cost, end-to-end MyCPU | Exact contract, full applications, common 25 MHz post-route CPU target, generated Chisel AXI peripheral; course-CPU application execution is a distinct experiment |
| [GQA](https://hackmd.io/@sysprog/BkOA-0Ug7g) | Pinned reference, harness calibration, resource matching, ablations and negative controls | Pinned CVFPU/xsum, Icarus calibration, seven CPU configurations, retained failures; no matching against a high-throughput vector design |
| [INT8 inference](https://hackmd.io/@sysprog/HJtzg8VlXe) | Real workload, justified comparator, same-board resources/throughput/energy | External engineering matrices, complete solutions, matched clocked CPU and physical flow; board energy remains a different measurement |
| [Bonsai](https://hackmd.io/@sysprog/HkA26lOlXl) | Real model/input, optimized same-core C baseline, full movement/polling cost, fixed gates | External matrix/input provenance, scalar hardware on both sides, optimized streaming FMA and expansion baselines, full application cycles |

The current comparison concerns full-range exact binary64 reductions on a small RV32 core with hardware scalar arithmetic. Its complete engineering workload is within 3.01% of optimized ordinary FMA while taking 8.28× fewer cycles than guarded CVFPU/xsum. Expansion-filter alternatives and direct parallel RTL results are retained. [The current report](OPTIMIZED_APPLICATIONS.md) defines the ranking, source pins, application contract and complete physical costs. Established Kulisch/Rocket hardware is credited; unlike numerical contracts and ASIC/FPGA technologies are not converted into fabricated measurements.

## 7. Demonstration and review material

Use the [reproduction guide](REFINEMENT_REPRODUCE.md), [results tables](REFINEMENT_RESULTS.md), [hardware/integration evidence](HARDWARE_INTEGRATION.md), [beginner explanation](REFINEMENT_ZH_TW.md), [development log](REFINEMENT_DEVLOG.md), and [raw receipts](../xcal/results/refine). A demonstration shows cancellation first, an actual application second, and the accuracy/cost tradeoff third. Include the competing cycle-count wins, all resource costs and the distinction between routed-device timing and board timing.

The project still requires the student's own explanation and presentation, and any instructor topic agreement. No instructor acceptance or email exchange is claimed here. AI assisted implementation, review and documentation; independent tests reduce mistakes but do not substitute for the student's understanding.
