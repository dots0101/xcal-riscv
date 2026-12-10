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
