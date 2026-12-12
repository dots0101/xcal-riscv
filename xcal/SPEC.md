# Xcal CUSTOM-0 fixed-point and limb instructions

This document specifies the stateless CUSTOM-0 unit retained by the RV32 CPU.
The current calculus library uses the [CUSTOM-1 exact accumulator](XACC_SPEC.md)
for multiprecision products; its numerical API and software stack are described
in the [project report](../docs/REPORT.md). CUSTOM-0 provides the fixed-point
and unsigned-limb operations below for callers that select this CPU feature.

## Encoding

All instructions are 32-bit R4 format in CUSTOM-0 (opcode 0x0b):

| bits | meaning |
|---|---|
| 31:27 | rs3 |
| 26:25 | format |
| 24:20 | rs2 |
| 19:15 | rs1 |
| 14:12 | operation |
| 11:7 | rd |
| 6:0 | 0x0b |

Format 0,1,2,3 selects F=8,16,24,30 fractional bits respectively. Arithmetic
operands are signed 32-bit two's complement integers representing A/2^F.
The sqrt input is unsigned 32-bit, representing A/2^F. Result of sqrt is
unsigned and always fits a positive signed 32-bit integer for these formats.

Let RN(z/2^s) be exact rounding to nearest integer, ties to even. Let SAT clamp
to [-2147483648,2147483647]. All intermediate operations below are mathematical
integer operations with no intermediate rounding, saturation, or wrapping.

| operation | mnemonic | exact raw integer result |
|---|---|---|
| 0 | xmac.qF rd,rs1,rs2,rs3 | SAT(RN((A*B+C*2^F)/2^F)) |
| 1 | xdiff.qF rd,rs1,rs2,rs3 | SAT(RN(((A-B)*C)/2^F)) |
| 2 | xtrap.qF rd,rs1,rs2,rs3 | SAT(RN(((A+B)*C)/2^(F+1))) |
| 3 | xsqrt.uqF rd,rs1 | floor(sqrt(U(A)*2^F)) |
| 4 | xumac.lo rd,rs1,rs2,rs3 | low32(U(A)*U(B)+U(C)); format=0 |
| 5 | xumac.hi rd,rs1,rs2,rs3 | high32(U(A)*U(B)+U(C)); format=0 |

Operations 6..7 are illegal. Operations 4 and 5 treat all inputs as unsigned
integer limbs and require format=0; other format encodings are illegal.
The sum is at most 2^64-2^32 and never overflows 64 bits. Each operation is
independent; there is no implicit accumulator or paired instruction state.
For sqrt, rs2 and rs3 register indices must both
be zero; otherwise the encoding is illegal. All four format codes are valid
for operations 0 through 3.
rd=x0 discards the result. Sources are read before any destination write,
including aliases. There are no architectural flags, CSRs, memory accesses,
hidden accumulator, or global rounding mode. CPU integration must raise an
illegal-instruction trap for rejected encodings and must prevent writeback of
killed instructions. Other CUSTOM-0 extensions must be arbitrated explicitly.

## Numerical use

- MAC supports polynomial evaluation, forward-mode automatic differentiation,
  antiderivative evaluation, weighted quadrature and general updates.
- DIFF computes a finite difference multiplied by a supplied inverse spacing.
  For centered differences use C representing 1/(2h), A=f(x+h), B=f(x-h).
- TRAP computes one trapezoidal area; C is the signed interval length. Reversed
  intervals are supported. Function evaluation and interval selection stay in
  software. Summation precision remains an algorithm-level concern.
- SQRT computes nonnegative square roots over the entire representable unsigned
  input domain. Software checks the domain before passing a signed real input.
- UMAC low/high supports arbitrary-precision mantissa multiplication and carry
  propagation. A pair replaces multiply-low, multiply-high, add, carry-test and
  carry-add. Both products are actually executed and their hardware costs count.
  These primitives accelerate elementary functions, quadrature and root finding
  implemented over multiword mantissas.

## RTL execution unit interface

module xcal_unit(input clk, input reset, input flush,
  input req_valid, output req_ready,
  input [31:0] req_insn, req_a, req_b, req_c,
  output resp_valid, input resp_ready,
  output [31:0] resp_result, output resp_illegal);

Synchronous active-high reset and flush cancel pending requests and responses.
A request transfers at a rising edge when req_valid && req_ready. A response
transfers at a rising edge when resp_valid && resp_ready. While backpressured,
the response payload remains stable. One outstanding operation, no speculative
architectural state. req_insn contains the complete encoded instruction.
The core supplies three source values (a third register-file read port or an
explicit extra read cycle), routes rd, and honors stalls and flushes.

Arithmetic uses a shared signed 33x32 multiplier, pre-add/subtract for DIFF/TRAP,
and widened accumulation/rounding/saturation. At least 65 signed bits cover all
intermediates. SQRT uses digit-pair restoring arithmetic on the radicand, with
20/24/28/31 iterations for F=8/16/24/30. No divide, floating arithmetic, or
testbench-only arithmetic is permitted inside the synthesizable sqrt unit.

## Required verification

Independent Python arbitrary-integer oracle; portable C implementation;
actual GNU-assembled RV32IM/custom ELF instruction execution; synthesizable
RTL unit tested for all formats, extremes, random operands, alias rules,
illegal encodings, backpressure, and cancellation. Include both division-based
Newton and division-free software square-root baselines. Performance reports
must separate retired instruction counts, defined model cycles, RTL latency,
and technology-mapped wall-clock timing. Never relabel one as another.
