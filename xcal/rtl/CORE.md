# Clocked RV32IM + Xcal processor

`rv32_xcal_core.sv` is a synthesizable, single-issue **multicycle** processor.
It implements RV32I integer instructions and all eight RV32M multiplication,
division and remainder instructions, plus the six Xcal operations. Its state
register explicitly sequences fetch, decode, execute, memory, writeback, and
long arithmetic operations. Instructions do not overlap, so no forwarding,
scoreboard, branch prediction or speculative writeback is required.

## Datapath and control

```mermaid
flowchart TD
    F["FETCH: PC and instruction memory"] --> D["DECODE: instruction register and 3 register reads"]
    D --> E["EXECUTE: ALU and instruction decode"]
    E --> M["MEMORY: load or store"]
    E --> L["Multiply or iterative divide"]
    E --> X["Xcal request and response"]
    E --> W["WRITEBACK: register, PC and retirement"]
    M --> W
    L --> W
    X --> W
    W --> F
    E --> T["Trap and execution environment"]
    M --> T
    F --> T
```

The register file contains 32 32-bit integer registers. `x0` is forced to zero
and writes to `rd=x0` are suppressed. DECODE captures all sources before
WRITEBACK, including source/destination aliases. Xcal uses an actual third
combinational read port and its captured operand; that hardware appears in the
integrated synthesis count. It is removed when `ENABLE_XCAL=0`.

The base M datapath has **one 33×33 signed multiplier**. Explicit operand
extension represents signed/signed, signed/unsigned and unsigned/unsigned
products in that one datapath. Low and high result selection implements MUL,
MULH, MULHSU and MULHU. Division uses a **32-iteration restoring divider**, with
magnitude conversion and final sign restoration for DIV/REM. Divide by zero
and the signed `INT_MIN/-1` case produce the ISA-specified results.

The Xcal unit has its own **33×32 multiplier** and iterative square-root
hardware. Thus the integrated core contains **two multiplication datapaths**;
there is no claim that one multiplier is shared between both units. Separate
units preserve the measured Xcal execution latency. The base-only and
integrated core synthesis runs expose the resulting resource cost.

## Memory and precise exceptions

One unified 32-bit ready/valid port serializes instruction fetch and data
access. Addresses remain stable under backpressure. Stores use four byte
strobes, and loads select/sign-extend bytes or halfwords in little-endian order.
The core checks alignment before issuing any data transaction. Unsupported
encodings and misaligned targets trap before register writeback. A conditional
branch's target alignment is checked only if the branch is taken. JALR clears
bit zero before checking the remaining alignment bits.

| Cause | Meaning |
|---:|---|
| 0 | Instruction address misaligned |
| 1 | Instruction access fault |
| 2 | Illegal instruction, including rejected Xcal encoding |
| 3 | EBREAK |
| 4 | Load address misaligned |
| 5 | Load access fault |
| 6 | Store address misaligned |
| 7 | Store access fault |
| 11 | ECALL execution-environment request |

An external `mem_fault` response raises the corresponding instruction/load/
store access trap. Faulting loads never write their destination. The memory
adapter must suppress a store when returning a store-access fault; the supplied
adapter does so. Trap cause and value remain stable in TRAPPED. The supplied
execution environment services ECALL write (a7=64) and exit (a7=93), using the
same calling convention as the QEMU comparison programs. Only an ECALL may
resume through `trap_resume`; other exceptions remain trapped for inspection.
This interface is an explicit test execution environment, not a privileged
machine-mode CSR/interrupt/operating-system implementation.

Synchronous reset cancels the current instruction, clears registers and
counters, resets the Xcal unit, and restores PC to `0x10000`. The core is
non-speculative, so there is no younger instruction to flush on a branch.
Xcal's independent flush input is verified by its dedicated protocol tests.

## Actual cycles, not assumed instruction costs

With the supplied zero-wait-state memory adapter, instruction-state lengths
are as follows. Inserted memory stalls add observed clock cycles.

| Instruction class | Cycles |
|---|---:|
| ALU, branch, jump, FENCE | 4 |
| Load/store | 5 |
| MUL/MULH/MULHSU/MULHU | 5 |
| Ordinary DIV/DIVU/REM/REMU | 36 |
| Divide-by-zero or signed division overflow shortcut | 4 |
| Xcal MAC/DIFF/TRAP/UMAC | 7 |
| Xcal SQRT, F=8/16/24/30 | 25 / 29 / 33 / 36 |

The cycle counter increments on every non-reset clock. `instret` increments
only at successful architectural retirement. **ECALL and other trapping
instructions do not retire.** The scalar benchmarks each use two ECALLs, so
an interpreter that counts executed ECALL instructions reports two more than
this architectural `instret` counter. There is no fabricated one-cycle
custom instruction or zero-cost decoder in these measurements.

## Reproduction

After building the benchmark ELFs, execute these commands from the project
root with GCC RISC-V, QEMU, Icarus Verilog and Yosys available:

```sh
python3 tools/test_core.py --selftest
python3 tools/test_core.py --benchmarks
python3 tools/test_core.py --synth
python3 tools/test_core.py build/bench/5_custom.elf --json results/example_core.json
```

The runner loads real ELF32 PT_LOAD segments into a 16 MiB memory testbench,
checks the reset entry address, zero-initializes memory, and captures syscall
output as raw bytes. The stack at `0x00800000` fits that memory. `--trace PATH`
records each retired PC, instruction, destination and value. `--memory-wait 2`
exercises ready/valid stalls. `--disable-xcal` builds a base-only processor;
executing a custom opcode then raises illegal instruction.

The selftest executes all integer ALU and shift forms, all eight M operations,
all branch comparisons, JAL/JALR, zero register, aliases, byte/halfword memory,
and targeted alignment/access/illegal traps. Standard instruction results
match both independent Python integer calculations and QEMU. Custom results
match the independent arbitrary-integer oracle. The same standard program is
run with memory stalls and with Xcal removed.

`results/core_benchmarks.json` contains actual clocked processor comparisons
for all nine benchmark pairs, including output equality. Source hashes bind
those results to the RTL/testbench version. `results/core_synthesis.json`
compares base-only and integrated generic netlists and enumerates multiplier
widths. The synthesis script rejects behavioral divide/modulo/power primitives.
Clock counts and generic cells are the measured quantities; the scripts do not
assign an unmeasured technology frequency, physical area or energy value.

### Cell counting convention

The mapped base core contains **21,086 hardware cells**. The integrated core
contains **33,009 hardware cells**, an increase of **11,923**. Yosys reports
33,010 raw cells for the integrated design because it includes one `$scopeinfo`
hierarchy metadata record; that record is not hardware. The JSON report keeps
`raw_yosys_cells` and `hardware_cells` separately and explicitly subtracts
metadata. Standalone Xcal unit counts contain no `$scopeinfo` records.
