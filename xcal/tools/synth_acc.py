#!/usr/bin/env python3
"""Same-tool generic-cell ablation; NOT physical area or timing."""
import collections,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 rows=[]
 for serial in (0,1):
  name='serial' if serial else 'parallel';coarse=f'build/refine/acc_{name}_coarse.json';net=f'build/refine/acc_{name}_synth.json'
  script=f'read_verilog -sv rtl/xc_acc_unit.sv; chparam -set SERIAL_MUL {serial} xc_acc_unit; hierarchy -check -top xc_acc_unit; proc; opt; memory; opt; check; write_json {coarse}; synth -top xc_acc_unit; check; stat; write_json {net}'
  with (ROOT/f'results/refine/acc_synthesis_{name}.log').open('w') as log:subprocess.run(['yosys','-Q','-T','-p',script],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
  c=json.loads((ROOT/coarse).read_text())['modules'];modules=json.loads((ROOT/net).read_text())['modules']
  counts=collections.Counter(cell['type'] for mod in modules.values() for cell in mod['cells'].values())
  mult=[{k:int(cell['parameters'][k],2) for k in ('A_WIDTH','B_WIDTH','Y_WIDTH')} for mod in c.values() for cell in mod['cells'].values() if cell['type']=='$mul']
  forbidden=[cell['type'] for mod in c.values() for cell in mod['cells'].values() if cell['type'] in ('$div','$mod','$pow')]
  assert not forbidden
  row={'serial_multiplier':bool(serial),'hardware_cells':sum(v for k,v in counts.items() if k!='$scopeinfo'),
       'cells_by_type':dict(counts),'multipliers':mult};rows.append(row);print(row['serial_multiplier'],row['hardware_cells'],mult,flush=True)
 result={'mapping':'Yosys/ABC generic gates; not physical area, frequency, energy or FPGA usage','source_sha256':hashlib.sha256((ROOT/'rtl/xc_acc_unit.sv').read_bytes()).hexdigest(),
   'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),'variants':rows}
 (ROOT/'results/refine/synthesis.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
