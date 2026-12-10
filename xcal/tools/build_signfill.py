#!/usr/bin/env python3
"""Build matched CVFPU scalar cores with and without cached exact reductions."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path
from cvfpu_sources import sources as old_sources,options
ROOT=Path(__file__).resolve().parents[1]

def source_set(mode):
    build=ROOT/f'build/optimized/{mode}';build.mkdir(parents=True,exist_ok=True)
    original=ROOT/'rtl/rv32_xcal_core.sv'
    core=build/'rv32_xcal_core.sv'
    content=original.read_text().replace('xc_fma_unit unit(','xc_fp_unit unit(')
    if mode in ('cached','signfill'):content=content.replace('xc_acc_unit unit(',('xc_acc_v4_unit' if mode=='signfill' else 'xc_acc_v2_unit')+' unit(')
    core.write_text(content)
    extra=ROOT/'vendor/cvfpu_extra'
    fpfiles=old_sources(ROOT)[:-1]
    fpfiles += sorted(extra.glob('vendor/opene906/**/*.v'))+sorted(extra.glob('vendor/openc910/**/*.v'))
    fpfiles += [extra/'src/fpnew_divsqrt_th_64_multi.sv',ROOT/'rtl/xc_fp_unit.sv']
    manifest={'upstream':'https://github.com/openhwfoundation/cvfpu',
      'commit':'d50d385226d916ef7fc10c6c629591b5d4be32ef','modifications':'None; LF checkout',
      'files':[{ 'path':p.relative_to(extra).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
               for p in sorted(extra.rglob('*')) if p.is_file() and p.name!='manifest.json']}
    (extra/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=fpfiles+[ROOT/'rtl'/f for f in ['xcal_unit.sv','xcal_umac_unit.sv',
       'xc_acc_v4_unit.sv' if mode=='signfill' else 'xc_acc_v2_unit.sv' if mode=='cached' else 'xc_acc_unit.sv']]+[core]
    return build,paths

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['fpu','acc','cached','signfill'],required=True)
    a=ap.parse_args();build,paths=source_set(a.mode)
    tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
    cmd=[tool,'--cc','--top-module','rv32_xcal_core','--prefix','Vcore','--Mdir',str(build),
       '-Wno-fatal',f'-GENABLE_XACC={int(a.mode!="fpu")}','-GENABLE_FMA=1',*options(ROOT),*map(str,paths)]
    with (build/'generate.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
    include=Path(os.environ['VERILATOR_ROOT'])/'include';exe=build/('core.exe' if os.name=='nt' else 'core')
    cpp=[os.environ.get('CXX','g++'),'-std=c++17','-O3','-pthread','-I'+str(build),'-I'+str(include),'-I'+str(include/'vltstd'),
      str(ROOT/'tools/verilator_core.cpp'),*map(str,sorted(build.glob('*.cpp'))),str(include/'verilated.cpp'),
      str(include/'verilated_threads.cpp'),'-o',str(exe)]
    with (build/'build.log').open('w') as log:subprocess.run(cpp,check=True,stdout=log,stderr=subprocess.STDOUT)
    sources=paths+[ROOT/'rtl/rv32_xcal_core.sv',ROOT/'tools/verilator_core.cpp',Path(__file__)]
    receipt={'mode':a.mode,'commands':[cmd,cpp],'sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
       'sources':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
       'verilator':subprocess.check_output([tool,'--version'],text=True).strip(),
       'cxx':subprocess.check_output([cpp[0],'--version'],text=True).splitlines()[0]}
    out=ROOT/'results/optimized';out.mkdir(parents=True,exist_ok=True)
    (out/f'{a.mode}_build.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('BUILT',a.mode,flush=True)
if __name__=='__main__':main()
