# Instructor email draft

Subject: Xcal on MyCPU T4: 4.01× over matched exact software, with 85.38% less logic than parallel hardware

Dear Professor Huang,

On a complete public 1,138-unknown power-network solve, my MyCPU T4 extension
is 4.01× faster than the strongest tested xsum/TwoProduct software adaptation,
and 3.53× faster than Xcal's own software, with identical complete outputs. Against a public
parallel exact accumulator installed in the same T4, the complete CPU uses
85.38% fewer ECP5 logic cells for 1.74% more solve cycles. The extended T4
uses 12,494 logic cells and routes above 25 MHz in three seeds; the parallel
configuration requires 85,453 and exceeds the selected ECP5's capacity.

Xcal provides enclosed expression evaluation, derivatives, finite and improper
integrals, Cauchy principal values and bracketed roots through one C library.
Its XACC unit shares a 53×53 multiplier between full-range exact binary64
reductions and arbitrary-precision integer products. The implementation
extends the course T4 pipeline, including operand forwarding, stalls,
interrupts and context preservation. Software optimizations and the additional
hardware benefit are measured separately on that same CPU.

The complete applications also solve four public power, thermal, structural
and circuit systems, up to 150,102 unknowns, on official rv32emu with the actual
Chisel/AXI unit. Preconditioning, iteration, refinement and certification all
execute on RISC-V. Every solution component is retained and every matrix row
is independently checked with exact rational arithmetic. A heat-source example
connects enclosed integrals to sparse loads and a final discrete error bound.

The public evaluation includes fixed Genz/FLINT cases, compiled analytic FLINT
competitors, all 57 Burkardt TEST_INT problems, QUADPACK examples and 154
original TOMS748 root instances. Exact-software comparisons include public
xsum with error-free products and four expansion choices. The English report
derives the arithmetic and architectural mechanisms, credits prior work and
publishes complete results, source-bound evidence and reproduction commands.

- [Source and quick start](https://github.com/dots0101/xcal-riscv)
- [English report](https://github.com/dots0101/xcal-riscv/blob/main/docs/REPORT.md)
- [Public comparison](https://github.com/dots0101/xcal-riscv/blob/main/docs/PUBLIC_BENCHMARK.md)
- [中文導讀](https://github.com/dots0101/xcal-riscv/blob/main/docs/CURRENT_GUIDE_ZH_TW.md)

May I register Xcal as my final project for the 2026 computer-architecture
course? I will prepare the personal presentation and defense around these
implementations and experiments.
