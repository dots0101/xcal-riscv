# Independent-review evidence

Read the unified [report](../../../docs/REPORT.md) or [Chinese guide](../../../docs/CURRENT_GUIDE_ZH_TW.md) first. This directory contains evidence, not extra steps that an ordinary library user must assemble.

From `xcal/`, `python tools/check_review.py` audits these records and the three historical control suites without running archived executables. It recomputes full residuals with rational arithmetic and binds outputs, ELF files, execution counters and source versions.

| Records | What they establish |
|---|---|
| `selection.json`, `v13/`, `v13_unit/` | Selected hardware, all complete application outputs, both multiplier paths, negative controls and all three physical seeds |
| `rv32im_v13/` | Default course-compatible library and file workflow; official rv32emu has F/D disabled; numerical work executes as RV32IM plus actual Chisel/AXI RTL; `physical` measures that generated peripheral boundary |
| `ecosystem/` | Earlier RV32IMFD replay showing the redundant verification removal; its instruction counts are not compared as if its ISA were RV32IM |
| `test`, `solve`, `residual_*` | Current zero-aware exact software comparators, with complete output and execution logs |
| `cancellation_fix/` | Correct predecessor comparators with the original conservative range guard; only completed whole workloads are eligible for ranking |
| `zero_skip/` | Rejected intermediate zero-skipping approach; its normal-case overhead motivated the simpler selected range guard |
| `before_fix_sources`, `competitors_before` | The published cancellation bug and its failing controls; these are explicitly not current implementations |
| `v6/`, `v7/`, `v8/`, `v9/`, `v10/`, `v11/`, `v12/`, `v6_wide_masks/` | Alternative hardware and rejected physical results; none is a hidden dependency of V13 |
| `rv32im_v10/` | Faster four-bank alternative rebuilt from clean Git: course applications, complete power solve, three-domain verification, API contracts and all three peripheral physical seeds; no full thermal AXI run is claimed for this alternative |
| `rv32im/`, `rv32im_v12/` | V8/V12 course controls, including complete solves and all peripheral routing seeds; their timing failures are preserved |
| `rv32im_v5/` | Completed short course tests before V8 selection; superseded long runs were stopped and have no claimed result |
| `clean_host`, `clean_course/`, `rv32im_v10/replay`, `rv32im_v13/replay` | Fresh Git project checkouts; V8 used a newly cloned upstream; V10 and V13 reused that clean pinned upstream; installed consumers, pure RV32IM applications, file workflows and API contracts |
| `blas_accuracy` | Four externally published 2026 matrix families through public GEMM: complete host/RV32IM/AXI outputs, exact rational checks and an ordinary-FMA accuracy control |
| `sources`, `relinked`, `native_inputs` | Exact source versions and compile-only verification that all 29 rebuilt comparator and seven native ELF load segments match those that produced the measured logs |

A JSON record and its ZIP archive form a pair. The checker verifies archive and member hashes. Evolving build/test drivers retain their measured versions; numerical implementation and selected RTL must still match the current source. A public-header documentation edit is allowed only when every byte outside C comments remains identical; quoted literals and declarations are still compared, and line-spliced or line-number-dependent headers are excluded. Re-linking also rebuilds target math from pinned vendored source. Non-loaded GCC temporary symbol names may differ; every loaded byte, entry point and segment property must match. The source ZIP includes generated numerical inputs, so the audit does not depend on a leftover working directory.

CPU cycles from the matched RTL, guest instruction counts from official rv32emu, peripheral clocks, and host seconds measure different things. They must not be added together or substituted for one another. Failed physical seeds and interrupted experiments are identified explicitly.
