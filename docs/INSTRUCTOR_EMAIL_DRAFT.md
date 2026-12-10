# Instructor email draft — not sent

Subject: Xcal: measured exact binary64 reduction on RV32, compared with CVFPU+xsum

I implemented a full-range exact binary64 dot-product accelerator in a clocked RV32IM core; a complete 127-unknown variable-conductivity heat solve takes 298,006,900 cycles versus 423,218,095 for a pinned CVFPU FMA plus guarded TwoProduct/xsum implementation (1.42× fewer cycles), with independent numerical checks.

The public source, numeric contract, benchmark code, raw receipts and English report are at https://github.com/dots0101/xcal-riscv . The reusable target APIs include matrix products, vector/matrix-valued quadrature, improper integrals, finite simple-pole Cauchy principal values, forward AD and CSR PCG. Three heat meshes show the expected second-order discretization convergence.

The same Slang/Yosys/ABC flow gives 55,155 generic hardware cells for the legacy core plus XACC and 56,419 for the corresponding CVFPU configuration. Plain FMA is slightly faster when exact accumulation is unnecessary; its cancellation failure remains in the report. These are simulation/generic-synthesis results, not physical timing, energy or a demonstrated global SOTA claim.

The next bounded research question is whether exact-dot cost/accuracy advantages survive matched-throughput physical mapping and integration with the designated course MyCPU. The current report explicitly lists these incomplete gates and the additional reproducible-dot competitors still to evaluate.

Report: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_REPORT.md
Results: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_RESULTS.md

This is a reviewable draft only. No email has been sent, and no instructor response or acceptance is implied.
