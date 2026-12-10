> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Xcal refinement: frozen questions and acceptance evidence

Date: 2026-12-10. Status: numerical implementation, full-CPU device placement/routing, AXI applications and course-compatible generated Chisel tests completed. See [current hardware evidence](HARDWARE_INTEGRATION.md) for the exact scope.
The completion criterion is a demonstrable comparative advance with reproducible evidence. The [current result](OPTIMIZED_APPLICATIONS.md) is an 8.28× exact-solver improvement over the matched CVFPU/xsum baseline and a 3.01% cycle overhead over optimized ordinary FMA, with complete engineering outputs and current physical costs.

The strongest measured exact-value alternative is the lazy length-2 expansion filter at **2,567,457,939 cycles**. The current V4 result is **7.20× faster than that best measured baseline**; the separate guarded-xsum comparison is 8.28×. All four lazy expansion lengths (1/2/4/8) have complete application results.

## Course and comparable project requirements

The [2026 project page](https://hackmd.io/@sysprog/arch2026-projects)
asks for a demonstrable state-of-the-art result, public English development
logs and report, and reproducible source. Rechecked against the page marked
last edited on **December 10, 2026**, its recording requirements are now:

* An illustrated video of at least **25 minutes**, using the presenter's own
  recorded voice, without text-to-speech or voice generation. Every group
  member must appear and explain their individual contribution.
* A recording of the full defense with an AI agent, lasting at least
  **20 minutes**.

The page says materials and demonstration must be provided before January
19, 2027. Neither recording is represented as completed by this code/report
publication. [The evidence-based presentation and defense outline](DEMO_AND_DEFENSE.md)
organizes the existing implementation and measured results for those sessions.

Three instructor-edited project specifications were read on this date:

* [FIR](https://hackmd.io/@sysprog/BkjGdD4xme): a frozen numerical contract,
  a logged competitor search, actual post-route area at matched throughput,
  independent verification, ablations, and an end-to-end MyCPU experiment.
* [GQA](https://hackmd.io/@sysprog/BkOA-0Ug7g): calibrate the harness against
  an existing implementation, match resources, check every output, attribute
  improvements through ablations, include negative controls, and separately
  label the MyCPU demonstration.
* [INT8 inference](https://hackmd.io/@sysprog/HJtzg8VlXe): actual models,
  a comparable CoralNPU configuration, matched FPGA throughput and resources,
  and a stated source for energy numbers.

These pages contain requirements and targets, not proof that those students
have already met them. Requirements particular to another topic (such as its
fixed FIR coefficients) are not requirements imposed on Xcal.

## Scope requested for Xcal

1. General reusable floating-point calculus, including improper integrals and
   local Cauchy principal values, with explicit convergence and domain status.
2. Vector and matrix calculus: shared-node vector/matrix-valued quadrature,
   directional derivatives, gradients/Jacobians, and useful matrix operations.
3. Actual target execution: numerical application code compiled to RISC-V,
   explicit counts of the extension instructions used, and clocked RTL runs.
4. Independent references and meaningful applications, not just the original
   constant arithmetic example or saturated Q16 microbenchmarks.
5. Strong competitors, complete costs, and failure results. A comparison only
   against the author's unoptimized software is insufficient for a SOTA claim.

## First hardware experiment, fixed before measurement

Binary64 exact sum of products is the common reduction operation. The new
backend accepts the full binary64 range, retains every product bit, and rounds
only on readout. It provides five RISC-V rounding modes, subnormals, canonical
NaNs, infinities, exception flags, and explicit context save/restore.

The mathematical accumulator is a signed 4288-bit integer in units of
2^-2148; at most 2^32-1 products are accepted. It is not a new number format.
The public numerical API uses `double` inputs and outputs with arbitrary
length and strides. Binary64 support does not mean the CPU implements the
entire standard RISC-V D extension.

Comparisons must distinguish these contracts:

* ordinary binary64 multiply and add / FMA;
* compensated binary64 accumulation (better accuracy but not exact);
* software exact accumulation (same exact-result contract);
* hardware exact accumulation (same exact-result contract).

Report complete input loading, accumulator initialization, final rounding,
output storage, and context overhead where required. Report cycles and area
separately; a cycle count is not elapsed time without a validated clock.

Prior art includes Kulisch accumulators, ExBLAS, reproducible Krylov methods,
CVFPU, and the current RISC-V bulk normalization algorithm (RVBNA). Exact
accumulation and reproducible solvers are established ideas. The question is
whether the proposed RV32 implementation and its application integration can
demonstrate a better, precisely scoped cost/accuracy/performance point.

## Evidence gates

| Gate | Required evidence |
|---|---|
| Correctness | independent rational oracle; random full-range and directed edge tests; malformed instruction, reset, backpressure and context tests |
| Numerical scope | finite/improper/PV cases; explicit divergent and invalid inputs; vector/matrix dimensions and tolerances; analytical and independent references |
| Integration | freshly built ELF, real custom opcodes, matching host/reference outputs, clocked RTL, data movement counted |
| Practical use | reusable API and application inputs, convergence/error measurements, no hard-coded answers |
| Comparison | pinned external implementations, identical contracts and inputs, strongest valid baseline, ablations and unfavorable results retained |
| SOTA | A defined numerical/application contract, current pinned competitors, optimized alternatives, complete execution costs and matched physical results; see the current full ranking and research comparison |

## Dependency boundary

musl and LibBF are vendored target-side components; their authorship is
retained. Python/FLINT/Arb and other reference tools are host-side validation
dependencies and must not be described as target hardware. New target kernels
must have no Python service or host-math substitution in the executed path.

## Development log

* Inspected the published Xcal snapshot and the scalar quadrature, PV,
  automatic differentiation, interpreter, and CPU interfaces.
* Rechecked the live course project and homework pages with the hidden
  in-app browser. No desktop interaction or external communication occurred.
* Downloaded pinned official RISC-V GCC and OSS CAD Suite into the workspace,
  with SHA256 verification, to replace earlier unrerun hardware evidence.
* Added and independently tested a portable binary64 exact accumulator,
  CUSTOM-1 CPU integration, complete numerical applications and upstream competitors.
* Completed matching 25 MHz internal-clock ECP5 runs for XACC and CVFPU;
  added a direct public exact-dot RTL comparison with unfavorable results retained.
* Compiled a wrapper against the unmodified 2026 MyCPU public AXI bundle,
  generated Verilog, and tested its actual bus/numerical behavior. Complete
  AXI applications also run on the separate Xcal RV32IM platform.

## Final engineering/scalar-FPU refinement

The December 10 [Bonsai specification](https://hackmd.io/@sysprog/HkA26lOlXl)
reinforces real input, an optimized same-core C baseline, full movement/polling
cost and fixed evidence gates. An instructor specification is a standard, not
proof of another student's completed result. Xcal now supplies external
engineering matrices, full solution vectors, IC(0)/Jacobi controls, scalar
floating-point hardware on both sides, expansion-filter and streamed-FMA
comparisons, and source/ELF/output/route archives. The complete evidence is in
[OPTIMIZED_APPLICATIONS.md](OPTIMIZED_APPLICATIONS.md).
