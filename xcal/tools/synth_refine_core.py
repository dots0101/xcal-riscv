#!/usr/bin/env python3
"""Whole-CPU area ablation under one generic-cell synthesis flow."""
import argparse,collections,hashlib,json,subprocess
from cvfpu_sources import sources as fp_sources,options as fp_options
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--slang',action='store_true');a=p.parse_args()
 rows=[]
 source_paths=['rtl/xcal_unit.sv','rtl/xcal_umac_unit.sv','rtl/xc_acc_unit.sv','rtl/rv32_xcal_core.sv']
 configs=[('base',0,0,0),('umac_only',1,0,1),('legacy',1,0,0),('acc_only',0,1,0),('combined',1,1,0)]
 if a.slang:configs += [('fma_only',0,0,0),('fma_legacy',1,0,0)]
 for name,legacy,acc,umac in configs:
  net=f'build/refine/cpu_{name}.json'
  if a.slang:
   paths=fp_sources(ROOT)+[ROOT/p for p in source_paths]
   opts=' '.join(fp_options(ROOT))
   read=f'read_slang --top rv32_xcal_core -G ENABLE_XCAL={legacy} -G ENABLE_XACC={acc} -G XCAL_UMAC_ONLY={umac} -G ENABLE_FMA={int(name.startswith("fma"))} {opts} '+' '.join(str(p) for p in paths)
  else:
   read='read_verilog -sv '+' '.join(source_paths)+f'; chparam -set ENABLE_XCAL {legacy} -set ENABLE_XACC {acc} -set XCAL_UMAC_ONLY {umac} rv32_xcal_core; hierarchy -check -top rv32_xcal_core'
  script=f'{read}; synth -top rv32_xcal_core -flatten; check; stat; write_json {net}'
  with (ROOT/f'results/refine/cpu_synthesis_{name}.log').open('w') as log:
   subprocess.run(['yosys','-Q','-T','-p',script],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
  mods=json.loads((ROOT/net).read_text())['modules'];counts=collections.Counter(c['type'] for m in mods.values() for c in m['cells'].values())
  row={'configuration':name,'legacy_enabled':bool(legacy),'acc_enabled':bool(acc),'umac_only':bool(umac),'fma_enabled':name.startswith('fma'),
   'hardware_cells':sum(v for k,v in counts.items() if k!='$scopeinfo'),'cells_by_type':dict(counts)}
  rows.append(row);print(name,row['hardware_cells'],flush=True)
 result={'mapping':'same Yosys/ABC generic cells, no technology library or physical timing',
  'frontend':'read_slang' if a.slang else 'read_verilog','yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
  'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['rtl/rv32_xcal_core.sv','rtl/xcal_unit.sv','rtl/xcal_umac_unit.sv','rtl/xc_acc_unit.sv','rtl/xc_fma_unit.sv','vendor/cvfpu/manifest.json']},'configurations':rows}
 (ROOT/'results/refine'/('core_synthesis_slang.json' if a.slang else 'core_synthesis.json')).write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
