# XACC: exact binary64 reduction on RV32

XACC is an optional CUSTOM-1 extension to this repository's RV32IM CPU. It
does not implement the standard RISC-V F or D extension. Floating-point
arguments are IEEE binary64 bit patterns passed in pairs of integer registers.
Transcendental functions, scalar arithmetic outside reductions, and division
continue to execute target-side software. No Python callback or host math
service participates in an RV32 run.

## Numerical contract

The state represents an integer times 2^-2148. It contains 134 little-endian
32-bit words in two's complement, plus a product count, special-value summary,
readout flags, and the two words of operand A. All finite binary64 inputs,
including subnormals, are accepted. Every finite product is accumulated
without rounding or intermediate saturation, up to UINT32_MAX products.
Only conversion to binary64 on readout rounds. A further product after the
count limit marks the state invalid instead of wrapping the count.

Rounding modes are RNE=0, RTZ=1, RDN=2, RUP=3, RMM=4. Readout flags use
NX=1, UF=2, OF=4, DZ=8, NV=16; tininess is detected after rounding. DZ cannot
arise from a product/sum. Flags describe the latest readout, not a standard
accrued `fflags` CSR. Reserved modes are illegal. NaNs are canonicalized to
0x7ff8000000000000. Signaling NaNs, zero times infinity, opposite infinities,
and count exhaustion set invalid. A quiet NaN alone does not set invalid.

An empty reduction returns +0. Uniformly negative zero products return -0;
uniformly positive zero products return +0. Exact cancellation of nonzero
products, or mixed-sign zero products, returns -0 under RDN and +0 otherwise.

## Instruction interface

All instructions use opcode 0x2b and the R-type register fields. `rd` receives
a 32-bit response; writes to x0 are discarded by the CPU. Sources are read
before destination writeback, so register aliasing is permitted.

| funct3 | Operation | Sources | funct7 | Response |
|---|---|---|---|---|
| 0 | Clear context | rs1=rs2=x0 | 0 | 0 |
| 1 | Load operand A | rs1=low word, rs2=high word | 0 | 0 |
| 2 | Accumulate A×B | rs1=B low, rs2=B high | 0 | 0 |
| 3 | Round, read low word | rs1=rs2=x0 | rounding mode | low word |
| 4 | Round, read high word | rs1=rs2=x0 | rounding mode | high word |
| 5 | Read state word | rs1=index, rs2=x0 | 0 | state word |
| 6 | Write state word | rs1=index, rs2=value | 0 | 0 |
| 7 | Reserved | — | — | illegal |

State indexes 0–133 are accumulator digits, 134 count, 135 special summary,
136 flags, 137 A low, 138 A high. Out-of-range indexes and nonzero reserved
fields are illegal and leave context unchanged. Raw state writes exist for
context restoration; arbitrary fabricated states are not promised to
represent a valid sequence of floating-point products.

Special-summary bits are NaN=0, invalid=1, +infinity=2, -infinity=3,
+zero product=4, -zero product=5, and a finite nonzero product=6.

## Hardware implementation and state lifetime

The selected datapath forms the complete 106-bit product with a parallel
53×53 multiplier. `SERIAL_MUL=1` reuses a 27×27 multiplier over four phases
for the area/latency alternative. A 32-bit digit datapath updates the
accumulator and propagates carries/borrows as necessary. The readout scans
the digits and retains a 96-bit window plus sticky information; it does not
use a 4288-bit barrel shifter or adder.

Clear uses validity bits instead of resetting every stored digit. Debug
readout and arithmetic share the digit-memory read path. Response data and
illegal status remain stable until accepted. Reset or flush cancels an
outstanding transaction and clears the complete context.

`xc_dot64` uses these instructions when compiled with `XCAL_DOT_NATIVE=1`
for RISC-V. It clobbers the extension context. `xc_acc_hw_save` and
`xc_acc_hw_restore` transfer all 139 state words. The current CPU is a
single-context bare-metal core; it has no interrupting OS scheduler. An OS
port must save/restore or serialize this state. No context-switch speedup is
claimed. Application benchmarks include clear, operand transfer, readout and
stores, but contain no context switch.

## Numerical interfaces and integer reuse

`xc_acc.h` exposes exact strided sums and dot products. Dense GEMV/GEMM and
CSR row reductions use a complete exact dot before rounding. The vector and
sparse PCG APIs share the same iteration engine and exact row implementation.
The adaptive residual verifier can first prove a requested bound with ordinary
FMA error analysis and invoke exact reduction only when needed.

Binary64 vector quadrature uses shared nodes and per-component stopping
criteria. Its callbacks execute before weighted reduction, permitting nested
hardware use. Tanh-sinh reduces blocks of 64 values, rounds each block, then
exactly sums those rounded blocks. Its convergence estimates are exposed by
the binary64 API. Certified calculus instead uses the separate enclosure API,
which adds proved quadrature, endpoint and tail bounds to directed arithmetic.

`src/reduction/xc_mp_acc.c` uses the same XACC state for full integer products.
Scaling each operand by 2^-1074 aligns the integer product with accumulator
bit zero. Inputs up to 65 32-bit words fit the finite binary64 encoding range;
larger products retain the software/NTT path. Aliased squares share symmetric
cross-products, and zero chunks are removed before issuing device operations.
The [report](../docs/REPORT.md) derives the bounds and measured crossover.

## Verification

`tests/test_acc.py` compares software state transitions with an independent
Python Fraction oracle in all five rounding modes. `tools/test_accumulator.py`
drives the selected HDL handshake, including reset/flush, response delays,
context restoration and malformed instructions; a corrupted expected value
must fail. `tools/test_calculus_hardware.py` checks 17,160 rectangular/square
products through actual AXI RTL and complete programs on the clocked CPU.
The [reproduction guide](../docs/REPRODUCE.md) supplies commands and tool pins.
