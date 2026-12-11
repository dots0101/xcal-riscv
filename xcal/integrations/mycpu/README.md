> The current RV32IM/V13 execution path uses this course interface with official rv32emu, with F/D disabled. See the [unified report](../../../docs/REPORT.md). This document preserves the original peripheral wiring and integration details.

# XACC peripheral for the 2026 MyCPU AXI interface

This project compiles a Chisel wrapper against the **unmodified public**
`mycpu.soc.Axi4LiteIO` bundle from `sysprog21/ca2026-mycpu` at
`cac8a96ce4a35c8754f85b6d3858fe428bfb78c3`. It embeds the tested SystemVerilog
XACC AXI4-Lite slave. Scala 2.13.18, Chisel 7.16.0, sbt 1.13.1 and firtool
1.160.0 are pinned. Both the raw slave and the Chisel-generated circuit are
tested with independently delayed AXI channels and an exact rational oracle.

## Use in a completed SoC

Instantiate `new xcal.XaccPeripheral(base)` and connect its `io` to a slave
port of the SoC's existing AXI interconnect. Use a free, 64-byte-aligned base
address; the standalone Xcal platform uses `0x60000000`. Reserve a page in
the address decoder, and configure `XCAL_MMIO_BASE` in the C driver to match.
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

`include/xc_acc_mmio.h` and `src/xc_acc_mmio.c` provide the C access layer and
`xc_dot64_mmio`. The driver uses volatile accesses and a RISC-V I/O fence.
The platform must map the region as device memory and propagate AXI errors.
One dot consumes the peripheral context; applications must serialize access
or use the context registers around interrupts/other users. No OS scheduler
is assumed in the supplied standalone platform.

## Reproduce the actual Chisel-to-RTL test

From `xcal`, with Java 21, sbt, firtool 1.160.0, Verilator and a C++ compiler:

```sh
python tools/test_mycpu_peripheral.py
```

Alternatively set `JAVA`, `SBT_LAUNCH` and `FIRTOOL` to executable/launcher
paths. Optional `SBT_GLOBAL`, `SBT_BOOT`, `SBT_IVY`, `SBT_REPOSITORIES` and
`COURSIER_CACHE` keep dependency caches inside a workspace. `VERILATOR_ROOT`
must identify Verilator's share directory for the native C++ build.

The test elaborates Chisel, invokes firtool, compiles the **generated** RTL,
runs 8,635 bus transactions and 1,005 numeric rounding checks, then rejects a
deliberately wrong expected value. It saves source hashes and the generated
FIRRTL/Verilog archive in `results/axi`.

## End-to-end application evidence

`rtl/rv32_xcal_mmio.sv` is a separate Xcal platform. It disables all custom
opcode decoders and connects the existing Xcal RV32IM core to this peripheral.
`python tools/test_mmio_apps.py` runs eight complete numerical applications
through ordinary loads/stores and checks their output bytes against the
software-exact versions. It also exercises instruction/data-memory stalls.
Run `build_math.py --target rv32`, `build_refine.py` and the software-exact
application validation first, as described in the main reproduction guide.

The standalone Xcal CPU execution and the course-bundle Chisel test establish
two distinct facts: working applications over AXI, and a compatible generated
peripheral. They do not imply that a student's completed course CPU has run
the applications. This directory contains no graded core/bridge/crossbar
solutions or student-specific parameters. Upstream files retain their license.
