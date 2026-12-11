# Xcal hardware entry points

The current exact binary64 reduction device is `xc_acc_v13_unit.sv`.
`xc_acc_axi.sv` and the Chisel wrapper adapt it to the course's AXI interface;
`tools/build_ecosystem.py` selects V13 by default. The public C library selects
one software, CUSTOM-1 or MMIO backend at build time. The faster four-bank
V10 alternative also has completed course application and physical checks;
select it with `--accumulator v10` in a separate build checkout.

V1–V5 retain the measured historical controls. V6 changes readout; V7 and V9–V10 use four-bank updates; V11 tests two-bank updates; V12 and V13 isolate shared arithmetic from registered context reads. These are evaluated alternatives, not additional dependencies of the selected device. The [main report](../../docs/REPORT.md) explains the
selection and the complete numerical/physical evidence.

The remainder of this file documents the earlier CUSTOM-0 fixed-point unit,
retained only as a historical/control component. It is not the binary64
accumulator or the default file-based solver.

# Historical Xcal execution unit

`xcal_unit.sv` is synthesizable SystemVerilog. `xcal_unit_magnitude.sv` is an
equivalent structural baseline kept to reproduce the measured optimization.
Both implement the architectural semantics in `../SPEC.md`; their different
module names allow either or both to be compiled without a naming conflict.

## Integration and cycle accounting

The unit accepts the full instruction and three source values. The parent
processor must read source register indices `insn[19:15]`, `insn[24:20]`, and
`insn[31:27]`, supplying zero for any source index equal to zero. It must retain
`rd=insn[11:7]` alongside the accepted request. A three-read-port integer
register file or an explicitly scheduled extra read cycle is required.

The unit owns one in-flight request. Request acceptance occurs on a rising edge
with `req_valid && req_ready`. Completion stays valid until a rising edge with
`resp_valid && resp_ready`. On that transfer, the CPU either traps for
`resp_illegal` or writes `resp_result` to the saved nonzero destination. An
`rd=x0` destination still executes; the CPU suppresses the register-file write.
No trap or writeback is permitted for an instruction killed by `flush`.

| Operation | Result first valid, elapsed edges after acceptance | Earliest response transfer, elapsed edges after acceptance | Next request acceptance with no downstream stall |
|---|---:|---:|---:|
| MAC / DIFF / TRAP / UMAC | 2 | 3 | 4 |
| SQRT, F=8 | 20 | 21 | 22 |
| SQRT, F=16 | 24 | 25 | 26 |
| SQRT, F=24 | 28 | 29 | 30 |
| SQRT, F=30 | 31 | 32 | 33 |
| Illegal encoding | 0 | 1 | 2 |

“Elapsed edges” counts acceptance as edge 0. Arithmetic captures the
pre-add/subtract and operands at edge 0, the shared multiplier product at edge
1, and rounded/saturated output at edge 2. A response-ready CPU transfers that
output at edge 3. The block intentionally permits no simultaneous completion
and new acceptance; its latency and initiation interval are separate values.
An integrating CPU's fetch/decode/register-file cycles are additional costs.

Reset and flush are synchronous active-high cancellation inputs. They also
suppress visible handshake signals while asserted. They clear pending requests
and backpressured responses, and the next deasserted cycle starts idle.

## Datapath and exact arithmetic

One signed **33×32 multiplier** serves the fixed-point and unsigned limb arithmetic instructions.
The extra bit preserves the carry or borrow of `A+B` and `A-B`. A signed
65-bit product/accumulator covers every specified input, including
`A=B=C=INT32_MIN` for TRAP, whose pre-shift product is positive `2^63`.

UMAC uses the same multiplier. It interprets `A` and `C` as unsigned and
forms the signed product `U(A)*S(B)`. When B's high bit is set it adds
`U(A)*2^32`, then adds `U(C)`. The identity
`S(B)+[B[31]=1]*2^32=U(B)` proves that this is exactly `U(A)*U(B)+U(C)`.
The maximum is `2^64-2^32`, which fits the positive range of the 65-bit signed
accumulator. Operation 4 selects its low word; operation 5 selects its high
word. These operations use format zero only and bypass fixed-point rounding.

The square-root unit consumes two radicand bits per iteration, using only
shifts, compare, subtract and register updates. Its radicand is `U(A)*2^F`.
Because `F` is even, there are `(32+F)/2` iterations. Left-aligning that
radicand in 64 bits always yields `{A,32'b0}`, avoiding an input variable
shifter. With processed prefix `P`, current root `R` and remainder `E`, the
invariant is `P=R^2+E`, `0<=E<2R+1`. Each two-bit extension chooses the next root
bit by comparing `4E+next_pair` with `4R+1`. At termination, the invariant gives
`R^2<=U(A)*2^F<(R+1)^2`, exactly the ISA's floor square root.

### Proved rounding simplification

The structural baseline converts a signed accumulator to magnitude, rounds the
magnitude, restores the sign, and saturates. The optimized circuit observes
that for **every** integer `X`, including negative values,

`X = q*2^s+r`, where `q=floor(X/2^s)` and `0<=r<2^s`.

Arithmetic right shift produces `q`; the discarded bits encode `r`. Thus
nearest-even rounding is exactly `q+1` when `r>2^(s-1)`, or when equality holds
and `q` is odd; otherwise it is `q`. This removes magnitude conversion and
sign-restoration negation networks. The rule applies unchanged to negative
halfway cases such as `-1/2 -> 0` and `-3/2 -> -2`.

`tools/test_rtl.py --formal` extracts the rounding cones from the actual two
source files and uses Yosys SAT to prove their outputs equal over **all 2^68
possible inputs**: 65 accumulator bits, two format bits, and one trapezoidal
halving bit. There are no assumptions restricting accumulator values.
This is a complete combinational equivalence proof of this optimization.

## Reproduce verification and synthesis

From the project root, with Icarus Verilog and Yosys on `PATH`:

```sh
python3 tools/test_rtl.py --formal --synth
```

The test oracle uses Python arbitrary-precision integers and `math.isqrt`,
independently of the C model. Cases include input extrema, rounding ties and
their neighbors, uniform full-width inputs, non-saturated small inputs,
register-index aliases, every format, illegal operations/opcodes, and illegal
sqrt source indices. The testbench additionally checks changing input buses
after acceptance, continuous upstream valid, downstream backpressure, every
sqrt cancellation position, arithmetic cancellation, completed-response
cancellation, reset, and recovery after cancellation.

Generated evidence lives in `results/rtl_test.json`, `results/rtl_test.log`,
`results/rounding_formal.json`, `results/rounding_formal.log`, and
`results/synthesis.json`. The synthesis comparison uses the same Yosys/ABC
generic-cell mapping for both source implementations, with no target
technology library. Its cell counts are netlist evidence; technology area,
routed timing, clock frequency and energy are distinct measurements.
