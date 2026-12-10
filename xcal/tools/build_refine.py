#!/usr/bin/env python3
"""Build eight freestanding applications, with/without CUSTOM-1."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--cases',default='0,1,2,3,4,5,6,7');p.add_argument('--xsum',action='store_true');p.add_argument('--fma',action='store_true');a=p.parse_args()
 cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc');out=ROOT/'build/refine';out.mkdir(exist_ok=True)
 flags=['-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-fno-stack-protector',
   '-ffunction-sections','-fdata-sections','-ffp-contract=off','-Iinclude','-nostdlib','-Wl,--gc-sections',
   '-T','examples/linker.ld','-DXCAL_TARGET=1']
 rows=[];modes=[('software',0,0),('native',1,0),('sequential',0,1),('neumaier',0,2)]
 if a.xsum or a.fma:
  manifest=json.loads((ROOT/'vendor/xsum/manifest.json').read_text())
  for row in manifest['files']:
   assert hashlib.sha256((ROOT/'vendor/xsum'/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
  modes += [('xsum_small',0,3),('xsum_large',0,4)]
  # Allow builtin memcpy/memset optimization in the competitor, matching its
  # normal -O3 build. The target still links only our freestanding runtime.
  subprocess.run([cc,*flags,'-fbuiltin','-Ivendor/xsum','-c','vendor/xsum/xsum.c','-o',str(out/'xsum.o')],cwd=ROOT,check=True)
 if a.fma:modes += [('fma',0,5),('fma_xsum',0,6)]
 for case in map(int,a.cases.split(',')):
  for mode,native,approx in modes:
   elf=out/f'app{case}_{mode}.elf'
   cmd=[cc,*flags,f'-DBENCH_CASE={case}',f'-DXCAL_DOT_NATIVE={native}',
     *([f'-DXCAL_BENCH_REDUCTION={approx}'] if approx else []),'examples/start.S',
     'examples/refine_bench.c','src/xc_vector.c','src/xc_acc.c','src/xcalculus.c','src/xcal_ref.c','src/xc_memory.c',
     *(['-Ivendor/xsum',('tools/fma_adapter.c' if approx>=5 else 'tools/xsum_adapter.c'),str(out/'xsum.o')] if approx>=3 else []),
     'build/libxc_math_rv32.a','-lgcc','-o',str(elf)]
   subprocess.run(cmd,cwd=ROOT,check=True)
   rows.append({'case':case,'mode':mode,'native':bool(native),'elf':elf.name,'sha256':hashlib.sha256(elf.read_bytes()).hexdigest(),'command':cmd})
 result={'compiler':subprocess.check_output([cc,'--version'],text=True).splitlines()[0],'builds':rows}
 (ROOT/'results/refine/build.json').write_text(json.dumps(result,indent=2)+'\n')
 print('Built',len(rows),'RV32IM ELFs')
if __name__=='__main__':main()
