# XACC on MyCPU T4

XACC extends the course's five-stage MyCPU T4 with exact binary64 reductions
and integer multiply/add/carry. Operands and results use integer registers.
The standard configuration executes RV32IM; the extended configuration adds
CUSTOM-1. Both run the same numerical library, algorithms and target runtime.

## Arithmetic contract

The 134-word accumulator represents a signed integer times 2^-2148. It retains
the complete product of any finite binary64 pair, including subnormals, for
up to UINT32_MAX products. Only readout rounds. Count exhaustion marks the
result invalid instead of wrapping.

The magnitude bound is below `2^2080`: each finite product is below `2^2048`
and the count is below `2^32`. Scaling by `2^2148` requires 4229 signed bits,
or 133 whole words. The stored format retains 134 words to preserve the
published GET/SET indices. Integer carry is appended at index 139, extending
the previous floating-point context by one word.

Rounding modes are RNE=0, RTZ=1, RDN=2, RUP=3 and RMM=4. Flags are NX=1,
UF=2, OF=4, DZ=8 and NV=16; tininess is detected after rounding. DZ cannot
arise from a product or sum. Flags describe the latest readout independently
of the standard floating-point CSRs.

NaNs become `0x7ff8000000000000`. Signaling NaNs, zero times infinity,
opposite infinities and count exhaustion set NV. A quiet NaN alone does not.
An empty reduction returns +0. Uniformly negative zero products return -0;
uniformly positive zero products return +0. Exact cancellation of nonzero
products and mixed-sign zero products return -0 under RDN and +0 otherwise.

## Instruction encoding

Every operation uses opcode `0x2b`. The destination receives a 32-bit response;
x0 discards it. Sources are read before writeback, so register aliasing works.

| funct3 | Operation | Inputs | Upper encoding | Response |
|---|---|---|---|---|
| 0 | CLEAR | rs1=rs2=x0 | funct7=0 | 0 |
| 1 | LOAD.A | rs1=A low, rs2=A high | funct7=0 | 0 |
| 2 | PRODUCT | rs1=B low, rs2=B high | funct7=0 | Accumulate A×B; return 0 |
| 3 | ROUND.LO | rs1=rs2=x0 | funct7=rounding mode | Low result word |
| 4 | ROUND.HI | rs1=rs2=x0 | funct7=rounding mode | High result word |
| 5 | GET | rs1=context index, rs2=x0 | funct7=0 | Context word |
| 6 | SET | rs1=context index, rs2=value | funct7=0 | 0 |
| 7 | IMAC / IMAC.START | rs1=a, rs2=b, rs3=c | R4: rs3=bits 31:27; bit 26=0; bit 25=START | Low word of a×b+c+carry |

IMAC treats its three operands as unsigned 32-bit integers and retains the
high word as carry. START supplies zero incoming carry and preserves the
floating accumulator. The largest sum is
`(2^32-1)^2 + (2^32-1) + (2^32-1) = 2^64-1`, so no intermediate bit is lost.
CLEAR resets the entire context. [xc_acc.h](include/xc_acc.h) provides C intrinsics.

Native instructions touch registers and XACC state, so they require no
compiler memory clobber. The AXI adapter uses volatile register accesses and
I/O fences. Its register map is in the [MyCPU integration guide](integrations/mycpu/README.md).

## Context and precise execution

| Index | Contents |
|---|---|
| 0–133 | Little-endian two's-complement accumulator digits |
| 134 | Product count |
| 135 | NaN, invalid, +Inf, -Inf, +0, -0, nonzero in bits 0–6 |
| 136 | Latest readout flags |
| 137–138 | Retained operand A, low/high |
| 139 | Integer carry |

The complete context is 140 words. Malformed instructions and invalid indices
trap without changing it. GET/SET save and restore valid contexts; arbitrary
fabricated metadata is outside the arithmetic API.

T4 issues XACC in MEM, when the instruction is oldest. It issues once, waits
for completion and retires before taking a pending interrupt. Branch flushes
discard younger instructions and preserve committed XACC state. Reset clears
it. The unit's own flush input cancels a transaction and clears state; T4 does
not use it to erase retired state on a branch.

R4's third operand uses the register file's combinational debug-read port,
with ID/WB and EX/MEM/WB forwarding and matching dependency stalls. XACC
results follow the late-result hazard rules. Disabling XACC removes this path.
An interrupt handler or scheduler that uses the unit saves/restores all 140
words. Tests interrupt arithmetic at 64 offsets, use XACC in the handler,
restore it and check the resumed result, under 0-, 1- and 5-cycle memory waits.

## Shared datapath and dispatch

One 53×53 multiplier supplies complete 106-bit floating products and 32×32
integer products. A product register separates multiplication from exponent
alignment and accumulator update. Native IMAC takes two unit cycles. The
optional `SERIAL_MUL=1` implementation reuses a 27×27 multiplier and takes
six IMAC cycles.

A 32-bit digit datapath updates the 4288-bit accumulator and propagates
carries/borrows. Readout retains a 96-bit window and sticky information.
Validity bits make CLEAR independent of the number of digits. Sign-extension
metadata omits repeated all-one digits. Readout normalization is reused while
the accumulator and rounding mode remain unchanged. These mechanisms save
work without narrowing the exponent range or rounding intermediate products.

The multiprecision backend selects exact kernels by operand size:

* Short native products use IMAC chains. The first row initializes the output;
  subsequent rows read only digits already written. The shorter operand is
  outside the loop, reducing carry reads.
* Larger products pack 53-bit chunks into the floating accumulator. Scaling
  both operands by 2^-1074 aligns the integer product at accumulator bit zero.
  Zero chunks are omitted. Squares compute each cross product once and
  double it exactly.
* Native custom-1 accepts 2–80 words per operand. If either exceeds 65,
  write A = Al + Ah·B^a and C = Cl + Ch·B^c, with B = 2^32, a and c
  capped at 65. Compute Al·Cl with the original kernel. Add Ah·C at
  offset a and Ch·Al at offset c with IMAC rows. Every partial sum is
  nonnegative and bounded by the final product. The carry therefore
  stays within the allocated A-length plus C-length words.
* The packed core and MMIO limit remain 65 words. Longer native products,
  short cases and unsupported shapes retain ordinary multiplication.
  The 80-word cutoff bounds the extra rows and preserves the register ABI.
  The 320 checks in [test_split.c](tests/test_split.c) include squares,
  rectangular shapes, zero and all-ones inputs, guard words and rejection
  at 81 words.

For a full-width n-word operand, scaling by 2^-1074 puts its highest possible
bit at exponent `32*n-1075`. Keeping that exponent at most 1023 gives
`n <= 65`; a general 66-word operand can exceed the binary64 chunk encoding.
The dispatcher uses the software multiplier beyond this full-width range.

Packed dispatch starts at 13 words for native squares and 16 for rectangular
products. AXI starts at 24 words because register transfers and polling cost
more than native instructions. All paths retain the same complete product.

## Verification

The unit tests cover all rounding modes, exponent extremes, special values,
context restoration, malformed encodings, request stalls, flush/reset and
negative controls. AXI tests cover byte strobes, independently arriving
address/data channels and response backpressure. Integer-product tests compare
all 1×1 through 65×65 shapes and four patterns with Python integer arithmetic.
Full calculus, heat-source and sparse-solver programs exercise the same unit
through the T4 pipeline and the official rv32emu/AXI integration.
