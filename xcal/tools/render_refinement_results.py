#!/usr/bin/env python3
"""Render report tables directly from accepted receipts, without new claims."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 r=ROOT/'results/refine';read=lambda name:json.loads((r/(name+'.json')).read_text())
 app=read('applications_core_verilator');assert app['passed'] and len(app['runs'])==64
 names=['Dot + cancellation','GEMM 8×8×16','Finite-element mass matrix','Jacobian/divergence/curl','Endpoint beta integral','Cauchy PV exponential','Improper exponential moments','Heat equation, 31 unknowns']
 modes=['software','native','sequential','neumaier','xsum_small','xsum_large','fma','fma_xsum']
 rows={(x['case'],x['mode']):x for x in app['runs']}
 lines=['# Measured refinement results','',
  'Final source revision, 2026-12-10 experiment. All numbers below come from the linked JSON receipts. Cycles are clocked RTL cycles; generic-cell counts are not physical area or energy.','',
  '## Complete application cycles','',
  '[Raw 64-run report](../xcal/results/refine/applications_core_verilator.json). `FAIL` marks a retained numerical-accuracy failure. Other entries meet the stated application tolerance; they do not all share the exact-dot contract.','',
  '| Application | Software exact | XACC | Sequential | Neumaier | xsum small | xsum large | CVFPU FMA | CVFPU + xsum |',
  '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
 for case,name in enumerate(names):
  vals=[f"{rows[case,m]['cycles']:,}"+(' **FAIL**' if not rows[case,m]['numerical_tolerance_passed'] else '') for m in modes]
  lines.append('| '+name+' | '+' | '.join(vals)+' |')
 lines+=['','The ordinary FMA is faster in these workloads, but fails the deliberately cancellation-sensitive dot. XACC is compared with guarded FMA+xsum when an exact numerical dot value is required. [Separate ECP5 place/route measurements](HARDWARE_INTEGRATION.md) establish a common 25 MHz internal-clock target, with the external-memory/board boundary stated there.','',
  '## Mesh scaling and numerical usefulness','',
  '[Raw mesh report](../xcal/results/refine/heat_scaling.json). Complete target assembly/solve, not only a dot microbenchmark.','',
  '| Unknowns | XACC cycles | FMA cycles | FMA+xsum cycles | Exact-competitor/XACC | Max discretization error, XACC | Iterations |',
  '|---:|---:|---:|---:|---:|---:|---:|']
 heat={(x['n'],x['mode']):x for x in read('heat_scaling')['runs']}
 for n in (31,63,127):
  x,f,e=[heat[n,m] for m in ('native','fma','fma_xsum')]
  lines.append(f"| {n} | {x['cycles']:,} | {f['cycles']:,} | {e['cycles']:,} | {e['cycles']/x['cycles']:.3f}× | {x['manufactured_error']:.9g} | {x['iterations']} |")
 lines+=['','Halving mesh spacing reduces the manufactured-solution error by approximately four, as expected for the centered discretization. The independent discrete solve and true residual checks pass. This is a manufactured numerical-physics benchmark, not field data.','',
  '## Whole-processor cost ablation','',
  '[Raw same-frontend synthesis](../xcal/results/refine/core_synthesis_slang.json). Yosys/Slang/ABC generic hardware cells, excluding `$scopeinfo` metadata.','',
  '| Configuration | Hardware cells |','|---|---:|']
 for row in read('core_synthesis_slang')['configurations']:lines.append(f"| {row['configuration']} | {row['hardware_cells']:,} |")
 lines+=['','`combined` is the old six-instruction unit plus XACC; `fma_legacy` is the same old unit plus CVFPU. These match the application configurations. `acc_only` and `fma_only` exclude the legacy unit. Area excludes the external memory model. These are not post-route results or matched-frequency measurements.','',
  'The standalone XACC multiplier ablation uses a separate, internally matched native-Yosys frontend:','',
  '| XACC multiplier | Generic cells |','|---|---:|']
 for row in read('synthesis')['variants']:lines.append(f"| {'Four 27×27 partial products' if row['serial_multiplier'] else 'One 53×53 product'} | {row['hardware_cells']:,} |")
 lines+=['','The serial version adds three cycles per ordinary nonzero product. Do not subtract these standalone counts from Slang whole-CPU counts.','',
  '## Original TODO closure: MP and legacy instructions','',
  '[MP receipt](../xcal/results/refine/mp_kernel.json), [legacy-range receipt](../xcal/results/refine/legacy_ranges.json).','',
  '| Precision | Base cycles | Full-Xcal cycles | UMAC-only cycles | Dynamic custom instructions |','|---:|---:|---:|---:|---:|']
 mp={(x['bits'],x['mode']):x for x in read('mp_kernel')['runs']}
 for b in (128,256,512):
  base,full,u=[mp[b,m] for m in ('base','custom','umac_only')]
  lines.append(f"| {b} | {base['cycles']:,} | {full['cycles']:,} | {u['cycles']:,} | {full['custom_instructions']:,} |")
 lines+=['','The MP workload parses two long decimal values, performs eight multiply/add iterations, and returns binary64. This bounds the claim: the old long MP integral/root workload was not rerun in RTL. Full and UMAC-only outputs/cycles match; their hardware costs differ.','',
  '| Legacy group | Cases | Saturated | Reference cycles | Custom cycles | Additional comparator |','|---|---:|---:|---:|---:|---|']
 old={(x['group'],x['mode']):x for x in read('legacy_ranges')['runs']}
 for group in ('normal','rounding','saturating','sqrt','umac'):
  b,c=old[group,'reference'],old[group,'custom'];extra=''
  if group=='sqrt':extra=f"musl sqrt + exact integer correction: {old[group,'musl_corrected']['cycles']:,}"
  if group=='umac':extra=f"UMAC-only: {old[group,'umac_only']['cycles']:,}"
  lines.append(f"| {group} | {b['cases']} | {b['saturating_cases']} | {b['cycles']:,} | {c['cycles']:,} | {extra} |")
 lines+=['','These final legacy measurements include the expanded operation dispatch; earlier progress measurements used a smaller dispatch and therefore have different cycle totals. Inputs and final generated-program hashes are in the receipt.','',
  '## Is the extension actually executed?','',
  '[Instruction interpreter report](../xcal/results/refine/applications_emu.json); its output bytes and instret match the clocked core for all 48 supported pairs.','',
  '| Application | Executed CUSTOM-1 instructions |','|---|---:|']
 for row in read('applications_emu')['runs']:
  if row['mode']=='native':lines.append(f"| {names[row['case']]} | {row['opcode_histogram'].get('0x2b',0):,} |")
 lines+=['','See [final receipt checks](../xcal/results/refine/final_checks.json), [full report](REFINEMENT_REPORT.md), and [reproduction commands](REFINEMENT_REPRODUCE.md).']
 (ROOT.parent/'docs/REFINEMENT_RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 x,e=heat[127,'native'],heat[127,'fma_xsum']
 draft=f'''# Instructor email draft — not sent

Subject: Xcal: measured exact binary64 reduction on RV32, compared with CVFPU+xsum

My full-range exact binary64 dot-product accelerator reduces a complete RV32IM heat solve from {e['cycles']:,} to {x['cycles']:,} cycles versus guarded CVFPU-TwoProduct/xsum ({100*(1-x['cycles']/e['cycles']):.1f}% fewer cycles), while both complete CPU configurations meet the same routed ECP5 25 MHz internal-clock target.

The public source, numeric contract, benchmark code, raw receipts and English report are at https://github.com/dots0101/xcal-riscv . The reusable target APIs include matrix products, vector/matrix-valued quadrature, improper integrals, finite simple-pole Cauchy principal values, forward AD and CSR PCG. Three heat meshes show the expected second-order discretization convergence.

Both complete CPU configurations meet a 25 MHz internal-clock target after ECP5 placement/routing in three seeds. XACC uses 11,902 LUT resources and 12 DSP blocks, versus CVFPU's 12,976 and 17; XACC uses more flip-flops and distributed RAM. Plain FMA is slightly faster when exact accumulation is unnecessary. External-memory timing and board power are not measured.

A public parallel exact-dot RTL implementation is also tested with the same ELFs; its cycle-count wins and signaling-NaN flag differences are retained. A standard AXI4-Lite peripheral runs all eight applications with custom decoders disabled on the Xcal RV32IM platform. Its Chisel wrapper compiles against the unmodified 2026 MyCPU public bundle and passes the bus/numerical tests after firtool generates Verilog. That peripheral compatibility test is distinct from executing a completed course CPU.

Report: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_REPORT.md
Results: https://github.com/dots0101/xcal-riscv/blob/main/docs/REFINEMENT_RESULTS.md
Hardware/integration: https://github.com/dots0101/xcal-riscv/blob/main/docs/HARDWARE_INTEGRATION.md

This is a reviewable draft only. No email has been sent, and no instructor response or acceptance is implied.
'''
 (ROOT.parent/'docs/INSTRUCTOR_EMAIL_DRAFT.md').write_text(draft,encoding='utf-8')
 print('Rendered measured tables and an unsent email draft')
if __name__=='__main__':main()
