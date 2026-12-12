# Instructor email draft

Subject: Xcal: certified RV32IM calculus with 94.1% less code/data than FLINT and shared XACC acceleration

Dear Professor Huang,

The integration client for my native RV32IM calculus library uses 94.06% less linked code and initialized data than FLINT 3.6.0 (410,048 versus 6,900,892 bytes), and at 512 bits FLINT needs 4.70 times as many cold-process instructions by geometric mean across 63 fixed public Genz/FLINT problems. Both implementations meet every 128- and 512-bit enclosure contract. Matched whole-library LTO preserves a 94.54% space reduction and a 4.68 cold instruction ratio. Reusing the exact accumulator also reduces complete-CPU cycles by 21.00% for a 1024-bit root and 13.51% for a 512-bit Gaussian integral, with identical output bounds.

Xcal provides function values, derivatives, finite and improper integrals, Cauchy principal values and bracketed roots through one native C API. The arithmetic executes on RV32IM. Its CUSTOM-1 and course-compatible Chisel/AXI backend decomposes large integers into exact 53-bit pieces; scaling them by 2^-1074 aligns the complete product with the accumulator and removes shifted readback. All 17,160 rectangular/square/pattern product tests pass on the actual AXI RTL.

One application connects the whole stack: enclosed heat-source integrals become CSR loads, and a shared solver combines load uncertainty with an exact residual to bound the final temperature error. The installed API runs this pipeline through 4,095 unknowns on host, RV32 software and AXI RTL. The same sparse core completely solves four public power, thermal, structural and circuit systems, up to 150,102 unknowns, on both RV32 backends. Every target starts from zero, constructs its preconditioner and writes a complete solution that agrees bit for bit with the host result.

The English report derives the error bounds and operation counts, publishes every public benchmark result, and explains FLINT's repeated-call advantage. Both implementations use the same RV32 compiler and runner; FLINT receives per-case precision tuning, and cold, repeated, memory and complete-CPU results are reported separately. Source-bound evidence, reproducible commands, GCC/Clang CI and the development log accompany the implementation. AI assistance and upstream work are attributed in the report.

- [Source and quick start](https://github.com/dots0101/xcal-riscv)
- [English report and public comparison](https://github.com/dots0101/xcal-riscv/blob/main/docs/REPORT.md)
- [中文導讀](https://github.com/dots0101/xcal-riscv/blob/main/docs/CURRENT_GUIDE_ZH_TW.md)

May I register Xcal as my final project for the 2026 computer-architecture course? I will prepare the personal presentation and defense around these implementations and experiments.
