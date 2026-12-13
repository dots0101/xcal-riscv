# Instructor email draft

Subject: CA2026 project confirmation — Xcal, certified calculus on MyCPU T4

Dear Professor Huang,

I would like to confirm Xcal as my Computer Architecture term project. The implementation, tests, measurement records and English report are available for review. I used OpenAI Codex for implementation, experiments and documentation, as described in the development log.

My main result is a comparison on a simulated 1 MiB MyCPU T4 without floating-point hardware. At 512-bit relative accuracy, Xcal parsed the integrands on target and used fewer cycles in 30 of 54 one-dimensional Genz configurations than a dedicated MPFR/GMP program I built. The geometric mean of MPFR cycles divided by Xcal cycles was 1.25, after giving MPFR the fastest valid choice of eight working precisions per input. MPFR led at 128 bits and used a smaller image.

I also implemented XACC, an optional instruction extension sharing a multiplier between multiprecision arithmetic and exact dot products. For a 1,024-bit Gaussian integral, changing the algorithm gave 13.49× on standard T4. XACC then gave another 1.23× with the same algorithm. The report includes the FPGA resource costs and cases where FLINT wins.

Would this scope and comparison meet your expectations for the project?

Report and measurements
https://github.com/dots0101/xcal-riscv/blob/main/docs/REPORT.md

Source and reproduction
https://github.com/dots0101/xcal-riscv/tree/main/xcal/study

Best regards,
[Name and student ID]
