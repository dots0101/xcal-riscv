# Instructor email draft — not sent

Subject: Xcal: compact certified calculus on RV32IM with measured XACC acceleration

Dear Professor Huang,

My native RV32IM calculus library uses 343,736 bytes of linked code and initialized data. On six tested 512-bit certified integrals, a native FLINT 3.6.0 integration port needs 1.24–16.10 times as many cold-process instructions and occupies 6,892,636 bytes. Both programs run on the same official rv32emu and meet the same absolute and relative enclosure targets. The report also retains FLINT's repeated-call wins and the two 128-bit cold cases where it is faster.

The library evaluates expressions, computes derivatives, finite and improper integrals, finite and infinite Cauchy principal values, and bracketed roots. It returns checked lower and upper bounds through one C API and one CLI. Python and FLINT are independent development references; all target numerical work executes on RISC-V.

I extended the existing exact-accumulator integration to compute complete multiprecision integer products by decomposing operands into exactly representable 53-bit pieces. This reuses the same CUSTOM-1 and Chisel/AXI hardware. All 15,876 tested operand-size/pattern combinations match independent integer multiplication. Complete clocked-CPU tests additionally compare software and hardware results byte for byte; their CPU cycles are reported separately from emulator instruction counts.

The report includes source and executable hashes, complete outputs, strong competitors, cold/warm and memory measurements, mathematical error contracts, failure cases, and reproduction commands. It separates the established numerical methods from my implementation and integration changes, and discloses AI assistance. The earlier power-system and thermal experiments remain available at their measured revision.

The calculus and sparse-solver paths also form one checked application: enclosed heat-source integrals become matrix loads, and the final temperature certificate includes integration, binary64 conversion and solve error. The same public API runs 4,095 unknowns on both RV32 software and actual AXI RTL; a smaller version is also checked on the complete clocked CPU. This integration exposed and fixed a solver stopping-condition defect, and both solver entry points now share one PCG implementation.

Source and report:

- https://github.com/dots0101/xcal-riscv/tree/review/independent-20261211
- https://github.com/dots0101/xcal-riscv/blob/review/independent-20261211/docs/REPORT.md
- https://github.com/dots0101/xcal-riscv/blob/review/independent-20261211/docs/CURRENT_GUIDE_ZH_TW.md

I would like to confirm the project scope and the comparative evidence expected for the final presentation and defense.

This is an unsent draft. It does not claim that the required personal presentation or defense recordings have already been made.
