# Xcal hardware

The selected exact accumulator is `xc_acc_v13_unit.sv`. It accepts binary64
operand bit patterns and accumulates every product bit in a 134-word state.
The [XACC specification](../XACC_SPEC.md) defines the instruction encoding,
rounding, exceptions and context format.

| File | Role |
|---|---|
| `xc_acc_v13_unit.sv` | Parallel-product exact accumulator, cached rounding and registered context read |
| `xc_acc_axi.sv` | AXI4-Lite register interface to the accumulator |
| `rv32_xcal_core.sv` | Selected clocked RV32IM CPU with optional CUSTOM-0, CUSTOM-1 and floating-point paths |
| `xc_fp_unit.sv` | Wrapper for the pinned floating-point implementation |
| `xcal_unit.sv`, `xcal_umac_unit.sv` | Fixed-point/limb CUSTOM-0 units selected by CPU parameters |
| `rv32_physical_top.sv` | Wrapper used for the pinned physical experiment |
| `cpu_sources.json` | Explicit HDL dependency list for the selected CPU |

The calculus extension reuses CUSTOM-1 for complete multiprecision products.
It packs integers into exact binary64 chunks, issues products, then reads
raw accumulator words. The same state also serves exact sparse residuals.
No separate multiprecision hardware block is added.

`tools/build_cpu.py` builds the current source list directly. The
[CPU guide](CORE.md) describes its execution model and measurements; the
[course adapter](../integrations/mycpu/README.md) documents AXI registers.

`tools/test_accumulator.py --library PATH` checks all rounding modes, special
values, context restore, malformed instructions, backpressure and cancellation.
Use `--parallel-multiplier` for the selected parallel datapath; the default
also exercises the serial alternative. `--simulator verilator` uses Verilator
with C++20, and `--simulator iverilog` uses Icarus. On Windows the default is
Verilator. `tools/test_calculus_hardware.py all` checks complete integer
products, the software/hardware crossover and five full CPU programs.

Earlier accumulator variants and physical comparisons remain at their
[measured revision](https://github.com/dots0101/xcal-riscv/tree/b4032e7d2b696028fc30cc491c06be194886ed3d).
The active tree contains the selected implementation and its dependencies.
