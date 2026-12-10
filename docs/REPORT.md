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

All three full solutions execute on standard RV32IMFD and match every host binary64 value. The 1,138-variable and 82,654-variable complete solves also execute through actual Chisel/AXI accumulator RTL. The structural case is additionally checked through that RTL; its complete solve uses the standard-RV32 software backend. Every stated bound passes the same `1e-8` threshold and is checked independently using exact rational arithmetic.

The full original-RHS thermal RTL run retired **29,493,225,535 RISC-V instructions**, with **19,280,421,896 device clocks**, **1,003,607,226 MMIO reads** and **3,287,315,262 writes**. Instruction and device-clock counts are separate measurements, not a summed CPU-cycle score. The completed V4 control used 21,459,189,852 device clocks for the same answer and instruction/read/write counts. V5 reduces peripheral clocks by **10.15%**; whole-CPU timing is measured separately below.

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

## 3. What is new, and what is inherited

Exact/Kulisch accumulation, error-free transforms, IC(0), PCG, iterative
refinement and reproducible Krylov solvers are established techniques.
[Reproducible PCG](https://arxiv.org/abs/2005.07282) and
[ExBLAS](https://github.com/riakymch/exblas) are explicit prior art.

The contributions here are an implemented and measured combination:

1. **An economical full-range binary64 accumulator.** V2 caches rounded
   readout; V3 bounds scans using operand exponents and count; V4 represents
   untouched upper sign-extension words with a bitmap. Exact state remains
   reconstructible. V5 reuses normalization across rounding directions and
   omits a provably zero product word; its default multiplier removes serial
   partial-product state. Broad exponent ranges, cancellation, all five rounding
   modes, flags, context operations and reset/backpressure remain tested.
2. **A complete RISC-V execution path.** The numerical library runs through
   standard RV32IMFD code on the current official `rv32emu`, driving the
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
  B --> C[Standard RV32IMFD ELF]
  C --> D[Official sysprog21 rv32emu]
  D --> E[Ordinary RISC-V MMIO loads and stores]
  E --> F[Chisel wrapper using 2026 MyCPU Axi4LiteIO]
  F --> G[Actual V5 accumulator RTL]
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
operations; it is not a full standard-D CPU. The official-emulator path does
execute standard D instructions. Neither a simulated CPU nor a routed design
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

| Complete residual | V5 exact cycles | Fastest exact software | Software cycles | Speedup | Ordinary FMA cycles | FMA rows with different bits |
|---|---|---|---|---|---|---|
| 1138_bus | 850,184 | fpe2 | 7,239,774 | 8.52× | 803,850 | 1,137 |
| thermal1 | 103,518,589 | software | 1,471,938,111 | 14.22× | 99,742,701 | 82,406 |
| bcsstk18 | 23,066,507 | xsum | 232,126,820 | 10.06× | 22,285,360 | 11,214 |

The exact software candidates are the full software accumulator, guarded TwoProduct/xsum and lazy expansion filters of lengths 1, 2, 4 and 8. All exact candidates and V5 also reproduce every rational-reference residual bit.

| Complete power-system solve | CPU cycles | Numerical result |
|---|---|---|
| V5 exact hardware | 351,750,053 | All 1,138 values bit-identical to exact software |
| Fastest exact software: lazy FPE2 | 2,567,457,939 | Same exact solution |
| Public parallel exact RTL + same scalar FPU | 341,156,438 | Same exact solution |
| Optimized ordinary FMA | 345,989,554 | Different values; also passes the 1e-8 componentwise threshold |

V5 is **7.30× faster** than the fastest measured exact software in the complete solve, with **1.66% more cycles** than ordinary FMA. The public parallel accumulator uses fewer cycles: V5 takes **3.11% more**; its area cost is compared below.

The ordinary-FMA solve's independently evaluated componentwise backward error is approximately 1.04588e-12. It is a valid and cheaper answer for this tolerance; exact output reproducibility is the additional contract being measured.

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
| Public parallel exact + same CPU/FPU | 101,127 | 7,763 | 26 | 0 | Does not fit in any of 3 seeds |

On the same LFE5U-85F / CABGA756 / speed-6 target, V5 uses **72.47% fewer full-CPU LUTs** than the reproduced public parallel design while taking 3.11% more solve cycles. All three V5 routes meet 25 MHz (minimum **26.61 MHz**). The boundary includes scalar CVFPU, legacy operations and the observable debug mux, with automatically assigned pins; external RAM is excluded. These are routed-design results, without a board or power measurement.

<!-- PHYSICAL_END -->

The measured comparative advance is the combination of exact results,
competitive whole-application cost, lower hardware cost than the reproduced
parallel accumulator, and reuse in general numerical software. The ranking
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

| Full certificate | V5 exact hardware | Same exact API in software | Scalar intervals | Initial FMA prototype | Coarse-bound ablation | Adaptive FMA API | Fastest scalar / V5 cycles |
|---|---|---|---|---|---|---|---|
| 1138_bus | 2,154,503 | 37,516,600 | 6,491,696 | 2,325,278 | 1,936,653 | 1,951,455 | 0.899× |
| thermal1 | 223,987,858 | 3,146,332,817 | 819,032,425 | 3,177,089,814 | 207,172,724 | 208,245,635 | 0.925× |
| bcsstk18 | 48,540,685 | 577,453,295 | 200,378,314 | 50,180,254 | 45,676,269 | 45,831,601 | 0.941× |

These are complete verifier CPU cycles, including validation, both sums and outward bounds. All methods pass `1e-8` against the same full answers and independent rational checks. The software-API column is not claimed as the strongest practical certificate competitor; the scalar methods supply that stronger challenge, and the final column selects the fastest for each dataset. The initial FMA prototype falls back on thermal boundary zeros; the improved API needs no exact fallback on these three datasets. The scalar competitors require the 23,229-LUT CPU/FPU; V5 requires 27,839 LUTs and 26 rather than 17 DSPs. A ratio below one means scalar verification is faster. Thus exact hardware is not necessary merely to certify these answers. The coarse-bound ablation disables only denominator tightening; the production API avoids an unnecessary exact fallback in the near-threshold regression test.

| Matched implementation control | Complete 1,138-variable solve | Complete thermal certificate |
|---|---|---|
| V4, serial multiplier | 356,402,015 | 228,028,321 |
| V4, parallel multiplier | 352,285,181 | 224,580,775 |
| V5, serial multiplier | 355,866,887 | 227,435,404 |
| V5, parallel multiplier | 351,750,053 | 223,987,858 |
| V5, normalization reuse disabled | 351,750,053 | 224,483,044 |
| V5, product-word omission disabled | 352,285,181 | 224,085,589 |

All controls reproduce the same complete output bytes. Parallel multiplication explains most of the solve improvement; the two V5 shortcuts provide a smaller additional reduction. The physical controls below retain every seed, including missed timing.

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
They prevent a claim of superiority obtained merely by choosing a weak opponent.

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
| [Exact fused dot-product-add, ARITH 2023](https://arith2023.arithsymposium.org/papers/Exact%20Fused%20Dot%20Product%20Add%20Operators.pdf) | Fixed-length exact FP64 operators and parallel arithmetic | Numerical/architectural reference; no fabricated implementation result |
| [CVFPU](https://github.com/openhwfoundation/cvfpu), [xsum](https://github.com/radfordneal/xsum), [ExBLAS](https://github.com/riakymch/exblas) | Current usable scalar floating point and exact/filtered software alternatives | Pinned source; guarded TwoProduct/xsum and four scalar expansion lengths actually executed |
| [Polkadot](https://github.com/fommil/polkadot) | Public parameterized exact-dot RTL, instantiated at binary64 | Unmodified arithmetic, complete vectors/applications and full-CPU hardware cost measured |
| [ARITH 2025 dot-product-add](https://www.arith2025.org/proceedings/215900a073.pdf), [MXDOTP](https://arxiv.org/abs/2505.13159), [TransDot](https://arxiv.org/abs/2605.07245) | Contemporary fused/reduced-precision hardware and RISC-V operand delivery | Relevant design context; different input/output contracts are stated |
| [RVBNA](https://github.com/riscv/riscv-isa-manual/blob/main/src/unpriv/rvbna.adoc) and [December 2026 QEMU patch series](https://lore-kernel.gnuweeb.org/qemu-devel/20261201160100.1911581-1-max.chou%40sifive.com/T/) | Current RISC-V dot-product normalization work | Reviewed numerical contract; not silently equated with an unbounded exact FP64 sum |
| [2026 DPU project](https://nlnet.nl/project/DPU/) | Current open-hardware development | Public implementation state recorded in earlier comparison notes; not assigned an unmeasured performance score |

The scalar expansion implementations adapt published techniques to this RV32
interface. Their timing is not presented as the performance of upstream
AVX-vectorized ExBLAS. Existing research predates this project; the evidence
supports the concrete implementation and comparison, not a claim to have
invented exact accumulation.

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
python tools/check_ecosystem.py
python tools/check_optimized.py
python tools/check_v5.py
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

`reproduce_ecosystem.py` writes current records to `results/v5/ecosystem`,
preserving the frozen V4 comparison records in `results/ecosystem`.
`XCAL_ECOSYSTEM_RESULTS` can select a different absolute output directory.

The replay automatically downloads and hash-checks the archives linked by [1138_bus](https://sparse.tamu.edu/HB/1138_bus),
[thermal1](https://sparse.tamu.edu/Schmid/thermal1) and
[bcsstk18](https://sparse.tamu.edu/HB/bcsstk18) in `xcal/build/datasets`.
The dataset SHA-256 values and RHS provenance are preserved with the evidence.
`python tools/fetch_datasets.py` performs just this download/verification step;
an existing archive with different bytes is rejected rather than overwritten.
For a fresh reconstruction of the clocked comparison platform, first install
`requirements-refinement.txt`, run `python tools/reproduce_refinement.py`, then
`python tools/fetch_datasets.py` and `python tools/reproduce_optimized.py --physical`.
The [tool setup](REFINEMENT_REPRODUCE.md) lists the pinned compiler and CAD
versions. These steps generate the libraries, complete application inputs and
baseline CPU models needed by the following comparisons. Then run
`tools/benchmark_residuals.py --matrix NAME` for each of the three names and
`tools/compare_full_hardware.py` for the complete public-hardware comparator.
`python tools/benchmark_certificates.py` measures the complete public verifier
on the same clocked CPU, using both API backends. Once those frozen inputs exist,
the current hardware controls and cheaper certificates are replayed with:

```sh
python tools/test_acc_v5.py
# Repeat build/run for parallel, serial, v4_parallel, no_normal_cache, no_trim:
python tools/evaluate_v5.py --variant parallel build
python tools/evaluate_v5.py --variant parallel run
# Repeat physical for parallel, serial and v4_parallel:
python tools/evaluate_v5.py --variant parallel physical
python tests/test_adaptive_verify.py
# Repeat for --method interval, gamma and adaptive_coarse:
python tools/benchmark_counterdesign.py --method adaptive
python tools/benchmark_counterdesign.py --method adaptive --platform isa
python tools/archive_v5.py
python tools/check_v5.py
```

Frozen HDL commands are relocated through their relative source manifests;
reproduction does not require this author's Windows checkout path.
After all three evidence checkers pass,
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

[Raw current evidence](../xcal/results/v5) includes input/solution
archives, source versions, generated Chisel/RTL, simulator artifacts and
logs. [V4 controls](../xcal/results/ecosystem) and
[earlier controlled performance evidence](../xcal/results/optimized)
preserves the complete solve and physical ablations. Historical build sources
are versioned rather than edited to appear identical to a later packaging
change.

## 9. Development record for this refinement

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
tests cover the resulting package. The selected V5 unit additionally passes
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
