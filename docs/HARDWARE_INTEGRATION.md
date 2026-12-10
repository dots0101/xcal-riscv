> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Xcal: device implementation and portable integration

This report retains the AXI/Chisel and original physical comparison stage. Current CVFPU scalar arithmetic plus XACC V4 costs and engineering cycles are reported together in [the optimized application report](OPTIMIZED_APPLICATIONS.md).

This experiment measures full CPU configurations, including the old Xcal unit and an observable debug mux. The device is LFE5U-85F, CABGA756, speed grade 6. All comparisons use Yosys/Slang, `synth_ecp5`, nextpnr-ecp5, a 25 MHz constraint and seeds 1, 2 and 3. Pin assignment is automatic.

**Measurement boundary:** these are placed-and-routed device implementations. External memory input/output timing is unconstrained; there is no board-specific pinout, board run or power measurement. Fmax is the tool-reported internal clock limit. It is not a measured application wall-clock rate.

## Same-device results

| Complete CPU configuration | LUT4 resources | Flip-flops | DSP18 resources | Distributed RAM write resources | Fmax by seed, MHz | 25 MHz passed |
|---|---:|---:|---:|---:|---|---|
| XACC | 11,902 | 3,084 | 12 | 73 | 28.768, 27.392, 28.455 | 3/3 |
| CVFPU | 12,976 | 2,819 | 17 | 0 | 25.690, 27.272, 25.487 | 3/3 |
| Polkadot exact-dot | 88585 | 6505 | 17 | 0 | Legal placement failed; no Fmax | 0/3 |

Polkadot resource counts above are **packed, not routed**. All three default-flow attempts failed legal placement: Unable to find legal placement for all cells, design is probably at utilisation limit.. No clock or cycle-to-wall-time claim is made for this configuration. [Complete outcome and raw logs](../xcal/results/polkadot/physical.json).

XACC uses 8.28% fewer LUT resources and 29.41% fewer DSP blocks than this CVFPU configuration. It uses 9.40% more flip-flops and distributed RAM resources, so this is not a reduction in every resource. Both configurations meet the same 25 MHz internal-clock constraint in all three seeds.

On the fixed zero-wait-memory model, the 127-unknown heat solve takes 298,006,900 XACC cycles versus 423,218,095 guarded CVFPU-TwoProduct+xsum cycles (1.420× cycle ratio). Plain CVFPU FMA needs 290,522,528 cycles but has a different, inexact-dot contract. These workload results and the post-route clock evidence are separate measurements.

Raw summaries: [XACC](../xcal/results/physical/acc_summary.json), [CVFPU](../xcal/results/physical/fma_summary.json). Their lossless `*_raw.zip` archives contain the complete logs and detailed timing paths.

## Direct public exact-dot implementation

[Polkadot](https://github.com/fommil/polkadot/tree/bc1fe724b2130e1dadb89dc9f3bf921e083f235f) is an additional open RTL comparison, not a declaration that this hobby implementation is the global SOTA. The unmodified arithmetic is configured for binary64 (`EXP=11`, `MAN=52`, `GUARD=32`, `FN=0`, saturation off). Its complete parallel accumulator provides a useful architectural contrast to XACC's word-serial implementation.

The independent Fraction test covers 1,200 vectors and all five rounding modes: **6,000/6,000 output values match**. There are 150 NV-flag mismatches for signaling-NaN cases; all are retained in [the differential receipt](../xcal/results/polkadot/oracle.json). No upstream arithmetic or flags were patched. Our CPU adapter supports the benchmark operations, not XACC context transfer.

| Application | XACC cycles | Polkadot cycles | Output bytes equal |
|---|---:|---:|---|
| Cancellation dot | 483,963 | 480,570 | yes |
| GEMM | 562,907 | 527,099 | yes |
| Finite-element mass matrix | 984,581 | 972,137 | yes |
| Jacobian/divergence/curl | 92,800 | 92,446 | yes |
| Endpoint improper integral | 13,756,420 | 13,750,543 | yes |
| Cauchy principal value | 586,840 | 585,544 | yes |
| Infinite-tail moments | 6,731,968 | 6,690,550 | yes |
| 31-unknown heat solve | 20,212,347 | 19,748,758 | yes |

The public parallel unit wins the cycle-count comparison. Any cost/timing advantage for the serial design must therefore come from its implemented resources and achievable clock; a lower cycle count is not concealed. [Application receipts](../xcal/results/polkadot/applications.json) use the same native ELFs and the same CPU, changing only the accumulator instance type.

The independent heat-scaling comparison also reuses the exact native ELF at each mesh size, and requires identical solution output bytes and retired-instruction counts.

| Heat unknowns | XACC cycles | Polkadot cycles | Output bytes equal |
|---|---:|---:|---|
| 31 | 20,212,347 | 19,748,758 | yes |
| 63 | 76,628,112 | 74,743,338 | yes |
| 127 | 298,006,900 | 290,405,469 | yes |

[Heat comparison receipt](../xcal/results/polkadot/heat_scaling.json).

Prior academic exact-dot hardware is also relevant: [Koenig et al., ARITH 2017](https://davidbiancolin.github.io/papers/arith17.pdf) studies multiple Chisel/Rocket configurations and reaches one double-precision element per cycle through its wider memory interface. Its TSMC 45 nm area/frequency cannot be ranked against our ECP5 results. We found the paper/thesis, but no pinned source release from the authors to reproduce in this flow. This paper prevents claiming either exact accumulation or RISC-V integration as a new idea.

Recent related work includes [Desrentes et al., ARITH 2025](https://www.arith2025.org/proceedings/215900a073.pdf), a combined FP16/BF16/FP32 dot-product-add design evaluated in 4 nm technology. Its input formats and rounding contract differ from a full-range binary64 long accumulator. [MXDOTP, ASAP 2025](https://arxiv.org/abs/2505.13159) integrates MXFP8 dot products with the Snitch RISC-V core and stream registers, evaluating an eight-core cluster in 12 nm technology. It is relevant to operand delivery and utilization, but its low-precision throughput/energy numbers are not a like-for-like binary64 exact-dot baseline. We do not claim to outperform either paper.

## AXI and course-compatible Chisel execution

The raw AXI4-Lite slave and the Chisel-generated version each pass 8,635 bus transactions, 1,005 rounding checks, independent AW/W arrival, response backpressure, concurrent reads, byte strobes, decode errors and reset. A wrong-answer negative control is rejected. The Chisel project uses the unmodified public 2026 MyCPU bundle, Scala 2.13.18, Chisel 7.16.0, sbt 1.13.1 and firtool 1.160.0.

A separate clocked Xcal RV32IM platform disables every custom opcode and runs all eight applications through standard loads/stores to the real AXI peripheral. All outputs match the software-exact baseline bit for bit; two additional memory-stall runs also pass.

| Application | MMIO cycles | Memory wait setting |
|---|---:|---:|
| Cancellation dot | 497,284 | 0 |
| Cancellation dot | 548,259 | 3 |
| GEMM | 618,907 | 0 |
| Finite-element mass matrix | 1,152,842 | 0 |
| Jacobian/divergence/curl | 106,628 | 0 |
| Endpoint improper integral | 13,776,484 | 0 |
| Cauchy principal value | 604,457 | 0 |
| Infinite-tail moments | 7,201,041 | 0 |
| 31-unknown heat solve | 20,527,537 | 0 |
| 31-unknown heat solve | 23,157,947 | 3 |

[Integration source and instructions](../xcal/integrations/mycpu/README.md), [generated-RTL receipt](../xcal/results/axi/mycpu_build.json), [AXI receipt](../xcal/results/axi/validation_chisel.json), [application receipt](../xcal/results/axi/applications.json). The generated FIRRTL/Verilog is archived alongside the receipts.

A compatible peripheral tested against the public bundle is not the same experiment as applications executing on a completed course CPU. The latter is not claimed. No student-specific core or assignment answer is included.

## Supported research claim

**On the measured small blocking RV32IM configuration, XACC delivers full-range exact binary64 reductions with fewer LUT/DSP resources than the pinned CVFPU configuration at a common routed 25 MHz internal-clock target; the complete heat workload uses fewer cycles than the guarded FMA+xsum exact-value method.** This is a specific implementation result, with competing wins and resource costs shown above. It is not evidence of a universally fastest calculus library, or of instructor acceptance.
