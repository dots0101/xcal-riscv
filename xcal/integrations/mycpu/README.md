# MyCPU T4 with XACC

The production CPU is the five-stage MyCPU T4 pipeline from the 2026 course.
The default configuration is `Forward`, with a four-entry fetch queue and
RV32IM, machine-mode traps, Zicsr, Zicntr, Zihpm and Zifencei. Adding XACC
changes its execution unit and operand forwarding; it does not introduce a
second CPU implementation.

`src/main/scala/mycpu/` contains the T4 pipeline and the arithmetic, decode,
CSR and memory-access modules it shares with earlier MyCPU stages.
`src/main/scala/riscv/` contains the required Chisel bootcamp components.
Only T4 is instantiated. `sources.json` records upstream revisions and the
origin of each imported module. MyCPU's MIT license and the bootcamp's
Apache-2.0 license are retained under `licenses/`.

## One software stack, two CPU configurations

```sh
python tools/build_cpu.py
cmake -S . -B build/t4-software -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_PLATFORM=mycpu -DXCAL_BACKEND=software
cmake --build build/t4-software
cmake -S . -B build/t4-xacc -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release \
  -DXCAL_PLATFORM=mycpu -DXCAL_BACKEND=custom1
cmake --build build/t4-xacc
build/mycpu/software/core build/t4-software/xcal.elf integrate 'exp(-x*x)' 0 1 128
build/mycpu/xacc/core build/t4-xacc/xcal.elf integrate 'exp(-x*x)' 0 1 128
```

On Windows the simulators have an `.exe` suffix. The builder uses Java 21,
sbt 1.13.1, Scala 2.13.18, Chisel 7.16.0, firtool 1.160.0, Verilator and a
C++17 compiler. `JAVA`, `SBT_LAUNCH`, `FIRTOOL`, `VERILATOR_ROOT`, `CXX` and
`RISCV_CC` can select installed tools. Every build records source hashes,
generated RTL, compiler commands and the simulator hash.

Both configurations execute the same C API and CLI. The software build uses
RV32IM arithmetic. The `custom1` build additionally uses the XACC unit for
exact binary64 reductions and arbitrary-precision limb products. Software
algorithms, accuracy policies and application inputs are shared.

## Precise execution

XACC executes in MEM, where the instruction is oldest. A command is issued
once; its response completes before a pending interrupt is taken. Branch
flushes discard younger instructions and preserve committed XACC state.
Reset clears that state. Illegal encodings trap without changing it.

The R4 integer multiply/add instruction reads three integer registers.
The third register uses the existing register file's combinational debug
read port, with ID/WB and EX/MEM/WB forwarding and matching dependency stalls.
XACC results follow the late-result hazard rules. With XACC disabled, the
third operand path and execution unit are eliminated during elaboration.

The 140-word context contains the exact accumulator, special-value and
rounding flags, the retained floating operand and integer carry. Interrupt
handlers that use XACC save and restore this context. `tests/mycpu_xacc.c`
interrupts arithmetic at 64 offsets, uses the unit in the handler, restores
it, then checks the continued calculation and illegal-instruction traps.

## Target runtime

`start.S` installs a machine-mode trap handler and calls the ordinary C
`main(argc, argv)`. The target handles ECALL and MRET. `sim.cpp` supplies
64 MiB of memory and console/file devices; evaluation, precision control,
iteration, solving and error certification execute as RISC-V instructions.
File output includes complete Matrix Market solution vectors.

The simulator reports retired instructions, CPU cycles, traps, ECALLs and
counts for each XACC operation. `+memory_wait=N` adds the same latency to
both instruction and data memory. These are clocked RTL cycles. Host elapsed
time measures simulation throughput and is not a processor speed claim.

## AXI transport

`xcal.XaccPeripheral` connects the same `rtl/xc_acc_unit.sv` through the
unmodified course `mycpu.soc.Axi4LiteIO` interface. It is useful when the
unit is attached as a peripheral instead of a native execution unit. The
standalone official rv32emu adapter uses base `0x60000000`; another SoC can
choose a free 64-byte-aligned base and set `XCAL_MMIO_BASE` accordingly.

| Offset | Access | Value |
|---|---|---|
| `0x00` | write | Command: 0 clear, 1 product-add, 2 round, 3 context read, 4 context write, 5 IMAC, 6 IMAC.START |
| `0x04` | read | Busy and previous-command-illegal bits |
| `0x08`, `0x0c` | read/write | Operand A, low/high words |
| `0x10`, `0x14` | read/write | Operand B, low/high words |
| `0x18`, `0x1c` | read | Rounded binary64 result; IMAC returns its low word at `0x18` |
| `0x20` | read | NX, UF, OF, DZ and NV flags |
| `0x24` | read/write | Context index, 0 through 139 |
| `0x28` | read/write | Context data |
| `0x2c` | read/write | Integer addend |

Round commands select RNE, RTZ, RDN, RUP or RMM in bits 6:4. Operand writes
honor byte strobes. Commands require all four strobes; zero strobes do
nothing. Invalid addresses, commands, modes and context indices return
SLVERR. AW and W can arrive independently, and responses remain stable
under backpressure. The C MMIO adapter retains volatile accesses and I/O
fences. Native CUSTOM-1 register operations do not touch memory.
