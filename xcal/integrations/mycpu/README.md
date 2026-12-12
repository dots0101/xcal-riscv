# XACC peripheral for the 2026 MyCPU AXI interface

This project compiles a Chisel wrapper against the **unmodified public**
`mycpu.soc.Axi4LiteIO` bundle from `sysprog21/ca2026-mycpu` at
`cac8a96ce4a35c8754f85b6d3858fe428bfb78c3`. It embeds the tested SystemVerilog
XACC AXI4-Lite slave. Scala 2.13.18, Chisel 7.16.0, sbt 1.13.1 and firtool
1.160.0 are pinned. The selected V13 accumulator is embedded as a black box. The builder records
the generated RTL and links it to the official rv32emu process.

## Use in a completed SoC

Instantiate `new xcal.XaccPeripheral(base)` and connect its `io` to a slave
port of the SoC's existing AXI interconnect. Use a free, 64-byte-aligned base
address; the standalone Xcal platform uses `0x60000000`. Reserve a page in
the address decoder, and compile the library with `XCAL_MMIO_BASE` set to
match. Both binary64 reduction and multiprecision products use this address.
The supplied standalone rv32emu adapter maps the default address; relocating
the peripheral in another SoC also requires that SoC's matching address map.
The course bundle does not carry AWPROT/ARPROT, and this device does not require
them. It accepts separate AW and W handshakes in either order. The write
response for a command occurs only when that command completes.

The peripheral exposes these 32-bit registers:

| Byte offset | Access | Meaning |
|---:|---|---|
| `0x00` | write | Command: 0 clear, 1 exact product-add, 2 round, 3 context read, 4 context write |
| `0x04` | read | bit 0 busy; bit 1 previous command illegal |
| `0x08`, `0x0c` | read/write | Operand A, low/high words |
| `0x10`, `0x14` | read/write | Operand B, low/high words |
| `0x18`, `0x1c` | read | Rounded result, low/high words |
| `0x20` | read | RISC-V-style NX, UF, OF, DZ (always zero), NV flags |
| `0x24` | read/write | Context index, 0 through 138 |
| `0x28` | read/write | Context data |

For rounding commands, bits 6:4 select RNE=0, RTZ=1, RDN=2, RUP=3 or RMM=4.
Operand and context writes honor byte strobes. A nonempty command write needs
all four byte strobes. Zero-strobe writes are no-ops. Invalid addresses,
commands, rounding modes and context indices receive AXI SLVERR. Responses
remain stable under backpressure. Synchronous reset cancels transactions and
clears the accumulator.

`include/xc_acc_mmio.h` and `src/reduction/xc_acc_mmio.c` provide the C access layer and
`xc_dot64_mmio`. The driver uses volatile accesses and a RISC-V I/O fence.
The platform must map the region as device memory and propagate AXI errors.
One dot consumes the peripheral context; applications must serialize access
or use the context registers around interrupts/other users. No OS scheduler
is assumed in the supplied standalone platform.

## Build and run

From `xcal/`, use Java 21, sbt, firtool 1.160.0, Verilator and a C++ compiler:

```sh
export XCAL_ECOSYSTEM_RESULTS="$PWD/results/replay"
python tools/reproduce_ecosystem.py --rv32emu /path/to/dedicated-rv32emu
```

The recipe pins and checks upstream sources, elaborates the course bundle,
builds the actual generated RTL, and connects MMIO accesses from official
rv32emu to its AXI signals. The default RV32IM configuration disables F/D.
`JAVA`, `SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT`, `ECOSYSTEM_CC` and
`ECOSYSTEM_CXX` identify installed tools. Full setup and standalone commands
are in the [reproduction guide](../../../docs/REPRODUCE.md).

`tools/test_ecosystem.py` links eight applications against the same CMake-built
MMIO archive used by the calculus CLI. It checks their output bytes over 14
runs, including bus delays. `tools/test_file_workflow.py` exercises external
matrix files and all-row residual certificates. Current receipts are written
to `results/replay/`; the final calculus archive includes their complete inputs
and outputs.

The adapter connects to a course-compatible AXI interface. A student's full
MyCPU SoC can instantiate it through the interconnect described above; the
published full-CPU timing experiment uses the separately identified Xcal CPU.
Upstream bundle files retain their licenses and revision pins.
