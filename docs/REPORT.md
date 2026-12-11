# Xcal: practical, certified numerical reductions on RISC-V

This is the current technical report. The [Chinese guide](CURRENT_GUIDE_ZH_TW.md)
explains the same system from first principles. Earlier reports preserve the
experiments from which this version developed; their numbers are historical
unless explicitly reused here.

## 1. What a user receives

Xcal is an installable C numerical library, a file-based solve/verify command,
and an exact binary64 reduction accelerator. A user can supply a sparse matrix
and right-hand side, obtain a solution, or check an answer produced by another
solver. The verifier supports **general finite square sparse matrices**;
the supplied PCG solver requires **symmetric positive-definite matrices**.
Verification is useful independently of the choice of solver or preconditioner.

Software callers own their state and workspace. Calls sharing one hardware
accumulator must be serialized, including interrupt handlers, or explicitly
save and restore its context. The library does not install an OS lock or an
interrupt handler on the caller's behalf.

The same library includes dense matrix products, forward automatic
differentiation, Jacobians, divergence/curl, finite and improper integration,
endpoint singular integrals, and specified Cauchy principal values. Its API
accepts caller data and callbacks. Neither matrix entries nor the function to
integrate are compiled into the library. The small examples teach its use;
the external engineering datasets establish scale and relevance.

All target arithmetic executes as RISC-V code or actual accelerator RTL.
Python, SciPy and exact rational arithmetic are development references.
Newlib provides target file/console/allocation services; the vendored musl
math routines are compiled for the target. There is no host NumPy/SciPy call
performing the RISC-V solver's arithmetic.

<!-- CURRENT_RESULTS_BEGIN -->

| Dataset | Unknowns | Nonzeros | PCG iterations incl. repair | Backward-error upper bound | Load provenance |
|---|---|---|---|---|---|
| [1138_bus](https://sparse.tamu.edu/HB/1138_bus) | 1,138 | 4,054 | 151 | 1.74854e-12 | Explicit benchmark b=ones |
| [thermal1](https://sparse.tamu.edu/Schmid/thermal1) | 82,654 | 574,458 | 563 | 3.40774e-09 | Original dataset RHS |
| [bcsstk18](https://sparse.tamu.edu/HB/bcsstk18) | 11,948 | 149,090 | 1983 | 1.24057e-09 | Explicit benchmark b=ones |

All three full solutions execute on standard RV32IM (no F/D instructions) and match every host binary64 value. The 1,138-variable and 82,654-variable complete solves also execute through actual Chisel/AXI accumulator RTL. The structural case is additionally checked through that RTL; its complete solve uses the standard-RV32 software backend. Every stated bound passes the same `1e-8` threshold and is checked independently using exact rational arithmetic.

The full original-RHS thermal RTL run retired **143,532,116,023 RISC-V instructions**, with **18,628,971,725 device clocks**, **1,001,383,808 MMIO reads** and **3,280,330,872 writes**. Instruction and device-clock counts are separate measurements, not a summed CPU-cycle score. The instruction stream is RV32IM; the matched scalar-FPU timing platform below is a separate experiment.

<!-- CURRENT_RESULTS_END -->

## 2. The numerical problem and its practical consequence

An inner product adds products: `a[0]*x[0] + ... + a[n-1]*x[n-1]`.
Ordinary floating-point arithmetic rounds intermediate results. Even a fused
multiply-add rounds after each accumulated product. This can make a result
depend on the summation order and can erase a small residual.

For a concrete binary64 example, let `a = 1 + 2^-52`, `x = 1 - 2^-52`,
and `b = 1`. Ordinary `b - round(a*x)` is zero. The exact residual of the
supplied binary64 data is **2^-104**. Xcal's regression checks this through
the host API, the RV32 software implementation, and actual AXI hardware.
A requested bound of `1e-33` is correctly rejected.

The engineering verifier computes

$$
r_i=b_i-\sum_j a_{ij}x_j,\qquad
\eta=\max_i\frac{|r_i|}{|b_i|+\sum_j|a_{ij}x_j|}.
$$

It accumulates each numerator and denominator exactly, rounds the numerator
outward and the denominator downward, divides, then advances the positive
quotient one binary64 step upward. The returned value is an upper bound on
the componentwise backward error of the **supplied binary64 inputs**. An
all-zero row has error zero; exceptional range cases return conservative
bounds, possibly infinity. The division requires ordinary IEEE round-to-nearest
arithmetic without fast-math or flush-to-zero.

For direct CSR inputs with repeated columns, the denominator treats each
stored term independently. This is a bound on perturbations of the stored
terms, not on a different matrix formed by cancelling duplicate coefficients.
The file importer sorts rows and coalesces duplicates before constructing the
binary64 system, so its certificate uses the usual assembled coefficients.
The PCG solver additionally requires strictly increasing columns and one
diagonal entry per row, as documented in its public header.

A small backward error says the computed answer satisfies a nearby system.
It does not imply a small forward error for an ill-conditioned matrix, and
does not certify the original measurements or physical model. The library
does not label adaptive quadrature's heuristic error estimates as rigorous
enclosures.

The distinction mattered in a real dataset. The original `thermal1` PCG
solution met its normwise residual criterion after 512 iterations, but its
componentwise bound was `2.2205778266096687e-8`. The new certified solve uses
the exact residual to solve a correction equation and verifies again. One
refinement, with 51 additional iterations, reduced the bound to
`3.4077413744170259e-9`, meeting `1e-8`. The normwise and componentwise tests
are different criteria; the report does not mislabel that distinction as a
failure of the earlier normwise stopping rule.

## 3. What was built, and what is inherited

Exact/Kulisch accumulation, error-free transforms, IC(0), PCG, iterative
refinement and reproducible Krylov solvers are established techniques.
[Reproducible PCG](https://arxiv.org/abs/2005.07282) and
[ExBLAS](https://github.com/riakymch/exblas) are explicit prior art.

The closest architectural precedent is [Koenig et al., ARITH 2017,
section III.G.2](https://davidbiancolin.github.io/papers/arith17.pdf).
Its per-word all-zero/all-one registers already skip carry/borrow propagation
and represent words without accessing the accumulator memory. Its
[2018 thesis, sections 3.4.2 and 3.7](https://people.eecs.berkeley.edu/~krste/papers/koenig-ms.pdf)
also discusses using these flags for readout. These ideas must be credited to
prior work; sign extension is not a new insight discovered by Xcal.

That implementation supports round toward zero; Xcal implements all five
RISC-V rounding directions, subnormal products, flags and a restorable context.
Directed rounding is used by the residual certificate, so this is a functional
difference with a demonstrated consumer. It does not establish an area or
throughput victory over Koenig's memory-fed, pipelined Rocket design.

The implementation and integration contributions measured here are:

1. **An economical full-range binary64 accumulator.** V2 caches rounded
   readout; V3 bounds scans using operand exponents and count; V4 represents
   untouched upper sign-extension words with a bitmap. Exact state remains
   reconstructible. V5 reuses normalization across rounding directions and
   omits a provably zero product word; its default multiplier removes serial
   partial-product state. Broad exponent ranges, cancellation, all five rounding
   modes, flags, context operations and reset/backpressure remain tested.
   The selected V13 performs V8's fused parallel multiplication/alignment at
   request acceptance, removing a stage. It also registers context-word read
   addresses to meet timing at both measured integration boundaries.
2. **A complete RISC-V execution path.** The numerical library runs through
   standard RV32IM code (no F/D extension) on the current official `rv32emu`, driving the
   Chisel-generated course-compatible AXI peripheral. A separate clocked
   RV32/CVFPU platform supplies controlled architectural timing experiments.
3. **A reusable verification and repair path.** General CSR residuals and
   outward error bounds can check external solvers. The SPD solve applies
   standard iterative refinement when its initial answer fails certification.
   A cheaper adaptive FMA verifier gives ordinary CPUs a rigorous bound and
   selects exact computation only when the fast bound is inconclusive.
4. **Comparable, auditable evidence.** Whole solution/residual vectors,
   executable images, independent rational checks, ordinary and exact
   alternatives, implementation ablations, and full-CPU physical costs are
   preserved. The public command also accepts files not known at build time.

CVFPU, xsum, musl, the course AXI bundle, rv32emu and their authors retain
their attribution and licenses. AI assisted implementation and review.
Neither the underlying numerical algorithms nor those upstream projects are
claimed as inventions of Xcal.

## 4. How RISC-V and this semester's ecosystem are involved

```mermaid
flowchart TD
  A[User matrix, RHS, solution or C callback] --> B[Xcal C numerical API]
  B --> C[Standard RV32IM ELF]
  C --> D[Official sysprog21 rv32emu]
  D --> E[Ordinary RISC-V MMIO loads and stores]
  E --> F[Chisel wrapper using 2026 MyCPU Axi4LiteIO]
  F --> G[Actual V13 accumulator RTL]
  G --> H[Full output and error certificate]
```

The [2026 homework](https://hackmd.io/@sysprog/2026-arch-homework3) uses
Chisel/MyCPU, AXI SoC integration, and `rv32emu` as a reference implementation.
Xcal uses the public `mycpu.soc.Axi4LiteIO` bundle from
`sysprog21/ca2026-mycpu` at `cac8a96ce4a35c8754f85b6d3858fe428bfb78c3`.
The current official emulator is pinned at
`6acb1ae6eae2ea73450e20b3e6a05408646d6716`; its tracked source is unmodified.
The [lock file](../xcal/integrations/rv32emu/UPSTREAM.json) also pins its
submodules and Kconfig helper.

The adapter uses upstream memory callbacks. `CONFIG_GDBSTUB=y` selects the
callback path; no debugger server is started. On MSYS2, the launcher commits
host memory eagerly to avoid conflicting host page-fault handlers. This
changes host allocation, not guest instruction or arithmetic semantics.
Numerical and simulator sources are archived for inspection.

The device occupies a 64-byte register window at `0x60000000`. Its AXI
transactions use independent address/data arrival and response stalls in
testing. The same public numerical API selects software, custom instruction,
or MMIO reduction at build time. A previously inconsistent `xc_sum64` path
was fixed so vector operations do not silently return to software reduction.

These are distinct measurement layers:

| Layer | What it establishes | Units |
|---|---|---|
| Official rv32emu + Chisel/AXI RTL | Standard ISA execution, course interface, file I/O and actual accelerator use | Guest instructions and device clocks, separately |
| Clocked RV32/CVFPU RTL | Controlled end-to-end architectural comparison with identical CPU/memory conditions | Whole CPU cycles |
| ECP5 synthesis/place/route | Resource and clock feasibility for the stated full-CPU boundary | LUTs, FFs, DSPs, RAMW and MHz |

The timing platform uses an integer-register custom ABI for scalar CVFPU
operations; it is not a full standard-D CPU. The default official-emulator path disables F and D in the upstream build;
ELF attributes and executable opcodes are also checked independently. An
explicit `--isa rv32imfd` profile remains available for CPUs with floating point. Neither a simulated CPU nor a routed design
is represented as an executed physical board. A student's completed graded
MyCPU core is not supplied or impersonated by the public interface adapter.

## 5. State-of-the-art comparison and reproducible ranking

The research question is the cost of **full-range exact binary64 reductions
and trustworthy residuals on a resource-limited RISC-V system**. Matrix
products and residuals are mainstream numerical operations used across
engineering solvers. Power systems, thermal FEM and structural mechanics
provide three independent existing application domains. The application is
not a newly invented special case selected to define a trivial winning task.

The exact contract includes every finite binary64 input product and up to
`2^32-1` products before readout. The signed accumulator has 4,288 bits, in
units of `2^-2148`. The final result is binary64. Intermediate products are
not clipped to an application-specific exponent range.

<!-- COMPARISON_BEGIN -->

| Complete residual | V13 exact cycles | Fastest exact software | Software cycles | Speedup | Ordinary FMA cycles | FMA rows with different bits |
|---|---|---|---|---|---|---|
| 1138_bus | 844,992 | fpe2 (original guard) | 6,931,533 | 8.20× | 803,850 | 1,137 |
| thermal1 | 102,943,998 | xsum (zero-aware guard) | 886,661,047 | 8.61× | 99,742,701 | 82,406 |
| bcsstk18 | 22,905,469 | xsum (original guard) | 177,826,066 | 7.76× | 22,285,360 | 11,214 |

The exact software candidates are the full software accumulator, guarded TwoProduct/xsum and lazy expansion filters of lengths 1, 2, 4 and 8. All exact candidates and the selected hardware also reproduce every rational-reference residual bit.

| Complete power-system solve | CPU cycles | Numerical result |
|---|---|---|
| V13 exact hardware | 350,377,775 | All 1,138 values bit-identical to exact software |
| Fastest repaired exact software: fpe2 (original guard) | 2,554,076,459 | Same exact solution |
| Public parallel exact RTL + same scalar FPU | 341,156,438 | Same exact solution |
| Optimized ordinary FMA | 345,989,554 | Different values; also passes the 1e-8 componentwise threshold |

V13 is **7.29× faster** than the fastest measured exact software in the complete solve, with **1.27% more cycles** than ordinary FMA. The Polkadot control uses fewer cycles: V13 takes **2.70% more**; its area cost is compared below.

The ordinary-FMA solve's independently evaluated componentwise backward error is approximately 1.04588e-12. It is a valid and cheaper answer for this tolerance; exact output reproducibility is the additional contract being measured.

Residual timing uses the same frozen supplied solution for every method: IC(0) solutions for power/thermal and a Jacobi solution for structural mechanics. These inputs predate the final certified/refined file-workflow answers. Complete-certificate timing uses those final answers; its results are shown separately below. Each comparison preserves its own complete input and output vectors.

The independent review repaired cancellation fallbacks in the xsum/expansion adapters, allowed exact zero products through the range guard, and enabled compiler builtins for upstream xsum, matching its optimized complete-solve build. Every repaired candidate passed 640 independent stride/range/cancellation cases on both host and clocked RV32. Both correct guard variants remain eligible: the original guard is slightly cheaper on ordinary nonzero data, while the zero-aware guard avoids unnecessary whole-vector fallback. The table selects the fastest completed execution for each workload; it excludes buggy-adapter and unfinished executions.

![Complete residual and full-CPU comparison](assets/current_comparison.png)

<!-- COMPARISON_END -->

The residual experiment freezes the earlier complete solution as its input,
then computes every row of `b-A*x`. Every method pays the same gathering,
initialization, loads, stores, final readout and output costs. The exact
implementations are compared byte-for-byte with independent rational
arithmetic. Ordinary FMA remains in the table with its actual numerical
differences; a different final bit pattern alone does not prove that its
engineering answer is unusable.

The full solve experiment retains the same matrix, initial guess, IC(0),
stopping rule, scalar FPU and memory model. It includes factorization and
all iterations. V1–V4 ablations separately identify the effect of cached
readout, bounded scanning and sign-extension representation. The certified
file workflow is a later application enhancement, with its own results.

<!-- PHYSICAL_BEGIN -->

| Full hardware boundary | LUTs | FFs | DSPs | RAMW | Post-route MHz, seeds 1/2/3 |
|---|---|---|---|---|---|
| Scalar-FPU CPU | 23,229 | 3,426 | 17 | 0 | 27.03 / 26.57 / 27.12 |
| V4 serial + same CPU/FPU | 27,828 | 4,583 | 21 | 73 | 27.24 / 27.09 / 27.21 |
| V4 parallel + same CPU/FPU | 28,321 | 4,475 | 26 | 73 | 24.59 / 26.43 / 25.44 |
| V5 serial + same CPU/FPU | 28,637 | 4,583 | 21 | 73 | 26.09 / 27.22 / 26.51 |
| V5 parallel + same CPU/FPU | 27,839 | 4,475 | 26 | 73 | 26.61 / 26.85 / 27.18 |
| V13 selected + same CPU/FPU | 27,752 | 4,377 | 26 | 73 | 27.41 / 25.51 / 25.96 |
| V6 experimental (3/3 pass) | 29,257 | 4,370 | 26 | 73 | 25.33 / 26.36 / 25.91 |
| V7 experimental (2/3 pass) | 29,236 | 4,475 | 26 | 97 | 27.03 / 23.79 / 25.50 |
| V8 experimental (3/3 pass) | 27,746 | 4,369 | 26 | 73 | 26.18 / 25.97 / 25.92 |
| V9 experimental (1/3 pass) | 29,383 | 4,369 | 26 | 97 | 24.89 / 25.26 / 23.09 |
| V10 experimental (3/3 pass) | 28,771 | 4,369 | 26 | 97 | 26.55 / 27.16 / 26.48 |
| V11 experimental (3/3 pass) | 27,950 | 4,369 | 26 | 81 | 25.90 / 26.33 / 26.47 |
| V12 experimental (2/3 pass) | 28,053 | 4,377 | 26 | 73 | 24.88 / 25.34 / 26.03 |
| Public parallel exact + same CPU/FPU | 101,127 | 7,763 | 26 | 0 | Does not fit in any of 3 seeds |

The selected V13 adds **4,523 LUTs (19.47%)** and 9 DSPs to the same scalar-FPU CPU. All three routes meet 25 MHz (minimum **25.51 MHz**). The Polkadot control was designed for FP8/TinyTapeout and deliberately uses simple large registers. Its FP64 area is not an optimized hardware frontier. The 72.56% LUT reduction against that control must not be read as a general SOTA result. The boundary includes scalar CVFPU, legacy operations and the observable debug mux, with automatically assigned pins; external RAM is excluded. These are routed-design results, without a board or power measurement.

At the separate course-integration boundary, the actual generated Chisel/AXI V13 peripheral uses **6,304 LUTs, 1,357 flip-flops, 9 DSPs and 73 RAMW cells**, and all three seeds meet 25 MHz (minimum 27.56 MHz). This includes bus control and exact accumulation; it excludes the CPU, scalar FPU and external RAM. These are the same generated RTL bytes used by the official-rv32emu execution, providing an integration cost rather than another full-CPU ranking.

| Actual AXI peripheral | LUTs | FFs | DSPs | MHz, seeds 1/2/3 | 25 MHz seeds passed |
|---|---|---|---|---|---|
| V8 | 6,762 | 1,349 | 9 | 26.13 / 26.88 / 24.91 | 2/3 |
| V10 | 7,345 | 1,349 | 9 | 28.01 / 27.65 / 26.67 | 3/3 |
| V12 | 6,195 | 1,357 | 9 | 28.69 / 29.24 / 28.33 | 3/3 |
| V13 | 6,304 | 1,357 | 9 | 28.95 / 29.33 / 27.56 | 3/3 |

Every failed seed remains visible. The selected configuration must satisfy both boundaries; a passing standalone peripheral does not establish a passing full CPU, or conversely.

<!-- PHYSICAL_END -->

The demonstrated result is an exact reduction device with measured
whole-application cost and reusable software. A speedup over exact software
and an area win over the Polkadot control do not establish a global hardware
state-of-the-art ranking. The ranking
is tied to these published numerical, CPU, memory and physical conditions.
It does not turn incompatible process-node or low-precision paper numbers
into invented binary64 speedups.

### Why this result can be useful, and how a competitor can beat it

There is no reason this team deserves a leading result by virtue of using AI.
The opportunity is a specific implementation gap: full-range exact arithmetic
is expensive in scalar software, while fully parallel exact hardware can be
large. The design exploits structure in the **representation and readout of
exact state**, rather than inventing exact arithmetic. Unwritten words have
known zero or sign-extension values; operand exponents bound the useful scan;
two 32-bit result reads can share work; changing the rounding direction does
not require rebuilding the normalized magnitude. Each shortcut preserves the
full numerical contract and has a corresponding control experiment.

The practical test is whether someone can bring their own problem and obtain
something useful. The installed library accepts arbitrary caller arrays and
callbacks. The command reads external Matrix Market-derived data and external
solutions, reports a checkable error bound, and repairs the thermal example
when its original stopping rule is insufficient. The thermal load is supplied
by the existing engineering dataset. This is stronger evidence of use than a
hand-picked cancellation example, though it is not a claim of deployment in a
production engineering organization.

The most important counter-design asks **whether exact intermediate results
are needed at all**. If the customer only needs a trustworthy `1e-8` backward
error bound, identical residual bits impose an unnecessarily strong requirement.
Two cheaper competitors were therefore implemented on the same scalar-FPU CPU:
outward interval arithmetic, and two ordinary FMA sums with a conservative
roundoff allowance. Both verify the same full solutions using an independent
rational oracle. The latter became the public
[`xc_verify_solution_adaptive`](../xcal/include/xc_verify_adaptive.h) API.

The first FMA prototype unnecessarily fell back to exact computation for the
entire thermal matrix when it encountered a fixed zero boundary equation.
The improved API checks the original operands before accepting an exact zero.
It still rejects the dangerous case in which a **nonzero** product underflows
to zero. The improvement removes that fallback on all three engineering cases;
overflow, extreme range, or a bound too loose for the requested threshold still
uses the exact verifier. This is a useful CPU-only result from trying to defeat
the hardware's value proposition.

If the coarse bound is inconclusive, the same computed error allowance first
tightens the denominator, without scanning the matrix again or allocating
storage. This avoids an exact fallback for the near-threshold regression
`A=x=1, b=1+1.5e-8, threshold=1e-8`. Bounds are nonnegative, so binary64
encoding comparisons replace unnecessary scalar-FPU comparisons on the
streaming integer-ABI target. Signed zeros are tested by masking the sign bit.
The standard RV32D and host builds use their ordinary floating-point comparisons,
which do not require peripheral transactions. These
changes simplify the common path without weakening its numerical contract.

<!-- COUNTERDESIGN_BEGIN -->

| Full certificate | V13 exact hardware | Same exact API in software | Scalar intervals | Initial FMA prototype | Coarse-bound ablation | Adaptive FMA API | Fastest scalar / V13 cycles |
|---|---|---|---|---|---|---|---|
| 1138_bus | 2,144,119 | 37,516,600 | 6,491,696 | 2,325,278 | 1,936,653 | 1,951,455 | 0.903× |
| thermal1 | 222,838,676 | 3,146,332,817 | 819,032,425 | 3,177,089,814 | 207,172,724 | 208,245,635 | 0.930× |
| bcsstk18 | 48,218,609 | 577,453,295 | 200,378,314 | 50,180,254 | 45,676,269 | 45,831,601 | 0.947× |

These are complete verifier CPU cycles, including validation, both sums and outward bounds. All methods pass `1e-8` against the same full answers and independent rational checks. The software-API column is not claimed as the strongest practical certificate competitor; the scalar methods supply that stronger challenge, and the final column selects the fastest for each dataset. The initial FMA prototype falls back on thermal boundary zeros; the improved API needs no exact fallback on these three datasets. The scalar competitors require the 23,229-LUT CPU/FPU; V13 requires 27,752 LUTs and 26 rather than 17 DSPs. A ratio below one means scalar verification is faster. Thus exact hardware is not necessary merely to certify these answers. The coarse-bound ablation disables only denominator tightening; the production API avoids an unnecessary exact fallback in the near-threshold regression test.

| Matched implementation control | Complete 1,138-variable solve | Complete thermal certificate |
|---|---|---|
| V4, serial multiplier | 356,402,015 | 228,028,321 |
| V4, parallel multiplier | 352,285,181 | 224,580,775 |
| V5, serial multiplier | 355,866,887 | 227,435,404 |
| V5, parallel multiplier | 351,750,053 | 223,987,858 |
| V5, normalization reuse disabled | 351,750,053 | 224,483,044 |
| V5, product-word omission disabled | 352,285,181 | 224,085,589 |

All controls reproduce the same complete output bytes. Parallel multiplication explains most of the solve improvement; the two V5 shortcuts provide a smaller additional reduction. The physical controls below retain every seed, including missed timing.

The independent-review hardware choices are compared in the physical table and review decision below.

| Independent-review candidate | Complete solve cycles | Full-CPU LUTs | RAMW cells | Minimum MHz | 25 MHz seeds passed |
|---|---|---|---|---|---|
| V6 | 350,644,741 | 29,257 | 73 | 25.33 | 3/3 |
| V7 | 347,253,650 | 29,236 | 97 | 23.79 | 2/3 |
| V8 | 350,377,775 | 27,746 | 73 | 25.92 | 3/3 |
| V9 | 345,881,372 | 29,383 | 97 | 23.09 | 1/3 |
| V10 | 345,881,372 | 28,771 | 97 | 26.48 | 3/3 |
| V11 | 347,260,105 | 27,950 | 81 | 25.90 | 3/3 |
| V12 | 350,377,775 | 28,053 | 73 | 24.88 | 2/3 |
| V13 | 350,377,775 | 27,752 | 73 | 25.51 | 3/3 |

V13 is the default after requiring three passing 25 MHz seeds at both the full-CPU and actual course AXI-peripheral boundaries. V8 has six fewer full-CPU LUTs, but its course peripheral misses timing in seed 3. V12 shares one add/subtract datapath and registers the context-word read address; its peripheral passes, but its full CPU misses seed 1. V13 keeps only the registered read address. It preserves V8 application cycles while repairing course timing, with six more full-CPU LUTs and eight more flip-flops. V10 is the fastest full-CPU alternative: 1.28% fewer solve cycles than V13, at 3.67% more LUTs and 24 more RAMW cells. Its complete solve is effectively tied with ordinary FMA (0.03% fewer cycles in this deterministic workload). Its actual course AXI peripheral passes 3/3 physical seeds. The faster alternative also completes the course applications, full power solve, three-domain verification and API contracts in a fresh Git checkout. The 82,654-variable full AXI solve is measured for the selected default, not inferred for this alternative. V6 is dominated by V8; V7 and V9 fail at least one full-CPU seed. V9 combines the wider update with shared arithmetic and fused multiplication. Its failing path runs through the request-address mux, accumulator RAM and adder. V10 registers context-word read addresses, removing that path and 612 LUTs; all three full-CPU seeds then pass. V11 measures an intermediate two-bank, 64-bit update. Registered context-word reads gain one peripheral clock; arithmetic and metadata reads keep their timing. These are measured architecture choices, not a claim that wider updates always improve whole applications.

<!-- COUNTERDESIGN_END -->

The decision depends on the required result. For a loose but rigorous
certificate, the adaptive scalar implementation avoids accelerator area and is
already competitive. For full-range exact reductions, storage-order invariance,
or the demonstrated reproducible solve, its looser certificate is not a
substitute. Ordinary FMA is also the right baseline when its accuracy is enough.
The project provides both paths rather than requiring users to buy the strongest
numerical contract for every operation.

Another competitor can improve operand delivery, use several accumulators,
add vector lanes, choose a different preconditioner, or exploit a narrower input
range. These are credible alternatives, not evidence that the present ranking
extends to every machine or workload. Multiple accumulators and vector lanes
consume memory bandwidth and hardware; a better solver changes the algorithm;
restricting exponents changes the numerical contract. Each must be compared on
the resulting complete application and resource budget. The present experiments
include an actually faster public parallel accumulator, a cheaper ordinary-FMA
CPU, four software expansion lengths, and the cheaper certificate algorithms.
They expose different practical tradeoffs. The Polkadot control is not a strong
FP64 area frontier; the prior-art comparison below is necessary when assessing
what these measured wins do and do not establish.

The hardware refinements were also tested against **the same V4 design with its
parallel multiplier enabled**. This distinguishes the new normalization/product
logic from simply spending more DSPs. Disabling each V5 shortcut supplies two
further controls. The serial option remains available for DSP-constrained users;
the selected default is judged on all three physical seeds, not its best seed.

### The adaptive bound in inspectable steps

Let `n` be a row's nonzero count, `u=2^-53`, and `eta=2^-1074`. Two FMA sums
produce `rhat` and the nonnegative `Dhat`. With `n < 2^32`, standard accumulated
roundoff bounds give `gamma_n < 2*n*u`, with an additional underflow allowance
below `2*n*eta`. The fast path requires `Dhat >= 2^-1021` and enough upper range
to double it. These bounds imply `Dhat/2 <= D <= 2*Dhat` and `u*Dhat >= eta`.
Therefore `|rhat-r| <= 6*n*u*Dhat`. The implementation uses the larger, easily
computed allowance `8*(n+1)*u*Dhat`, rounds it upward, adds it to `abs(rhat)`
upward, and divides upward by `Dhat/2`. Exponent-bit adjustment makes the factors
of two exact. The same allowance `E` bounds `|Dhat-D|`. If the initial quotient
exceeds the threshold, `down(Dhat-E)` supplies a tighter positive denominator;
the quotient is recomputed upward. A nonpositive denominator, unsupported range
or still-inconclusive result selects the exact fallback. The coarse-bound
ablation disables this extra stage using the same source file. The proof
concerns the represented binary64 inputs and assumes
IEEE round-to-nearest FMA with gradual underflow; it does not use a heuristic
error estimate as a certificate. Source comments and boundary tests follow the
same steps.

### Prior art and current search coverage

| Work | Relationship to this project | Treatment |
|---|---|---|
| [Koenig et al., ARITH 2017](https://davidbiancolin.github.io/papers/arith17.pdf) and [2018 thesis](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2018/EECS-2018-51.html) | Exact binary64, Chisel/Rocket and several area/throughput configurations; wider operand delivery | Establishes prior art; its published 45 nm figures are not ranked as ECP5 measurements |
| [Fiolhais and Neto, FPL 2018](https://doi.org/10.1109/FPL.2018.00062) | Exact fused products using segmented redundant state and autonomous carry propagation; the reported FPGA configuration is single precision | An additional architectural precedent; its 90 MHz / about 5K LUT unit is not a matched full-CPU binary64 result |
| [Exact fused dot-product-add, ARITH 2023](https://arith2023.arithsymposium.org/papers/Exact%20Fused%20Dot%20Product%20Add%20Operators.pdf) | Fixed-length exact FP64 operators and parallel arithmetic | Numerical/architectural reference; no fabricated implementation result |
| [CVFPU](https://github.com/openhwfoundation/cvfpu), [xsum](https://github.com/radfordneal/xsum), [ExBLAS](https://github.com/riakymch/exblas) | Current usable scalar floating point and exact/filtered software alternatives | Pinned source; guarded TwoProduct/xsum and four scalar expansion lengths actually executed |
| [Polkadot](https://github.com/fommil/polkadot) | Public parameterized exact-dot RTL, instantiated at binary64; upstream targets FP8/TinyTapeout and deliberately uses large internal registers | An open parallel control, not an optimized FP64 area frontier; full-CPU implementation fails to fit the selected FPGA |
| [ARITH 2025 dot-product-add](https://www.arith2025.org/proceedings/215900a073.pdf), [MXDOTP](https://arxiv.org/abs/2505.13159), [TransDot](https://arxiv.org/abs/2605.07245) | Contemporary fused/reduced-precision hardware and RISC-V operand delivery | Relevant design context; different input/output contracts are stated |
| [RVBNA](https://github.com/riscv/riscv-isa-manual/blob/main/src/unpriv/rvbna.adoc) and [December 2026 QEMU patch series](https://lore-kernel.gnuweeb.org/qemu-devel/20261201160100.1911581-1-max.chou%40sifive.com/T/) | Current RISC-V dot-product normalization work | Reviewed numerical contract; not silently equated with an unbounded exact FP64 sum |
| [2026 DPU project](https://nlnet.nl/project/DPU/) | Current open-hardware development | Public implementation state recorded in earlier comparison notes; not assigned an unmeasured performance score |
| [OddDot, December 8, 2026](https://arxiv.org/abs/2612.14038) | Correctly rounded round-to-odd dot products; a p-bit RO result rounds to any supported mode at target precision at most p−2 | The binary64 prototype's multi-mode target is at most 51 bits; this is not a measured full-53-bit FP64 speed comparison on the current CPU |
| [MTL5 exact accumulator](https://stillwater-sc.github.io/mtl5/architecture/exact-accumulator/) | Current C++ library integrates full-range exact products into many numerical operations | Confirms that broad exact-accumulator integration is existing practice; its published CPU cost is not relabeled as RV32 performance |
| [Grading the BLAS, September 2026](https://arxiv.org/abs/2609.12307) | Public adversarial matrix families and accuracy contracts from the BLAS community | Unmodified upstream generators supply the additional public-API experiment below; complete outputs are independently recomputed |
| [Fixed-point GEMM accuracy guarantees, November 2026](https://arxiv.org/abs/2611.19008) | Uses exponent-span-dependent precision to preserve classical floating-point error bounds, with experiments in a cuBLAS developer build | Current practical context for precision/cost decisions; matching an error bound is a different contract from a fully rounded exact dot, and GPU performance is not relabeled as RV32 performance |


The original 72.47% LUT reduction measures a particular public register-based
implementation after scaling it to FP64. Polkadot's own README explains that
it prioritizes simplicity and has not optimized timing. This comparison
therefore cannot, by itself, establish state of the art. The directly useful
hardware cost is the incremental cost over the scalar-FPU CPU: the selected V13 adds 4,523
LUTs (19.47%), 951 flip-flops and 9 DSP blocks at the stated boundary.

[FloPoCo's current operator list](https://flopoco.org/operators_5.1.git.html)
does not list the older long-accumulator/dot-product operators; the
[4.1 list](https://flopoco.org/operators_4.1.html) marks FPLargeAcc as broken.
This is a reproduction obstacle, not evidence that those architectures are
inferior. A stronger public full-range implementation should be incorporated
when a comparable configuration can be built and verified.

The scalar expansion implementations adapt published techniques to this RV32
interface. Their timing is not presented as the performance of upstream
AVX-vectorized ExBLAS. Existing research predates this project; the evidence
supports the concrete implementation and comparison, not a claim to have
invented exact accumulation.

### Independent 2026 matrix-accuracy cases

<!-- BLAS_ACCURACY_BEGIN -->

| Execution | Complete output entries | Entries different from correctly rounded exact reference |
|---|---|---|
| Host public xc_gemm | 430,080 | 0 |
| RV32IM software public xc_gemm | 430,080 | 0 |
| RV32IM + actual V13 AXI public xc_gemm | 430,080 | 0 |
| Ordinary FMA host accuracy control | 430,080 | 127,758 |

The experiment uses 168 matrix products from all four unmodified [upstream input families](https://github.com/Reference-LAPACK/grading-the-BLAS/tree/92cc7c553e4b67f695b013e074feb5b19749ae14): sparse tiny outputs, heavy cancellation, positive wide-range products, and inner permutations. Dimensions are 32 and 64, the two smallest sizes in the upstream default grid; all six original scaling parameters 0, 100, 200, 300, 400 and 500 are covered. The fourth family includes its unpermuted input and all ten prescribed inner permutations. Every exact-backend entry equals an independently rounded rational dot product, and all 120 permutation trials preserve every output bit. Ordinary FMA changes at least one output in 120 of those trials. The largest observed exact-result coefficient `abs(error)/(u*(abs(A)*abs(B)))` is 0.978332, at most one; the ordinary-FMA coefficient is 8.59616. A different rounded result does not by itself violate the classical floating-point error bound. This is a published-family accuracy experiment on the stated size subset, not the full upstream 32–1024 grid or a vendor-wide BLAS grade. It makes no GPU or host-runtime speed claim; target speed is measured by the separate matched CPU experiments.

<!-- BLAS_ACCURACY_END -->

## 6. Current-semester requirements and other students' work

The [2026 final-project page](https://hackmd.io/@sysprog/arch2026-projects),
checked after its December 10 update, explicitly asks for a demonstrable
state-of-the-art result, public English development/report material and
reproducible source. It also requires a personally narrated illustrated video
of at least **25 minutes**, all members appearing and explaining their
contribution, and a full recorded AI defense of at least **20 minutes**.
The page states a deadline before **January 19, 2027**.

The comparison distinguishes instructor specifications from achieved student
results:

| Current project evidence | Standard it illustrates | Xcal's corresponding evidence |
|---|---|---|
| [FIR specification](https://hackmd.io/@sysprog/BkjGdD4xme) | Frozen arithmetic, competitive search, matched post-route cost, multiple physical conditions and an application demo | Explicit FP64 contract, actual exact/ordinary/RTL competitors, ablations and three placement seeds |
| [GQA specification](https://hackmd.io/@sysprog/BkOA-0Ug7g) | Calibrated baseline, matched resources, every output checked and negative controls | Identical scalar FPU/memory, full vectors, rational oracle and rejected bad answers |
| [FORMOSA specification](https://hackmd.io/@sysprog/B19kj64xmx) | Pinned platform, full-case repeatability, elapsed target cycles distinguished from host runtime, all slowdowns retained | Source-copy replay, separate instruction/device/CPU measurements, complete datasets and unfavorable hardware comparisons |
| [RTMux development record](https://hackmd.io/@sysprog/B116pQNgXx) | Real C906/Milk-V cache/PTE/DMA debugging, instructor feedback and upstream contributions | Actual current rv32emu execution and course AXI/Chisel integration; these are different from RTMux's physical-board/upstream-merge evidence |

The FIR, GQA and FORMOSA pages contained demanding instructor targets; they are not
treated as proof those students had completed every target. Topic-specific
FIR coefficients or GQA packing parameters are not silently imposed on Xcal.
RTMux provides concrete development evidence and sets a useful standard for
integration depth. Xcal's public adapter has not been described as an accepted
upstream contribution.

The two recordings require the student's own participation. This repository
contains the material and explanation route for them, rather than a synthetic
recording passed off as the student's work. The [Chinese guide](CURRENT_GUIDE_ZH_TW.md)
includes a presentation route and questions whose answers can be checked in
the actual code and outputs.

## 7. Use the library or command

From the repository root, with GCC/Clang, CMake and Ninja installed:

```sh
cmake -S xcal -B xcal/build/library-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build xcal/build/library-host --parallel 4
python xcal/tools/import_matrix.py xcal/examples/data/two_nodes.mtx demo.xcsr --rhs xcal/examples/data/two_nodes_rhs.mtx
xcal/build/library-host/xcal solve demo.xcsr solution.mtx
xcal/build/library-host/xcal verify demo.xcsr solution.mtx
```

On Windows, the executable is `xcal.exe`. `import_matrix.py` accepts a real
or integer coordinate Matrix Market matrix and a real array RHS. The RHS is
required, so an application load is never silently replaced by an artificial
one. `prepare_sparse.py` remains the SuiteSparse-archive importer; its receipts
explicitly identify datasets for which the benchmark uses `b=ones`.

```text
xcal solve problem.xcsr solution.mtx [ic0|jacobi [tolerance]]
xcal verify problem.xcsr external_solution.mtx [maximum_backward_error]
```

Exit 0 means the requested certificate passed. Exit 2 indicates invalid input
or usage. Exit 4 indicates solver/certificate failure. The JSON includes
dimensions, iteration/refinement counts, the upper bounds and the decision.
`verify` consumes the solution file; it does not replace the user's solver.

For a C application, [client.c](../xcal/examples/client.c) is a complete
working solve/certificate example. [calculus_client.c](../xcal/examples/calculus_client.c)
is a second independent consumer: an infinite exponential integral, an endpoint
singularity, an explicit Cauchy principal value, a Jacobian/divergence/curl and
a dense matrix product. It checks known answers and runs through both standard
RV32 software and the actual AXI backend as well as the installed host package.
The examples expose caller-supplied functions and arrays without benchmark-only
input generators. After `cmake --install ... --prefix <prefix>`, use:

```cmake
find_package(Xcal CONFIG REQUIRED)
target_link_libraries(your_application PRIVATE Xcal::xcal)
```

The package test builds a separate client against the installed export.
Only implemented public numerical headers are installed. The core APIs use
caller-owned storage. The certified solver requires `8*n+nnz` doubles of
workspace; the command allocates them for the user.

## 8. Reproduce and audit

The quick audit executes **no archived executable**:

```sh
cd xcal
python tools/check_review.py
```

It reads archived inputs, ELFs, logs and complete outputs; checks their
hashes against the records; recomputes every engineering residual using
Python `Fraction`; verifies certificate bounds; and checks deliberately
invalid controls. This checks the supplied evidence. A rebuild additionally
executes the implementation again:

```sh
python tools/reproduce_ecosystem.py
# With the documented target/RTL tools and pinned SuiteSparse inputs:
python tools/reproduce_ecosystem.py --rv32emu ../../rv32emu-current --full-software --thermal
# Optional: measure the generated course peripheral itself.
python tools/physical_course.py
```

Required target/RTL tools are RISC-V GCC, Java 21, sbt 1.13.1, Chisel 7.16.0,
firtool 1.160.0, Verilator and a C++ compiler. `RISCV_CC`, `JAVA`,
`SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT` and `ECOSYSTEM_CXX` select explicit
tool locations. Use `clang-format-20` or set `CLANG_FORMAT` to the equivalent
20.x executable when building upstream rv32emu. On Windows, upstream rv32emu
and the co-simulation runner use MSYS2 GCC; the host library and existing
clocked-core simulators use UCRT64 GCC. These runtime directories must be
available when launching their corresponding executables.
`CC` selects the host-library compiler; `ECOSYSTEM_CC` selects the POSIX
compiler for upstream rv32emu (default `gcc` in its MSYS environment).
The replay handles native clang-format's embedded Windows/MSYS path conversion.

`reproduce_ecosystem.py` defaults to RV32IM and V13, and writes new records
to `results/replay/rv32im`. Published V4/V5 and independent-review records stay
separate. `--isa rv32imfd --accumulator v5` reproduces the earlier profile.
`XCAL_ECOSYSTEM_RESULTS` can select a different absolute output directory.
The measured four-bank alternative is available with `--accumulator v10`.
Use a separate checkout/build directory when keeping both simulator builds,
and a separate `XCAL_ECOSYSTEM_RESULTS` directory for its receipts. Its course
validation covers the public APIs, complete power solve, three-domain
verification and all three physical seeds; the full thermal AXI solve below
is specifically the selected V13 run.

The replay automatically downloads and hash-checks the archives linked by [1138_bus](https://sparse.tamu.edu/HB/1138_bus),
[thermal1](https://sparse.tamu.edu/Schmid/thermal1) and
[bcsstk18](https://sparse.tamu.edu/HB/bcsstk18) in `xcal/build/datasets`.
The dataset SHA-256 values and RHS provenance are preserved with the evidence.
`python tools/fetch_datasets.py` performs just this download/verification step;
an existing archive with different bytes is rejected rather than overwritten.
To rerun the current matched CPU comparisons, install the pinned compiler and
CAD tools in [tool setup](REFINEMENT_REPRODUCE.md). The public archives supply
hash-checked input data and independent expected outputs. Preparation rebuilds
the numerical libraries and programs from source; it does not execute an
archived program. These commands do not require replaying every historical
experiment first:

```sh
# Rebuild the scalar CPU/FPU, then test and time the repaired competitors.
python tools/review_competitors.py prepare
python tools/review_competitors.py test
python tools/review_competitors.py solve
python tools/review_competitors.py residual --matrix 1138_bus
python tools/review_competitors.py residual --matrix thermal1
python tools/review_competitors.py residual --matrix bcsstk18

# Recompile all seven native workloads, including target math, and verify
# every loaded byte against the controls before running new hardware.
python tools/evaluate_v5.py --variant v13 prepare
python tools/test_acc_v5.py --module v13
python tools/evaluate_v5.py --variant v13 build
python tools/evaluate_v5.py --variant v13 run
python tools/evaluate_v5.py --variant v13 physical
```

The hardware driver retains its original filename, `evaluate_v5.py`, while
sharing one implementation across the later variants. Use `--variant v10`
and `--module v10` to replay the four-bank alternative. Preparation is common
to the variants. Recompiled ELFs may contain different temporary symbol names;
their loaded bytes, entry points and segment properties must match the controls.
The seven native workloads and 29 repaired-comparator executables are checked
this way in the current evidence.

New comparator records go to `results/replay/review`; new hardware records go
to `results/replay/hardware`. `XCAL_REVIEW_RESULTS` and
`XCAL_HARDWARE_RESULTS` override those destinations. The published records in
`results/review` remain separate. The arithmetic-vector tests use Icarus Verilog;
the full CPU uses Verilator, and physical implementation uses Yosys/read_slang
and nextpnr-ecp5. The complete comparator solves and three physical seeds take
longer than the short API tests.

The external matrix-accuracy experiment uses the public [Grading the BLAS](https://github.com/Reference-LAPACK/grading-the-BLAS)
generators at commit `92cc7c553e4b67f695b013e074feb5b19749ae14`:

```sh
git clone https://github.com/Reference-LAPACK/grading-the-BLAS ../../grading-the-BLAS
git -C ../../grading-the-BLAS checkout --detach 92cc7c553e4b67f695b013e074feb5b19749ae14
python tools/test_blas_accuracy.py --upstream ../../grading-the-BLAS --runner build/ecosystem/xcal-rv32 --course-records results/replay/rv32im
```

On Windows, the runner has an `.exe` suffix. This rebuilds isolated host and
RV32IM libraries and calls `xc_gemm`; the earlier course replay supplies the
actual RTL runner. Upstream input generators are used unchanged and are not
redistributed. Standard-library random distributions can vary between host
toolchains, so the archive preserves every actual input byte for the audit.
The independent checker recomputes all output entries with exact dyadic
integers and Python `Fraction`, including all tested permutations.

The earlier baseline reconstruction remains documented in
[REFINEMENT_REPRODUCE.md](REFINEMENT_REPRODUCE.md). It includes the ordinary-FMA,
Polkadot and earlier architecture controls. Adaptive verifier tests are available
through `tests/test_adaptive_verify.py`; `tools/benchmark_counterdesign.py`
preserves the matched interval, initial/coarse-bound and public-API comparisons.

Frozen HDL commands are relocated through their relative source manifests;
reproduction does not require this author's Windows checkout path.
After `check_review.py` and its three historical-control audits pass,
`python tools/render_ecosystem.py` regenerates the current tables and figures
(the figure renderer additionally requires Matplotlib).
On Windows the large synthesis uses the same 64 MiB stack reservation as the
matched baseline (`YOSYS` selects that executable); only the PE stack-reserve
field differs from the original OSS CAD Suite binary. The instruction code and
synthesis options are unchanged. The tool provenance is preserved with the
physical result. Linux does not require this Windows executable-header change.
Create the preserved copy with `python tools/windows_yosys_stack.py PATH_TO_YOSYS_EXE`,
then set `YOSYS` to its printed path. On Linux, a sufficiently large process
stack (`ulimit -s 65536`) handles the same deep synthesis recursion.
The long thermal run simulates each actual device clock; its host duration
is not a measurement of the target processor's real-time speed.

[Raw current evidence](../xcal/results/review) includes input/solution
archives, source versions, generated Chisel/RTL, simulator artifacts and
logs. [V4 controls](../xcal/results/ecosystem) and
[earlier controlled performance evidence](../xcal/results/optimized)
preserves the complete solve and physical ablations. Historical build sources
are versioned rather than edited to appear identical to a later packaging
change.

## 9. Development record for this refinement

The independent review of `1038f01` found defects that the earlier summary
had missed. Git had normalized CRLF files after the evidence was measured,
so a clean checkout failed its hash checks. A byte-only commit restores the
measured representation without changing program tokens. Three exact-software
adapters also restarted signed-zero cancellation fallback from advanced
pointers. They now restart from the caller's original vectors; independent
full-range tests cover positive, negative, non-unit and zero strides on host
and clocked RV32. New timing records replace those buggy-adapter comparisons. A further range-guard
fix allows exact zero products without forcing the entire dot product through
the fallback. The repaired software is therefore stronger on thermal boundary
rows; its faster results reduce the claimed hardware speedup. Original and
zero-aware guards are both retained when selecting the fastest valid result.
Upstream xsum also receives compiler builtins, as in its optimized complete-solve
build; the report does not attribute that improvement to the cancellation fix.

The previous default guest required F/D instructions although the course core
is RV32IM. The current default compiles every guest numerical object to
RV32IM, disables F/D in official rv32emu, and checks executable instructions.
The CLI also reuses the certificate already returned by a successful
certified solve, eliminating a redundant complete verification pass.

Hardware refinement tried eight concrete alternatives. V6 uses exact word
maps to bound first readout; V7 adds four accumulator words per cycle; V8
removes a redundant parallel-multiplier stage. V9 combines wider updates,
fused multiplication and a shared add/subtract datapath. Its actual critical
path revealed a request-address mux feeding arithmetic RAM reads. V10
registers context-word read addresses, reducing LUTs and making all three
full-CPU seeds pass without changing the measured arithmetic workload cycles.
V11 measures a two-bank update between the one-word and four-bank designs.

Routing the actual generated course peripheral exposed a separate V8 timing
failure. V12 applies both the registered read address and shared arithmetic
to the one-word design: its peripheral passes, but its full CPU misses one
seed. V13 removes that extra arithmetic change. V13 passes all three 25 MHz
seeds at both boundaries, while preserving V8 application cycles. The full CPU costs
six more LUTs and eight more flip-flops than V8; the course peripheral saves
458 LUTs. V13 is the selected integration; V10 remains the faster alternative.
The subsequent V10 course replay also passes its three physical seeds, using
7,345 peripheral LUTs versus V13's 6,304. Its lower full-CPU solve cycle count
comes with higher area at both boundaries. Every failed seed remains visible. Users build one selected
device and do not assemble these experimental versions.

A fresh Git clone first rebuilt the host package and a newly cloned, pinned
official rv32emu for the V8 course replay. After the timing repair, a second
fresh project clone at `76bb17d` rebuilt V13 from committed source with no
copied build files. That second replay reused the clean pinned upstream
checkout and installed toolchain caches. Both passed 14 RV32IM applications,
20 file workflows, adaptive contracts and installed calculus/matrix consumers,
with no tracked changes in either source tree. Long complete solves have
their own records and are not inferred from these short tests. A third clean
Git checkout at `c035c55` completes the same short course checks for V10 and
routes its actual generated peripheral. It reuses the pinned upstream and
caches; the build-only adjustment accepts two static bank-generate lint
warnings without changing measured numerical RTL. Nine repaired
software comparators also passed 74,790 additional host cases covering
special values, subnormals, range-guard boundaries and five stride combinations.

The remainder of this section records the earlier refinement that created
the reusable interface and the controls retained by this review.

The review found a weak link to the current course runtime, inconsistent
backend selection for vector sums, no ordinary file-oriented interface, and
no outward residual certificate. The new path addresses these directly.

Integration exposed an MSYS2 allocator/page-fault conflict; the host launcher
now eagerly commits those arenas without patching upstream guest semantics.
Interoperability testing exposed CRLF Matrix Market headers; the target reader
now accepts both LF and CRLF. Certification exposed the distinction between
normwise convergence and per-equation error in `thermal1`; exact-residual
refinement now closes that gap. Corrupted solutions and a genuine floating
false-zero example are rejected through all three execution paths.

The package exports only implemented public APIs and rejects unsupported
backend/compiler combinations at configuration time. Separate installed
consumers check its public interface; independent rational oracles check its
numerical results. Existing PCG code is reused, and caller-owned storage stays
bounded. Historical measurements retain the exact source versions that
produced them, including experiments running while packaging was improved.

A separate source-only copy and fresh pinned upstream checkout rebuilt the
host package, generated Chisel RTL, official emulator and all target libraries,
then passed 14 application runs and 20 file-workflow runs. That replay exposed
and fixed Windows host-compiler leakage into the POSIX upstream build, plus
native clang-format's embedded MSYS path handling. The original upstream
tracked files remained unchanged. This replay is distinct from the separately
recorded long thermal solve and physical/performance experiments.

A ten-run control then isolated a small instruction-count difference in that
replay. Both rebuilt runners give identical counters with identical guest
arguments. Changing the executable-name argument to the longer checkout path
adds 11 guest instructions in the verifier; changing its input filenames does
not. All device clocks, reads, writes and numerical outputs remain identical.
Commands retain the actual arguments so this startup cost is reproducible.

The final simplification passes consolidated the interval/FMA experiments into
one benchmark driver and one independent property-test harness, removed their
duplicate C entry points, and retained their original measured source versions.
The new public API adds no allocations and leaves both frozen exact CLI ELFs
byte-identical. The installed consumers and standard-RV32 software/AXI fallback
tests cover the resulting package. The earlier V5 unit additionally passed
206,513 interface commands in each multiplier configuration and 35 complete
application/control executions. Retained controls include the initial FMA
prototype's expensive thermal fallback and a V4-parallel timing failure.

A separate source-only copy, initialized with empty project build directories,
built the final package and the V5 integration using the new output directory.
The last API changes were rebuilt and rechecked in that copy. It passed 14 application runs,
20 file-workflow runs, two adaptive-API backend checks, and two complete
calculus/matrix consumers. Its nested original outputs and build records are
preserved in `results/v5/final_replay.zip`; the final evidence checker validates
them independently. This replay reuses the pinned, unmodified upstream checkout
and tool caches; it does not use archived binaries as build inputs.
