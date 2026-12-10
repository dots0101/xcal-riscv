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

The default datapath reuses one 27×27 multiplier over four cycles to form the
full 106-bit product. A parameter selects one 53×53 multiplier for the
controlled area/latency comparison. A 32-bit digit datapath updates the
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

## Reusable numerical interfaces

`xc_acc.h` exposes exact strided dot products and sums. `xc_vector.h` adds
strided dense matrix multiplication, matrix-vector multiplication, automatic
directional derivatives and Jacobians, divergence/curl, vector/matrix-valued
quadrature, improper integrals, explicit regularized Cauchy principal values,
endpoint-aware tanh-sinh, and a CSR Jacobi-PCG solver.

Vector quadrature evaluates all components at shared points, tests every
component tolerance, and uses the selected reduction backend for weighted
sums. Tanh-sinh computes callback values before reducing blocks, so a
callback may itself use the hardware without destroying a live outer
reduction. CSR row sums use blocks of 32 products; tanh-sinh uses blocks of
64. Their block results are rounded before a software exact sum combines
them. Those complete algorithms are not described as a single exact dot over
all nodes/nonzeros. Dense GEMM/GEMV dot products do have that contract.

The quadrature error values are numerical estimates, not certified interval
enclosures. Singularities/poles must be supplied explicitly. Ordinary
whole-line integration checks both tails independently; symmetric
cancellation is not accepted as ordinary convergence. The API reports a
failure when its budget, domain, or estimated precision is inadequate.
Automatic symbolic antiderivatives, arbitrary singularity discovery,
Hessians, complex arithmetic, and general nonsymmetric linear solvers are
outside these new APIs.

## Verification and comparison

The independent exact oracle uses Python rational arithmetic. The HDL tests
drive the external handshake, including reset/flush, delayed responses,
context restoration, invalid encodings, and deliberately corrupted expected
data. Numerical references use analytical identities, 90-digit mpmath,
SciPy/QUADPACK, and a sparse direct solver. The RV32 interpreter executes the
actual instructions; CPU-cycle results come separately from clocked RTL.

`XCAL_BENCH_REDUCTION` is strictly a benchmark option. Values 1 and 2 select
ordinary and Neumaier accumulation, and 3 and 4 select upstream xsum small
and large accumulators. These options change the numerical contract and do
not provide XACC exception flags. Do not use them in a build that promises
the exact-dot public contract. xsum exactly sums already-rounded products;
it is not a full-range exact-product competitor.

Generic Yosys cells are not physical area, timing, FPGA utilization or power.
See `results/refine/` for the measured configurations and source hashes.
Neither this specification nor a win against the listed software baselines
establishes a universal SOTA claim.
