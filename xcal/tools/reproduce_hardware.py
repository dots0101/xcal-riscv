#!/usr/bin/env python3
"""Continue a completed reproduce_refinement run with portable/physical tests."""
import argparse,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--physical',action='store_true');p.add_argument('--matched-no-mfs',action='store_true');a=p.parse_args()
 def run(name,*args):
  env=os.environ.copy();cad=name in ('route_ecp5.py','route_exact_compare.py') or (name=='compare_polkadot.py' and '--route' in args)
  prefix=env.get('XCAL_CAD_PATH' if cad else 'XCAL_HOST_PATH')
  if prefix:env['PATH']=prefix+os.pathsep+env['PATH']
  subprocess.run([sys.executable,str(ROOT/'tools'/name),*args],cwd=ROOT,env=env,check=True)
 run('check_refinement.py')
 run('test_acc_axi.py');run('test_mycpu_peripheral.py');run('test_mmio_apps.py')
 run('test_polkadot.py');run('compare_polkadot.py');run('test_polkadot_heat.py')
 if a.physical:
  run('route_ecp5.py','--mode','acc');run('route_ecp5.py','--mode','fma');run('compare_polkadot.py','--route')
 if a.matched_no_mfs:
  run('route_exact_compare.py','--mode','acc');run('route_exact_compare.py','--mode','polkadot')
 run('archive_physical.py');run('render_hardware_results.py');run('render_refinement_results.py');run('check_hardware.py')
if __name__=='__main__':main()
