# Instructor email draft — not sent

Subject: Xcal: exact binary64 engineering computation on RISC-V, with complete application and hardware comparisons

<!-- EMAIL_RESULT_BEGIN -->

My RISC-V exact binary64 implementation completes a 1,138-variable engineering solve in 350,377,775 CPU cycles, 7.29× faster than the fastest measured exact-software alternative with identical scalar floating-point hardware and every solution value bit-identical. Compared with optimized ordinary FMA, it costs 1.27% more cycles and 4,523 additional full-CPU LUTs; all three physical seeds pass 25 MHz.

The reusable file interface also completes an 82,654-variable original-RHS thermal FEM solve as standard RV32IM through the current official rv32emu and actual Chisel/AXI RTL. One refinement reduces its certified componentwise backward-error bound to 3.40774e-09, below 1e-8. Three engineering domains, ordinary-FMA controls, multiple exact-software alternatives, unfavorable comparator results and three physical seeds are included.

<!-- EMAIL_RESULT_END -->

The implementation combines cached readout, exponent-bounded scans, a fused
parallel-multiplier stage and established implicit sign-extension state with a usable C library and external-file solve/verify
interface. The verifier computes conservative componentwise backward-error
bounds, and the solver applies exact-residual iterative refinement when an
initial answer misses that bound. Established numerical methods and upstream
hardware/software are explicitly attributed.

The complete library executes standard RV32IM instructions, with F/D disabled, in the pinned,
unmodified current official rv32emu, using actual Chisel/AXI accumulator RTL
and the 2026 MyCPU interface. A separate matched clocked CPU/scalar-FPU platform
provides the performance figures; the report keeps those measurement layers
distinct. Full output vectors, independent rational checks, failure controls,
source versions and reproduction commands are public.

Source: https://github.com/dots0101/xcal-riscv/tree/review/independent-20261211

Report: https://github.com/dots0101/xcal-riscv/blob/review/independent-20261211/docs/REPORT.md

Chinese explanation: https://github.com/dots0101/xcal-riscv/blob/review/independent-20261211/docs/CURRENT_GUIDE_ZH_TW.md

This is a reviewable draft. No email has been sent.
