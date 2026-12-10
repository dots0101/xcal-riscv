#!/usr/bin/env python3
"""Rebuild and validate the refinement from source; installed tools required.

See docs/REFINEMENT_REPRODUCE.md for pinned versions and environment settings.
Never use the archived build/*.a or binaries as inputs to a fresh experiment.
"""
import argparse,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--synthesis',action='store_true');a=p.parse_args()
 os.chdir(ROOT);out=ROOT/'build/refine';out.mkdir(parents=True,exist_ok=True)
 tmp=out/'tmp';tmp.mkdir(exist_ok=True);os.environ['TMP']=os.environ['TEMP']=str(tmp)
 def run(*args):
  print('+',' '.join(map(str,args)),flush=True);subprocess.run(list(map(str,args)),check=True)
 def py(name,*args):run(sys.executable,name,*args)
 cc=os.environ.get('CC','gcc');suffix='.dll' if os.name=='nt' else '.so'
 library=out/('xc_numeric'+suffix)
 py('tools/build_math.py','--target','host')
 run(cc,'-std=c11','-O3','-shared','-fPIC','-ffreestanding','-fno-builtin','-ffp-contract=off','-Iinclude',
  'src/xc_acc.c','src/xc_vector.c','src/xcalculus.c','src/xcal_ref.c','build/libxc_math.a','-o',library)
 py('tests/test_acc.py','--library',library);py('tests/test_vector.py','--library',library)
 py('tools/test_acc_rtl.py','--library',library)
 py('tools/test_acc_rtl.py','--library',library,'--parallel-multiplier')
 py('tools/build_math.py','--target','rv32')
 py('tools/build_refine.py','--xsum','--fma');py('tools/build_mp_kernel.py')
 py('tools/build_verilator.py')
 emu=out/('rv32fast.exe' if os.name=='nt' else 'rv32fast')
 run(cc,'-std=c11','-O3','-DXCAL_ACC_EMULATE=1','-Iinclude','tools/rv32fast.c','src/xc_acc.c','src/xcal_ref.c','-o',emu)
 py('tools/run_refine.py')
 py('tools/run_refine.py','--rtl','--simulator','verilator','--modes','software,native,sequential,neumaier,xsum_small,xsum_large,fma,fma_xsum')
 py('tools/test_heat_scaling.py');py('tools/test_fma.py');py('tools/test_legacy_refine.py');py('tools/test_mp_kernel.py')
 py('tools/test_core.py','--selftest')
 for label,options in [('xacc_wait2',['--enable-xacc','--memory-wait','2']),
   ('xacc_cpu_reset',['--enable-xacc','--reset-state','9']),('xacc_disabled',['--expect-trap','2'])]:
  py('tools/test_core.py','build/refine/app0_native.elf',*options,'--json',f'results/refine/{label}.json')
 if a.synthesis:py('tools/synth_acc.py');py('tools/synth_refine_core.py','--slang')
 py('tools/check_refinement.py');py('tools/render_refinement_results.py')
if __name__=='__main__':main()
