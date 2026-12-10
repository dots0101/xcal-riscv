#!/usr/bin/env python3
"""Build native CPU RTL simulators, without requiring GNU make."""
import argparse,hashlib,json,os,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--only');a=p.parse_args()
 tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
 cxx=os.environ.get('CXX','g++');vroot=os.environ.get('VERILATOR_ROOT')
 if not vroot:raise SystemExit('Set VERILATOR_ROOT to the Verilator share directory')
 include=Path(vroot)/'include';rows=[]
 for label,enabled,umac in [('0',0,0),('1',1,0),('umac',0,1),('fma',0,0)]:
  if a.only and label!=a.only:continue
  directory=ROOT/f'build/refine/verilated_{label}';directory.mkdir(parents=True,exist_ok=True)
  sources=[ROOT/'rtl/xcal_unit.sv',ROOT/'rtl/xcal_umac_unit.sv',ROOT/'rtl/xc_acc_unit.sv',ROOT/'rtl/rv32_xcal_core.sv']
  extra=[]
  if label=='fma':
   from cvfpu_sources import sources as fp_sources,options as fp_options
   sources=fp_sources(ROOT)+sources;extra=fp_options(ROOT)+['-GENABLE_FMA=1']
  cmd=[tool,'--cc','--top-module','rv32_xcal_core','--prefix','Vcore','--Mdir',str(directory),
    '-Wno-fatal',f'-GENABLE_XACC={enabled}',f'-GXCAL_UMAC_ONLY={umac}',*extra,*map(str,sources)]
  with (directory/'generate.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
  exe=ROOT/f'build/refine/vcore_{label}';exe=exe.with_suffix('.exe') if os.name=='nt' else exe
  cpp=sorted(directory.glob('*.cpp'))
  cmd=[cxx,'-std=c++17','-O3','-pthread','-I'+str(directory),'-I'+str(include),'-I'+str(include/'vltstd'),
    str(ROOT/'tools/verilator_core.cpp'),*map(str,cpp),str(include/'verilated.cpp'),str(include/'verilated_threads.cpp'),'-o',str(exe)]
  with (directory/'build.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
  rows.append({'acc_enabled':bool(enabled),'umac_only':bool(umac),'executable':exe.name,'sha256':hashlib.sha256(exe.read_bytes()).hexdigest()});print('built',exe.name,flush=True)
 result={'verilator':subprocess.check_output([tool,'--version'],text=True).strip(),'cxx':subprocess.check_output([cxx,'--version'],text=True).splitlines()[0],
  'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*sources,ROOT/'tools/verilator_core.cpp']},'builds':rows}
 (ROOT/'results/refine/verilator_build.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
