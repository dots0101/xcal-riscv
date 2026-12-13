# XACC hardware

The production CPU is [MyCPU T4](../integrations/mycpu/README.md). Its standard
and extended configurations share the same pipeline, memory interfaces and
numerical software. The native execution unit below supplies the additional
CUSTOM-1 operations.

| File | Role |
|---|---|
| `xc_acc_unit.sv` | Exact binary64 reductions and integer multiply/add/carry, sharing one multiplier |
| `xc_acc_axi.sv` | AXI4-Lite register transport for the same execution unit |
| `mycpu_physical_top.sv` | Full-CPU FPGA synthesis boundary with external instruction/data memory |

The [instruction specification](../XACC_SPEC.md) defines encodings, rounding,
exceptions and the 140-word context. The [MyCPU guide](../integrations/mycpu/README.md)
describes issue, retirement, hazards, interrupts, runtime and AXI registers.

From `xcal/`:

```sh
python tools/build_cpu.py --output build/mycpu/final
python tools/test_calculus_hardware.py all --models build/mycpu/final
python tools/measure_cpu_physical.py --models build/mycpu/final --seeds 1,2,3
```

`tools/test_accumulator.py --library PATH --parallel-multiplier` tests the unit
against independent exact arithmetic, including all rounding modes, exponent
extremes, malformed instructions, interrupted requests and context restoration.
Omitting `--parallel-multiplier` tests the smaller serial multiplication option.
The complete CPU tests execute ordinary linked C programs, write their results
and compare both configurations with independent numerical references.
