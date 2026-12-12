# Clocked RV32IM processor

`rv32_xcal_core.sv` is a single-issue multicycle CPU. Fetch, decode, execute,
memory, arithmetic wait and writeback occupy explicit states; instructions
do not overlap. Integer register x0 stays zero, and sources are captured before
destination writeback, including source/destination aliases.

The base M datapath uses a 33×33 signed multiplier with operand extension for
MUL/MULH/MULHSU/MULHU. Division uses a 32-step restoring divider and implements
the RISC-V divide-by-zero and signed-overflow results. A unified ready/valid
memory port serializes instruction and data access; byte strobes and load
extension implement byte, halfword and word transfers. Alignment and access
faults trap before writeback. ECALL services write and exit in the supplied
bare-metal execution environment.

The selected build enables CUSTOM-1 XACC and the pinned floating-point path.
The HDL also retains the CUSTOM-0 fixed-point/limb unit required by its existing
CPU configuration. These are separate datapaths. The multiprecision calculus
ELFs use RV32IM plus CUSTOM-1; their software counterparts use RV32IM alone.
Both execute on the same CPU configuration. See [SPEC.md](../SPEC.md) for
CUSTOM-0 and [XACC_SPEC.md](../XACC_SPEC.md) for CUSTOM-1.

The cycle counter includes fetch, memory, device transfer, arithmetic and
writeback. Retirement increments only when an instruction completes. The
Verilator driver reports both counters and captures raw syscall output.
`+memory_wait=N` controls memory stalls; the published calculus pairs use zero.

From `xcal/`:

```sh
python tools/build_cpu.py
python tools/test_calculus_hardware.py core --core build/cpu/core \
  --core-receipt build/cpu/build.json
python tools/test_calculus_hardware.py dispatch --core build/cpu/core \
  --core-receipt build/cpu/build.json
```

On Windows use `core.exe`. The builder records HDL/C++ hashes and the resulting
simulator hash. `data/reference/cpu_build.json` and `cpu_sources.zip` preserve
the exact sources of the earlier simulator used for the published physical
measurement. Receipt validation compares implementation inputs; reconstruction
needs no chain of source-text substitutions or earlier build directories.

Current numerical measurements compare complete programs and require identical
software/hardware output bytes. The hardware remains the CPU measured at
27,752 LUTs under the 25 MHz placement/routing condition over three seeds.
The original routed reports and logs are included in
`data/reference/cpu_physical.json` and `cpu_physical.zip`. The auditor matches
their source pins to the current HDL and verifies all three raw timing and
utilization reports. Current ELF instruction sections are also checked for
RV32IM, with CUSTOM-1 enabled only in the corresponding hardware programs.
[The reproduction guide](../../docs/REPRODUCE.md) includes the physical recipe.
[The main report](../../docs/REPORT.md) keeps CPU cycles, peripheral
clocks and emulator retired instructions in their respective experiments.
