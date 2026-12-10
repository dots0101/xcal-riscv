# Xcal: exact binary64 reductions for reusable numerical applications on RV32

This work implements a full-range binary64 exact-dot accelerator, integrates it into a clocked RV32IM processor, and runs matrix operations, singular quadrature, automatic differentiation, and a complete variable-conductivity heat solver on that processor. The [measured results](REFINEMENT_RESULTS.md) include a pinned upstream CVFPU hardware competitor, upstream xsum, independent numerical references, and whole-CPU cost ablations.

The [device implementation and integration report](HARDWARE_INTEGRATION.md) now adds full-CPU ECP5 placement/routing at a common 25 MHz internal-clock target, an unmodified public exact-dot RTL competitor, complete applications over AXI, and a course-compatible Chisel peripheral tested after Verilog generation. The supported claim is a measured cost/performance advantage for exact reductions in this small RV32 configuration. Board power, external-memory timing closure, a completed course CPU run and instructor acceptance are not inferred from those results.

## 1. The actual problem and contribution

An inner product computes `sum(x[i] * y[i])`. It appears in matrix multiplication, numerical integration, residual norms and iterative solvers. Ordinary floating-point multiplication and addition round their intermediate results. Their answer can depend on reduction order, and cancellation can destroy small but meaningful terms. A fused multiply-add removes one intermediate rounding, but a sequence of FMAs still rounds after every step.

XACC retains every bit of every finite binary64 product and their sum, then rounds once at readout. For example, a dot containing `1e300*1e300 + 1 - 1e300*1e300` returns 1 rather than losing the answer to overflowing intermediate products. The accumulator represents an integer times 2^-2148, using 134 32-bit words. Its width covers all binary64 products and up to UINT32_MAX accepted terms. Count exhaustion reports invalid rather than wrapping. It implements five rounding modes, subnormals, infinities, canonical NaNs, signed zeros, and IEEE exception flags at readout.

Exact/Kulisch accumulation, error-free transforms, reproducible reductions and reproducible PCG are established ideas. **The contribution is their specific RV32 implementation, integration, cost reduction, reusable software path and measured comparison, not invention of exact accumulation.** See [Kulisch accumulator hardware](https://hal.science/hal-01488916/file/kulisch-acc-2017.pdf), [reproducible PCG](https://arxiv.org/abs/2005.07282), and [ExBLAS](https://github.com/riakymch/exblas) for prior work. RISC-V's [RVBNA draft](https://github.com/riscv/riscv-isa-manual/blob/main/src/unpriv/rvbna.adoc) is also relevant but has a different numerical contract.

Original work in this refinement consists of:

* A synthesizable CUSTOM-1 exact accumulator, serial 27×27 multiplication, word-serial carry/rounding logic, and context access; software and RTL implementations have the same specified semantics.
* Integration into the existing RV32IM core, including decode, stalls, retirement, reset and disabled-extension traps. Target C emits real custom instructions.
* An AXI4-Lite peripheral and standard-load/store C driver, plus a Chisel wrapper using the unmodified public 2026 MyCPU bundle. Eight full applications run with all custom decoders disabled on the Xcal MMIO platform.
* Reusable vector quadrature, endpoint-aware tanh-sinh, explicit-pole principal values, forward-AD JVP/Jacobian, matrix products and a CSR PCG solver, all running as target code.
* A CUSTOM-2 adapter for an **unmodified upstream CVFPU FMA**; this adapter is ours, the floating-point unit is not. Plain FMA and guarded FMA-TwoProduct+xsum comparisons use that real hardware.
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
    D --> G[CUSTOM-2 CVFPU FMA competitor]
    B --> H[Bundled musl target transcendental functions]
    I[Independent host references] -. compare outputs .-> C
```

The processor fetches and executes the complete ELF, including loads, control flow, software floating-point operations, application setup and output. Host references do not replace target computation. CVFPU is enabled in a separate comparison configuration; XACC applications use the XACC configuration. This is an RV32IM core with integer-register custom instructions, **not a complete RV32D implementation**: it has no floating-point register file, standard D instruction decode, privileged OS or interrupt scheduler.

XACC acceleration is deliberately concentrated on reductions. Scalar division and transcendental functions still use target software. A faster dot product cannot remove the cost of `exp`, `sin`, quadrature control or matrix assembly. The endpoint-integral results show this limitation directly.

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
| Sparse linear solve | `xc_pcg` | Jacobi-preconditioned CG for SPD CSR matrices; true residual checks and drift-triggered replacement |
| Multiprecision | Existing LibBF path | 128/256/512-bit kernel on RV32, unsigned limb MAC acceleration; distinct from XACC |

These are numerical APIs, not a complete symbolic algebra system. There is no automatic discovery of arbitrary singularities, general Hessian/reverse-AD engine, complex calculus, or general nonsymmetric solver. PCG checks obvious invalid structure, diagonal and curvature conditions; it does not prove an arbitrary supplied matrix is SPD.

Ordinary improper integration and principal value must not be confused. For example, the symmetric cancellation of `x/(1+x*x)` at infinity does not make its two one-sided integrals converge. The ordinary-integral negative control rejects that interpretation. The finite-pole API requires a representation

`regular(x) + sum(residue[i] / (x - pole[i]))`.

The analytically integrable pole terms are added with logarithms. For `exp(x)/(x-c)`, the regular part is evaluated with `expm1(x-c)/(x-c)`, including its limiting value, to avoid subtracting two nearly equal exponentials. Arbitrary even-order poles are not silently reclassified as Cauchy principal values.

GK and tanh-sinh error estimates are **heuristic estimates, not certified interval enclosures**. Exact dot products do not make the integrand, discretization, transcendental functions or entire solver exact. Long tanh-sinh/CSR reductions use exact small blocks with rounded block results, so they are not one globally exact reduction. The existing host FLINT/Arb certificate frontend is separate and does not certify these new target APIs.

## 4. Applications and validation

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
| [INT8 inference](https://hackmd.io/@sysprog/HJtzg8VlXe) | Real workload, justified comparator, same-board resources/throughput/energy | Complete numerical workloads and mesh convergence; no same-board energy or deployment data |

The concrete result concerns **full-range exact binary64 reduction on a small RV32 core**. Against the guarded CVFPU-TwoProduct+xsum exact-value method, the 127-unknown heat solve uses 1.420× fewer cycles, while both CPU configurations meet the common 25 MHz internal-clock target in three route seeds. XACC uses fewer LUT/DSP resources but more flip-flops and distributed RAM. The additional public parallel exact-dot unit wins on cycles; its complete comparison and flag differences are retained in the hardware report. These facts support a bounded implementation contribution, not a claim of universally fastest general calculus. Academic Kulisch/Rocket hardware is explicitly credited and is not ranked using incomparable ASIC/FPGA measurements.

## 7. Demonstration and review material

Use the [reproduction guide](REFINEMENT_REPRODUCE.md), [results tables](REFINEMENT_RESULTS.md), [hardware/integration evidence](HARDWARE_INTEGRATION.md), [beginner explanation](REFINEMENT_ZH_TW.md), [development log](REFINEMENT_DEVLOG.md), and [raw receipts](../xcal/results/refine). A demonstration shows cancellation first, an actual application second, and the accuracy/cost tradeoff third. Include the competing cycle-count wins, all resource costs and the distinction between routed-device timing and board timing.

The project still requires the student's own explanation and presentation, and any instructor topic agreement. No instructor acceptance or email exchange is claimed here. AI assisted implementation, review and documentation; independent tests reduce mistakes but do not substitute for the student's understanding.
