# Instructor email draft — not sent

Subject: Xcal: measured exact binary64 reduction on RV32, compared with CVFPU+xsum

My full-range exact binary64 dot-product accelerator reduces a complete RV32IM heat solve from 423,218,095 to 298,006,900 cycles versus guarded CVFPU-TwoProduct/xsum (29.6% fewer cycles), while both complete CPU configurations meet the same routed ECP5 25 MHz internal-clock target.

The public source, numeric contract, benchmark code, raw receipts and English report are at https://github.com/dots0101/xcal-riscv . The reusable target APIs include matrix products, vector/matrix-valued quadrature, improper integrals, finite simple-pole Cauchy principal values, forward AD and CSR PCG. Three heat meshes show the expected second-order discretization convergence.

Both complete CPU configurations meet a 25 MHz internal-clock target after ECP5 placement/routing in three seeds. XACC uses 11,902 LUT resources and 12 DSP blocks, versus CVFPU's 12,976 and 17; XACC uses more flip-flops and distributed RAM. Plain FMA is slightly faster when exact accumulation is unnecessary. External-memory timing and board power are not measured.

A public parallel exact-dot RTL implementation is also tested with the same ELFs; its cycle-count wins and signaling-NaN flag differences are retained. A standard AXI4-Lite peripheral runs all eight applications with custom decoders disabled on the Xcal RV32IM platform. Its Chisel wrapper compiles against the unmodified 2026 MyCPU public bundle and passes the bus/numerical tests after firtool generates Verilog. That peripheral compatibility test is distinct from executing a completed course CPU.

Report: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_REPORT.md
Results: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_RESULTS.md
Hardware/integration: https://github.com/dots0101/xcal-riscv/blob/main/docs/HARDWARE_INTEGRATION.md

This is a reviewable draft only. No email has been sent, and no instructor response or acceptance is implied.
