# Xcal implementation

Start with the [project README](../README.md), the [Chinese guide](../docs/CURRENT_GUIDE_ZH_TW.md), or the [English technical report](../docs/REPORT.md). These describe the same current system.

The default library uses software exact reductions. The course build uses RV32IM and the V13 AXI accelerator, with F/D disabled in official rv32emu. The separate clocked CPU/FPU platform measures performance under controlled conditions.

| Directory | Current role |
|---|---|
| `include/`, `src/` | Public C API and numerical implementation |
| `examples/` | Installed clients and external-file solve/verify command |
| `integrations/rv32emu/`, `integrations/mycpu/` | Official emulator integration and current course AXI interface |
| `rtl/xc_acc_v13_unit.sv` | Selected accumulator implementation |
| `tests/`, `tools/` | Independent checks and reconstruction tools |
| `results/calculus/` | Current executable, source and numerical evidence archive |
| `results/review/` | Pinned hardware and earlier matrix experiments |
| `vendor/` | Pinned third-party source and licenses |

From this directory, `make build` builds the library and command, `make test` rebuilds and exercises the host package, and `make verify` audits current evidence plus the historical controls. The full target and hardware recipes are in the [reproduction guide](../docs/REPRODUCE.md).

Earlier arbitrary-precision experiments, other accumulator versions and their results remain available as historical controls; they are not additional dependencies of the default library. The [original packaged README](https://github.com/dots0101/xcal-riscv/blob/1038f018ad8cc86af903e36cc9435561bbd180d0/xcal/README.md) documents those older workflows.
