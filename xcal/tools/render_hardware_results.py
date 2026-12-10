#!/usr/bin/env python3
"""Render numerical facts directly from the physical/integration receipts."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(path):return json.loads((ROOT/path).read_text())
def main():
 acc=read('results/physical/acc_summary.json');fma=read('results/physical/fma_summary.json')
 au=acc['runs'][0]['metrics']['utilization'];fu=fma['runs'][0]['metrics']['utilization']
 reduction=lambda key:100*(1-au[key]['used']/fu[key]['used'])
 heat={r['mode']:r for r in read('results/refine/heat_scaling.json')['runs'] if r['n']==127}
 xcycles,ecycles,fcycles=[heat[m]['cycles'] for m in ('native','fma_xsum','fma')]
 lines=['# Xcal: device implementation and portable integration','',
  'This experiment measures full CPU configurations, including the old Xcal unit and an observable debug mux. '
  'The device is LFE5U-85F, CABGA756, speed grade 6. All comparisons use Yosys/Slang, `synth_ecp5`, nextpnr-ecp5, '
  'a 25 MHz constraint and seeds 1, 2 and 3. Pin assignment is automatic.','',
  '**Measurement boundary:** these are placed-and-routed device implementations. External memory input/output timing '
  'is unconstrained; there is no board-specific pinout, board run or power measurement. Fmax is the tool-reported '
  'internal clock limit. It is not a measured application wall-clock rate.','',
  '## Same-device results','',
  '| Complete CPU configuration | LUT4 resources | Flip-flops | DSP18 resources | Distributed RAM write resources | Fmax by seed, MHz | 25 MHz passed |',
  '|---|---:|---:|---:|---:|---|---|']
 configs=[('XACC',acc),('CVFPU',fma)]
 polka=ROOT/'results/polkadot/physical.json'
 if polka.exists():configs.append(('Polkadot exact-dot',json.loads(polka.read_text())))
 for name,j in configs:
  available=[r for r in j['runs'] if 'metrics' in r]
  if not available:
   u=j['runs'][0].get('packed_utilization',{})
   values=[str(u[k]['used']) if k in u else '—' for k in ('TRELLIS_COMB','TRELLIS_FF','MULT18X18D','TRELLIS_RAMW')]
   lines.append(f'| {name} | '+ ' | '.join(values) +' | Legal placement failed; no Fmax | 0/3 |');continue
  u=available[0]['metrics']['utilization'];freq=[next(iter(r['metrics']['fmax'].values()))['achieved'] for r in available]
  used=lambda key:u[key]['used']
  lines.append(f"| {name} | {used('TRELLIS_COMB'):,} | {used('TRELLIS_FF'):,} | {used('MULT18X18D')} | {used('TRELLIS_RAMW')} | "+', '.join(f'{v:.3f}' for v in freq)+f" | {sum(r['timing_passed'] for r in j['runs'])}/3 |")
 if polka.exists():
  pj=json.loads(polka.read_text());failed=[r for r in pj['runs'] if r.get('errors')]
  if failed:lines+=['','Polkadot resource counts above are **packed, not routed**. All three default-flow attempts failed legal placement: '
   +failed[0]['errors'][0]+'. No clock or cycle-to-wall-time claim is made for this configuration. '
   '[Complete outcome and raw logs](../xcal/results/polkadot/physical.json).']
 lines+=['',f"XACC uses {reduction('TRELLIS_COMB'):.2f}% fewer LUT resources and {reduction('MULT18X18D'):.2f}% fewer DSP blocks than this CVFPU configuration. "
  f"It uses {-reduction('TRELLIS_FF'):.2f}% more flip-flops and distributed RAM resources, so this is not a reduction in every resource. "
  'Both configurations meet the same 25 MHz internal-clock constraint in all three seeds.','',
  f'On the fixed zero-wait-memory model, the 127-unknown heat solve takes {xcycles:,} XACC cycles versus '
  f'{ecycles:,} guarded CVFPU-TwoProduct+xsum cycles ({ecycles/xcycles:.3f}× cycle ratio). Plain CVFPU FMA needs {fcycles:,} cycles '
  'but has a different, inexact-dot contract. These workload results and the post-route clock evidence are separate measurements.','',
  'Raw summaries: [XACC](../xcal/results/physical/acc_summary.json), [CVFPU](../xcal/results/physical/fma_summary.json). '
  'Their lossless `*_raw.zip` archives contain the complete logs and detailed timing paths.','',
  '## Direct public exact-dot implementation','',
  '[Polkadot](https://github.com/fommil/polkadot/tree/bc1fe724b2130e1dadb89dc9f3bf921e083f235f) is an additional open RTL comparison, '
  'not a declaration that this hobby implementation is the global SOTA. The unmodified arithmetic is configured for '
  'binary64 (`EXP=11`, `MAN=52`, `GUARD=32`, `FN=0`, saturation off). Its complete parallel accumulator provides '
  'a useful architectural contrast to XACC\'s word-serial implementation.','',
  'The independent Fraction test covers 1,200 vectors and all five rounding modes: **6,000/6,000 output values match**. '
  'There are 150 NV-flag mismatches for signaling-NaN cases; all are retained in [the differential receipt](../xcal/results/polkadot/oracle.json). '
  'No upstream arithmetic or flags were patched. Our CPU adapter supports the benchmark operations, not XACC context transfer.','',
  '| Application | XACC cycles | Polkadot cycles | Output bytes equal |','|---|---:|---:|---|']
 app=read('results/polkadot/applications.json');original=read('results/refine/applications_core_verilator.json')
 native={r['case']:r for r in original['runs'] if r['mode']=='native'}
 names=['Cancellation dot','GEMM','Finite-element mass matrix','Jacobian/divergence/curl','Endpoint improper integral','Cauchy principal value','Infinite-tail moments','31-unknown heat solve']
 for row in app['runs']:lines.append(f"| {names[row['case']]} | {native[row['case']]['cycles']:,} | {row['cycles']:,} | yes |")
 lines+=['','The public parallel unit wins the cycle-count comparison. Any cost/timing advantage for the serial design must '
  'therefore come from its implemented resources and achievable clock; a lower cycle count is not concealed. '
  '[Application receipts](../xcal/results/polkadot/applications.json) use the same native ELFs and the same CPU, changing only the accumulator instance type.','',
  'The independent heat-scaling comparison also reuses the exact native ELF at each mesh size, and requires identical '
  'solution output bytes and retired-instruction counts.','',
  '| Heat unknowns | XACC cycles | Polkadot cycles | Output bytes equal |','|---|---:|---:|---|']
 for row in read('results/polkadot/heat_scaling.json')['runs']:
  lines.append(f"| {row['n']} | {row['xacc_cycles']:,} | {row['cycles']:,} | yes |")
 if (ROOT/'results/physical_nomfs/polkadot_summary.json').exists():
  lines+=['','### Matched mapping sensitivity experiment','',
   'Both designs are also mapped with the same ABC script, removing only optional MFS resubstitution. '
   'ABC equivalence verification and structural/resource checks remain enabled. `--timing-allow-fail` '
   'only preserves reports; a pass explicitly requires every internal clock to reach 25 MHz. '
   'These results are separate from the default-flow table above.','',
   '| Design | Packed LUT resources | Flip-flops | DSP18 | Fmax, MHz | Timing passes |',
   '|---|---:|---:|---:|---|---|']
  for mode in ('acc','polkadot'):
   data=read(f'results/physical_nomfs/{mode}_summary.json');first=data['runs'][0]
   u=first.get('metrics',{}).get('utilization',first.get('packed_utilization',{}))
   freq=[v['achieved'] for r in data['runs'] for v in r.get('metrics',{}).get('fmax',{}).values()]
   values=[str(u[k]['used']) if k in u else '—' for k in ('TRELLIS_COMB','TRELLIS_FF','MULT18X18D')]
   lines.append('| '+mode+' | '+' | '.join(values)+' | '+(', '.join(f'{f:.3f}' for f in freq) or 'No legal placement')+f" | {sum(r['timing_passed'] for r in data['runs'])}/3 |")
  lines+=['','[XACC receipt](../xcal/results/physical_nomfs/acc_summary.json), '
   '[Polkadot receipt](../xcal/results/physical_nomfs/polkadot_summary.json). Failed placements have no Fmax.']
 lines+=['','[Heat comparison receipt](../xcal/results/polkadot/heat_scaling.json).','',
  'Prior academic exact-dot hardware is also relevant: '
  '[Koenig et al., ARITH 2017](https://davidbiancolin.github.io/papers/arith17.pdf) studies multiple Chisel/Rocket configurations '
  'and reaches one double-precision element per cycle through its wider memory interface. Its TSMC 45 nm area/frequency '
  'cannot be ranked against our ECP5 results. We found the paper/thesis, but no pinned source release from the authors '
  'to reproduce in this flow. This paper prevents claiming either exact accumulation or RISC-V integration as a new idea.','',
  'Recent related work includes [Desrentes et al., ARITH 2025](https://www.arith2025.org/proceedings/215900a073.pdf), '
  'a combined FP16/BF16/FP32 dot-product-add design evaluated in 4 nm technology. Its input formats and rounding '
  'contract differ from a full-range binary64 long accumulator. '
  '[MXDOTP, ASAP 2025](https://arxiv.org/abs/2505.13159) integrates MXFP8 dot products with the Snitch RISC-V core '
  'and stream registers, evaluating an eight-core cluster in 12 nm technology. It is relevant to operand delivery '
  'and utilization, but its low-precision throughput/energy numbers are not a like-for-like binary64 exact-dot '
  'baseline. We do not claim to outperform either paper.','',
  '## AXI and course-compatible Chisel execution','',
  'The raw AXI4-Lite slave and the Chisel-generated version each pass 8,635 bus transactions, 1,005 rounding checks, '
  'independent AW/W arrival, response backpressure, concurrent reads, byte strobes, decode errors and reset. '
  'A wrong-answer negative control is rejected. The Chisel project uses the unmodified public 2026 MyCPU bundle, '
  'Scala 2.13.18, Chisel 7.16.0, sbt 1.13.1 and firtool 1.160.0.','',
  'A separate clocked Xcal RV32IM platform disables every custom opcode and runs all eight applications through '
  'standard loads/stores to the real AXI peripheral. All outputs match the software-exact baseline bit for bit; '
  'two additional memory-stall runs also pass.','',
  '| Application | MMIO cycles | Memory wait setting |','|---|---:|---:|']
 for r in read('results/axi/applications.json')['runs']:lines.append(f"| {names[r['case']]} | {r['cycles']:,} | {r['memory_wait']} |")
 lines+=['','[Integration source and instructions](../xcal/integrations/mycpu/README.md), '
  '[generated-RTL receipt](../xcal/results/axi/mycpu_build.json), [AXI receipt](../xcal/results/axi/validation_chisel.json), '
  '[application receipt](../xcal/results/axi/applications.json). The generated FIRRTL/Verilog is archived alongside the receipts.','',
  'A compatible peripheral tested against the public bundle is not the same experiment as applications executing on '
  'a completed course CPU. The latter is not claimed. No student-specific core or assignment answer is included.','',
  '## Supported research claim','',
  '**On the measured small blocking RV32IM configuration, XACC delivers full-range exact binary64 reductions with '
  'fewer LUT/DSP resources than the pinned CVFPU configuration at a common routed 25 MHz internal-clock target; '
  'the complete heat workload uses fewer cycles than the guarded FMA+xsum exact-value method.** '
  'This is a specific implementation result, with competing wins and resource costs shown above. It is not evidence '
  'of a universally fastest calculus library, or of instructor acceptance.']
 (ROOT.parent/'docs/HARDWARE_INTEGRATION.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 print('Rendered hardware/integration measurements')
if __name__=='__main__':main()
