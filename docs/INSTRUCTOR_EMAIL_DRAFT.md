# Instructor email draft — not sent

Subject: Xcal: 7.20× faster exact binary64 engineering solve on RV32

My RV32 exact binary64 reduction implementation solves the 1,138-unknown SuiteSparse power-system matrix in 356,402,015 CPU cycles, 7.20× faster than the strongest measured exact-value CVFPU/xsum/expansion alternative with identical hardware scalar floating point and all 1,138 solution values bit-identical; both complete CPU configurations meet the same 25 MHz ECP5 target in three placement/routing seeds.

The implementation combines cached readout, exponent-bounded normalization and implicit sign-extension words. The complete exact solver costs 3.01% more cycles than an independently optimized ordinary-FMA streaming version. Expansion-filter alternatives, all factorization/iteration/data-transfer costs, unfavorable results and full physical resources are published. The power-system matrix uses benchmark b=ones; a separate 82,654-unknown thermal problem uses its original RHS on the host.

Reusable target applications include matrix products, vector calculus, improper integrals, explicit-pole Cauchy principal values and sparse PCG. The contribution and established algorithms are attributed separately. The public report includes independent rational oracles, source hashes, ELFs, complete outputs, raw routing archives and reproduction commands.

Source: https://github.com/dots0101/xcal-riscv
Current result: https://github.com/dots0101/xcal-riscv/blob/main/docs/OPTIMIZED_APPLICATIONS.md
Report: https://hackmd.io/@dots0101/SydAbk7lXg

This is a reviewable draft. No email has been sent.
