> Development history. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified result. Earlier numerical tables retain their measured revision and scope; the native-calculus continuation is recorded at the end.

# Refinement development and review log

## 2026-12-10: freeze scope and evidence

Read the course project specification and FIR/GQA/INT8 topic specifications. Recorded explicit numeric contracts and comparison requirements before implementation in [REFINEMENT_REQUIREMENTS.md](REFINEMENT_REQUIREMENTS.md). Existing fixed-point and LibBF work remained available. The original December 6 report remains historical.

Selected full-range exact binary64 dot as a shared hardware primitive. Existing Kulisch/reproducible-reduction literature ruled out an algorithm-novelty claim. Implemented C and RTL semantics, five rounding modes, special values, context access, and a blocking CPU integration. Independent rational tests exposed the difference between directed overflow and nearest overflow near 2^1024; corrected the oracle threshold and added regression cases. Signed-zero distinctions were made explicit.

Implemented reusable vector quadrature, improper/PV interfaces, endpoint-distance tanh-sinh, forward AD, matrix products and sparse PCG. Used exact reductions in eight target applications. Compared six initial backends, including pinned upstream xsum; retained sequential cancellation failure.

Measured the first complete candidate with Icarus. Built a faster Verilator CPU harness and compared all 48 then-current ELFs: cycles, retirement, ECALL count, exit and output bytes matched. Subsequent final application measurements use this clocked harness, with fresh Icarus integration and unit checks. The initial commit `387b7f1` is a checkpoint, not the final validated source revision.

## Review passes: reuse, quality, efficiency

**Reuse.** Kept musl, LibBF, xsum and CVFPU as attributed upstream components. Added a minimal source manifest for CVFPU/common_cells. Reused the existing exact C model as the architectural custom-instruction model while maintaining a separate rational numerical oracle. Rejected a broad refactor of old and new quadrature tables during this change: it would alter legacy paths without improving the current contract. No parallel review agents were used.

**Quality.** Found and fixed a false-success result on an interval only one subnormal wide: midpoint rounding left no representable interior, yet the old path could return zero. Both finite-GK and endpoint-aware quadrature now reject this as precision failure. Added nonfinite global-result/tolerance checks, corrected a tanh-sinh tail estimate that retained only the second side, validated CSR row bounds before access, and preserved nonfinite norm failures. Source hashes are captured before benchmark execution and checked afterwards. Silent simulator exits now include the process return code.

**Efficiency.** Shared the accumulator word-read path between state access and arithmetic. Replaced a 53×53 multiplier with four uses of a 27×27 multiplier; tested both against the same external-interface vectors. Added an actual UMAC-only core configuration, then checked 688 boundary/random UMAC operations and short 128/256/512-bit LibBF kernels. Added normal, rounding-boundary and saturation distributions to legacy tests, plus a musl sqrt with integer correction under the same exact floor contract.

During mesh-scaling tests, identified unconditional PCG restart every 32 iterations as an avoidable loss of conjugacy. The solver still recomputes true residuals periodically, but replaces/restarts only after significant drift or a false convergence indication. Rebuilt the target application suite and reran independent solver tests after this change.

No optimization to cache XACC's two-half readout was attempted in this revision; both readout scans are charged. No physical-area result was inferred from generic cell counts.

## Stronger competitor and final experiment

Integrated unmodified CVFPU FP64 FMA with three distributed registers using a CUSTOM-2 adapter. Added plain FMA and guarded TwoProduct+xsum backends. An exponent guard avoids claiming error-free residual extraction when product underflow/overflow would invalidate it; special/extreme cases use exact software fallback. These competitors report numerical values, not XACC-compatible exception flags. FMA adapter tests cover 1,507 triples and 123 full-range guarded dots.

Rebuilt 64 application ELFs, measured all eight backends on the clocked core, and checked 48 against the instruction interpreter. Ran a 31/63/127 heat-equation mesh sweep against independent discrete solves and an analytic manufactured solution. Added seven whole-CPU synthesis configurations using one Slang/Yosys/ABC flow, including the pinned CVFPU configuration.

The plain FMA win is retained, along with its cancellation failure. The appropriate research claim concerns the measured cost of exact reduction in this blocking RV32 configuration. Neither globally fastest general calculus nor instructor acceptance is asserted.

## Verification scope and invalidated receipts

* Final numerical-layer edits invalidated earlier host and application receipts; those suites were rebuilt/rerun. Current receipts are `vector.json`, `applications_core_verilator.json`, `applications_emu.json`, and `heat_scaling.json`.
* The initial 48 Icarus application runs and Icarus/Verilator parity are retained as calibration history. They are not relabeled with final source hashes.
* XACC RTL did not change during numerical-layer review; both multiplier configurations were nonetheless rerun against the final host model. Strict Verilator lint passes for XACC and UMAC-only.
* The CPU regression ran 20 programs on Icarus, using independent Python integer expectations. QEMU was not installed on this host; no fresh QEMU run is claimed. Reset, memory wait and disabled-XACC trap tests are separate receipts.
* Existing long multiprecision integration/root experiments and host Arb certificates were not all regenerated. The new nine MP clocked runs are explicitly a bounded arithmetic kernel.
* A host-only verification build omitted `-fno-builtin` when including a custom memory routine and stalled. That build was discarded; the corrected host build omits the custom memory routine and uses freestanding/no-builtin flags. Target builds already used these flags. No result from the stalled build is accepted.

See [reproduction](REFINEMENT_REPRODUCE.md) for exact commands, source pins and known portability boundaries. `tools/check_refinement.py` rejects mismatched current-source receipts rather than treating a stale pass as current evidence.

## Continued device implementation and portable integration

The first published refinement was not treated as completion of the stronger
physical/integration request. Full CPU configurations were mapped, placed and
routed on ECP5 using the same package, speed grade, 25 MHz target and three
seeds. XACC and CVFPU meet that internal-clock target; LUT, DSP, FF and RAM
resource costs are all retained. The boundary excludes external-memory timing
closure, a board-specific pinout and power measurement.

An AXI4-Lite slave was added with independent AW/W buffering, stable responses
under stalls, byte strobes, error responses and context registers. Its C driver
and a separate Xcal RV32IM platform allow the eight numerical applications to
execute using standard loads/stores with custom decoders disabled. Output bytes
match the independently validated software-exact applications; memory-stall
variants pass as well.

The live course homework page identified `sysprog21/ca2026-mycpu`, rather than
the older 2025 repository. Only its public AXI bundle and license were vendored,
byte-for-byte at the recorded commit. A separate Chisel wrapper compiled with
the course versions, generated Verilog through firtool 1.160.0, and passed the
same 8,635 bus transactions and 1,005 rounding checks as the raw slave. This is
not relabeled as a completed course-core application run.

The public Polkadot arithmetic was configured for binary64 with 32 headroom
bits, retaining its source and BSD license unchanged. All 6,000 independently
checked result values match; 150 signaling-NaN NV-flag differences are retained.
All eight applications use the same native ELFs and match output bytes. The
parallel unit wins on cycles, which is shown in the results. Its area/timing
comparison requires the same full-CPU physical flow. Host stack and loop-unroll
limits were addressed without removing checks or modifying upstream arithmetic.

Post-implementation review used separate reuse, quality and efficiency passes.
The AXI harness was tightened to reject missing, empty or truncated command
streams; raw and Chisel-generated simulations were rerun. Large detailed timing
reports are kept in lossless archives rather than duplicated in JSON summaries.
Generated Chisel artifacts have their own hashes/archive, distinct from tracked
source and historical build binaries. Existing numerical/CPU source remains
unchanged, so its accepted numerical results remain applicable.

The direct exact-dot comparison was extended to the heat-scaling workload.
All three mesh sizes reuse the original native ELF bytes and require identical
solution output bytes and retired-instruction counts. Polkadot uses 19,748,758,
74,743,338 and 290,405,469 cycles for 31, 63 and 127 unknowns respectively,
retaining its cycle-count advantage. The added checker verifies those receipts
against the independently validated XACC heat experiment.

The course project page was rechecked after its December 10 edit. The current
delivery requirements specify a personally narrated illustrated video of at
least 25 minutes and a separate full AI-agent defense recording of at least
20 minutes. The requirements report was corrected and a 27-minute presentation
outline plus live-defense prompts were prepared from the actual implementation
and experiments. No recording or defense transcript was fabricated.

## December 10: external engineering workloads and scalar-FPU refinement

Added an allocation-free CSR/IC(0)-PCG implementation and a standalone C
solver. Three external SuiteSparse matrices replace small manufactured cases
as the sole application evidence. Thermal1 uses its original RHS; 1138_bus
and bcsstk18 explicitly use b=ones. Every returned row is checked with exact
rational residual arithmetic. Retained IC(0) pivot rejection and the slower
host results against SciPy/SuperLU. Complete host solutions are archived.

The original 1138_bus RTL solve took 1,927,360,696 cycles. Profiling showed
84.2015% of retired instructions in scalar soft-float helpers. Added unmodified
December 8 CVFPU division/sqrt sources and a custom integer-register ABI for
scalar add/sub/mul/div. Both sides receive the same scalar hardware. Fixed
input-valid/ready circular dependency and an incorrect SIMD completion input;
7,280 scalar cases at each of two memory latencies and 4,432 protocol commands
then passed, including 84 reset/flush cancellations.

Implemented readout caching (V2), an exponent-derived normalization window
(V3) and implicit upper sign-extension words (V4). Kept the original context
and five-mode exact-result semantics. V4 passed 4,182 direct RTL vectors,
48,997 products and 206,513 commands, plus the parallel-multiplier ablation.
Full engineering cycles decrease from 473,455,226 with scalar FPU and V1 to
425,745,956 / 380,552,192 / 356,402,015 with V2/V3/V4. Entire outputs agree.

Strengthened competitors with scalar hardware, early-exit floating expansions,
lazy xsum initialization and a streamed ordinary-FMA row adapter. Kept slower
exact alternatives and the ordinary-FMA cycle win. Re-ran all eight complete
calculus/matrix applications on the current cores and matched every output byte.

### Post-implementation review: codex-simplify

Scope came from tracked modifications plus task-related untracked sources;
generated artifacts and upstream arithmetic were excluded from cleanup.
Three independent local passes were aggregated; no subagents were used.

**Reuse:** introduced `optimized_evidence.py` for shared receipt paths, source
hashes and execution enumeration. `archive_optimized.py`, `check_optimized.py`
and `render_optimized.py` use it. A single `reproduce_optimized.py` orders the
existing experiment recipes. Kept the measured V1/V2/V3/V4 RTL and frozen
recipe copies: folding them together after measurement would invalidate
source-identity receipts and obscure ablations without changing behavior.

**Quality:** checked cache invalidation, full-range fallback after context
writes, the six-word product/count bound and implicit sign reconstruction.
New evidence verification checks all returned values and independent residuals,
not just a `passed` field or a sampled prefix. It distinguishes simulation
cycles from host duration and physical internal clocks from board measurements.

**Efficiency:** removed gather-array overhead from the ordinary-FMA comparison;
kept its improved result. Archived raw generated artifacts once with hashes
instead of duplicating large output/log payloads in every summary. Rejected
unrelated numerical-method rewrites and renaming-only churn.

The review did not change measured numerical/RTL source. Its new receipt
checker, archive builder and reproduction plan were exercised. Existing
refinement, hardware and sparse consistency checkers were rerun; the current
checker and its complete artifact results are recorded in
`xcal/results/optimized/checked.json`. No old physical resource counts are
paired with the new scalar-FPU cycle measurements.

All four lazy expansion lengths were then run on the complete application. Length 2 is fastest at 2,567,457,939 cycles; V4 is 7.20× faster than this strongest measured baseline (8.28× versus the separate guarded-xsum baseline). All three V4 route seeds passed, with 27,828 LUT resources, 4,583 FF, 21 DSP and 73 RAMW. The final checker verifies 50 archived execution records, 14 complete engineering solves and three physical configurations with three seeds each.

A separate 701-file source-only copy, excluding the entire local build directory, passed all four receipt checkers. This verifies that the published artifacts suffice for verification without relying on the development build products.

## December 11, 2026: restore native calculus as the main application

The independent review found a scope problem: exact sparse solves did not
finish the original calculus interface, and a host FLINT frontend did not
demonstrate native RISC-V numerical execution. The continuation therefore
built the enclosed expression, derivative, integration, PV and root APIs into
the same installed `libxcal.a`, with one shared CLI. Host FLINT/SymPy now serve
as test references and a separately compiled competitor.

The proof path uses directed intervals, interval Taylor coefficients,
analytically bounded Gauss panels, structural endpoint/tail bounds, and
bracketed interval Newton/bisection. Decimal inputs and outputs retain their
enclosures. Exact integer certificates accompany the compact binary Gauss
tables. Existing binary64 scalar/vector false-success cancellation cases were
also repaired, with the common quadrature rule consolidated.

Adversarial checks exposed several concrete defects during development:

- `abs` at a corner could be mistaken for a right derivative. Derivative
  queries now validate an open neighborhood.
- Ordinary whole-line convergence cannot follow from cancelling divergent
  tails. Ordinary and symmetric-PV paths now have distinct proof obligations.
- Dependent C calls joined by bitwise OR had unspecified evaluation order.
  These calls were sequenced before recording the final evidence.
- A zero-containing enclosure could satisfy absolute width while failing any
  useful relative requirement. Explicit absolute, relative, both and mixed
  policies now expose the contract. Tiny nonzero and huge absolute-accuracy
  cases independently check it, including printed decimals.
- A constant per-panel quadrature allowance could stop global error from
  shrinking. Length-proportional allowance then overconstrained endpoint
  singularities. The final controller shares the global allowance, refreshes
  budget-sensitive panels when needed, and always checks the summed interval.
- Refreshing every Taylor panel after each split added unnecessary quadratic
  work. Budget-only refreshes now target analytic panels and are amortized.

The rigorous RV32IM comparator uses actual FLINT 3.6.0/GMP/MPFR target code.
Early measurements were unfavorable, particularly with warm caches. Changes
included certified precomputed rules, adaptive ellipse/node selection,
single-round elementary bounds, reduced logarithm series, small allocation
reuse and point-product specialization. The resulting cold and warm tables
are both retained in the current report; no result memoization was used.
Heap instrumentation is identical for both programs and records program-break
high-water growth rather than claiming a live-allocation or stack measurement.

The same XACC hardware was connected to libbf integer products through 53-bit
decomposition and full-width accumulator readback. Every 1–63-word rectangular
shape was tested with four input families on the actual AXI RTL. Complete CPU
programs cover a 1024-bit root, a 512-bit finite integral, a principal value and
an improper integral. A final dispatch refinement keeps ineligible small
products from making an out-of-line hardware-adapter call.

Current validation includes 299 host cases, the complete 113-case 128-bit
RV32IM suite, 5,600 elementary contract checks, 408 integer-verified Gauss
nodes/weights, installed-package consumers and 15,876 AXI integer products.
The maintained scripts save complete outputs, exact references, executable
and source identities, compiler commands and simulator counters. CI adds
GCC/Clang builds and memory/undefined-behavior checks.

Historical tests now export the exact matrix-era commit `b4032e7` and run that
commit's original checkers. Its three controls and independent review passed
again. This preserves their strict source checks without making current
calculus code inherit old performance claims. Legacy multiprecision experiment
entry points explicitly replay their historical revision; current programs
all build through CMake. The README, English report, Chinese guide and defense
outline now follow the same calculus-to-RISC-V explanation.

## Clean-checkout and cross-compiler follow-up

Linux validation exposed two portability defects after the first native
candidate. Copying a limb-free libbf value passed null pointers to a zero-byte
`memcpy`, which is undefined in C. The generated vendor adapter now skips
that call; zero, infinity and NaN copies have explicit regression checks.

The Linux GCC build also selected libbf's AVX2 NTT, whose 50-bit moduli assume
64-bit limbs. That contradicted Xcal's fixed 32-bit-limb ABI and caused an
invalid shift and nontermination. The adapter now selects the NTT by both
host capability and limb width. It retains host ISA options and the integer
NTT. The identity `(2^4096-1)(2^4096+1)=2^8192-1` exercises this path without
using another multiplication implementation as its expected answer.

Both GCC and Clang subsequently passed the full numerical suite, explicit
AVX2 builds, and address/undefined-behavior checks. The obsolete 300-line
vendor integration guide was replaced by one short provenance/adapter note
linking to the current build and report. Final evidence is replayed from a
clean checkout, with a newly built V13 simulator and its own source-checked
receipt. Changed code receives new numerical and performance records; old
archived passes are not relabeled as current executions.

A final fairness check reduced FLINT's unnecessary work precision. The
maintained comparator now evaluates extra work bits 4–16, 32 and 64 for each
integral/precision pair, retains every candidate, and selects the fastest
candidate that meets the identical independently checked enclosure contract.
The 180 tuning executions are not charged to FLINT. The chosen cold result is
replayed before measuring repeated calls, and the evidence auditor verifies
both validity and the minimum-count selection. Final headline ratios and
memory tables use this stronger baseline, replacing the earlier fixed
64-bit work margin. Low-precision candidates returning success but missing
the required width remain visible as rejected numerical controls.

### December 12: adversarial integration and arithmetic review

The independent review challenged repeated-call performance and the connection
between calculus and the earlier matrix work. RV32 PC sampling and disassembly
showed that the compiler already emitted `mul`/`mulhu`; multiprecision products
were the main remaining cost. Exact squares now compute their off-diagonal
products once. Sign-known interval products directly round their extrema, and
division no longer forms an intermediate reciprocal. The twelve three-call
processes at 128/512 bits are 1.035–1.205 times faster than revision `ab9e2e8`.
The linked benchmark grows by 872 bytes (0.254%); it uses no new square scratch
allocation. Four-way loop unrolling was tested separately and rejected because
several 128-bit workloads regressed, despite small 512-bit improvements.

The heat-source example now composes installed public APIs: enclosed quadrature,
binary64 load conversion, CSR solve, exact residual and a combined discrete
forward-error bound. Independent analytic antiderivatives and the exact
tridiagonal inverse check grids up to 4,095 unknowns. Native, software RV32 and
actual AXI-RTL runs produce identical output. The 4,095-unknown Gaussian case
reports a forward-error upper bound of 1.2771678853360241e-10.

This exposed a real stopping-condition defect. The certified solver first
required a normwise residual target, even when its promised componentwise
backward error was already adequate. A 127-unknown polynomial load exhausted
508 iterations. The solver now checks its certificate at every original-solve
iterate, and the regression completes in one iteration; an already certified
initial guess completes in zero. Both solver entry points share one PCG core
in `xc_sparse.c`, removing `xc_certified.c`. The ordinary PCG contract and
exact-residual refinement remain available. Checking the certificate costs
work, but it directly implements the requested stopping condition.

The full current evidence is regenerated after these changes: native and
RV32/AXI calculus, all 15,876 hardware integer products, tuned FLINT comparisons,
five complete CPU workloads, installed consumers, the coupled heat pipeline,
and the file-based power/thermal/structural matrix workflow. The latter checks
every CSR row with Python rational arithmetic and includes corrupted-answer
and false-zero controls. Historical matrix timing headlines remain tied to
their original executable revision; current correctness is checked again.
