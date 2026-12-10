#!/usr/bin/env python3
"""Full external sparse solve after removing scalar soft-float bottlenecks.

Reuse the baseline's exact build inputs, algorithm and data. The only software
change is linking the verified binary64 custom-FPU ABI helpers before libgcc.
"""
import argparse,json,os,subprocess
from pathlib import Path
from optimized_common import ROOT,run_core,sha

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['fpu','acc','cached','signfill'],required=True)
    ap.add_argument('--wait',type=int,default=0);a=ap.parse_args()
    out=ROOT/'results/optimized';build=ROOT/'build/optimized/applications';build.mkdir(parents=True,exist_ok=True)
    name=f'1138_bus_{a.mode}_wait{a.wait}'
    baseline=json.loads((ROOT/('results/sparse/fma_build.json' if a.mode=='fpu' else 'results/sparse/target_build.json')).read_text())
    for p,digest in baseline['sources'].items():assert sha(ROOT/p)==digest,('baseline changed',p)
    cmd=baseline['command'].copy();cmd[0]=os.environ.get('RISCV_CC',cmd[0])
    elf=build/f'{name}.elf';binary=build/f'{name}.bin'
    cmd[cmd.index('-o')+1]=str(elf)
    cmd.insert(cmd.index('-lgcc'),'src/xc_fp_runtime.S')
    subprocess.run(cmd,cwd=ROOT,check=True)
    row=run_core(a.mode,elf,binary,wait=a.wait)
    assert binary.read_bytes()==(ROOT/'build/sparse/target_solution.bin').read_bytes(),'Full solution differs'
    row.update({'full_solution_bit_match':True,'complete_solution_values':1138,'iterations':151,
      'relative_true_residual_exact':json.loads((ROOT/'results/sparse/checked.json').read_text())['relative_true_residual_exact'],
      'build_command':cmd,'sources':{**baseline['sources'],'src/xc_fp_runtime.S':sha(ROOT/'src/xc_fp_runtime.S'),
        'tools/benchmark_signfill.py':sha(Path(__file__))},
      'comparison':'Same algorithm, IC(0), input binary64 data, tolerance, initial guess and complete output as baseline; scalar helpers use identical CVFPU in all modes.'})
    (out/f'{name}.json').write_text(json.dumps(row,indent=2)+'\n')
    print('OPTIMIZED_PASS',a.mode,'cycles',row['cycles'],'instret',row['retired_instructions'],'host_s',row['simulation_host_seconds'],flush=True)
if __name__=='__main__':main()
