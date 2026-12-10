#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compile included libbf plus the generic MP calculus layer for host/RV32IM."""
import argparse,concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];V=ROOT/'vendor/libbf-2025-06-03'
def run(a):
 p=subprocess.run([str(x) for x in a],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 if p.returncode:raise RuntimeError(' '.join(map(str,a))+'\n'+p.stderr)
 return p.stdout

def build(target,bits,cache=True):
 host=target=='host';native=target=='rv32-xcal';cc=os.environ.get('CC','cc') if host else os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc');ar=os.environ.get('AR','ar') if host else os.environ.get('RISCV_AR','riscv64-unknown-elf-ar')
 suffix='' if cache else '-nocache'
 out=ROOT/'build'/('mp-'+target+suffix);out.mkdir(parents=True,exist_ok=True)
 flags=['-std=c11','-O2','-ffunction-sections','-fdata-sections','-fno-builtin','-ffp-contract=off','-fno-stack-protector','-U__SIZEOF_INT128__','-I'+str(V),'-I'+str(ROOT/'include')]
 if not cache:flags+=['-DXC_MP_CACHE_NODES=0']
 sources=[V/'libbf.c',V/'cutils.c',ROOT/'src/xc_mp.c']
 if not host:
  flags+=['-march=rv32im','-mabi=ilp32','-ffreestanding','-I'+str(V/'target'),'-I'+str(ROOT/'vendor/musl-1.2.5/adapter')]
  sources+=[V/'target/minilibc.c']
  original=(V/'libbf.c').read_text()
  old='return bf_get_int32(pres, a, flags);'
  new='int value; int status = bf_get_int32(&value, a, flags); *pres = value; return status;'
  assert original.count(old)==1
  original=original.replace(old,new)
  if native:
   # Operate on a generated copy: the upstream archive and manifest stay exact.
   # Both halves observe the same three inputs and preserve the unsigned 64-bit
   # product-plus-carry expression, including aliasing and carry propagation.
   flags+=['-DXCAL_NATIVE=1']
   original='#include "xcal.h"\n'+original
   replacements=[
    ('(dlimb_t)taba[i] * (dlimb_t)b + l','xcal_umac64(taba[i], b, l)',2),
    ('(dlimb_t)b1 * (dlimb_t)a + (t >> LIMB_BITS)','xcal_umac64(b1, a, t >> LIMB_BITS)',1),
    ('(dlimb_t)u[k] * mods[j] + r','xcal_umac64(u[k], mods[j], r)',4),
   ]
   for before,after,count in replacements:
    assert original.count(before)==count,(before,original.count(before))
    original=original.replace(before,after)
  patched=out/'libbf_portable.c';patched.write_text(original)
  sources[0]=patched
 objs=[out/(s.stem+'.o') for s in sources]
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  for f in [pool.submit(run,[cc,*flags,'-c',s,'-o',o]) for s,o in zip(sources,objs)]:f.result()
 libname='libxc_mp' if host else 'libxc_mp_rv32_xcal' if native else 'libxc_mp_rv32'
 lib=ROOT/'build'/(libname+('_nocache' if not cache else '')+'.a')
 if lib.exists():lib.unlink()
 run([ar,'rcs',lib,*objs])
 outputs=[]
 for p in bits:
  exe=out/(f'mp_demo_{p}'+('' if host else '.elf'))
  cmd=[cc,*flags,'-DXC_MP_BITS='+str(p),ROOT/'examples/mp_demo.c',lib,'-Wl,--gc-sections','-o',exe]
  if not host:cmd=[cc,*flags,'-DXC_MP_BITS='+str(p),'-nostdlib','-static','-Wl,-T,'+str(ROOT/'examples/linker.ld'),'-Wl,--gc-sections',ROOT/'examples/start.S',ROOT/'examples/mp_demo.c',lib,'-lgcc','-o',exe]
  run(cmd);outputs.append(str(exe.relative_to(ROOT)))
 result={'target':target,'compiler':run([cc,'--version']).splitlines()[0],'precision_bits':bits,'outputs':outputs,'source':'libbf 2025-06-03, archived upstream core + generated portability adapter + local calculus and target support','system_libm_linked':False,'xcal_native':native,'xumac_source_sites':7 if native else 0,'node_cache':cache}
 (ROOT/'results'/f'mp_build_{target}{suffix}.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))

def main():
 a=argparse.ArgumentParser();a.add_argument('--target',choices=['host','rv32','rv32-xcal','both','all'],default='both');a.add_argument('--bits',default='128,256,512');a.add_argument('--no-node-cache',action='store_true',help='Build the measured ablation with XC_MP_CACHE_NODES=0.');p=a.parse_args()
 for item in json.loads((V/'manifest.json').read_text())['files']:
  if hashlib.sha256((V/item['file']).read_bytes()).hexdigest()!=item['sha256']:raise SystemExit('Upstream source changed: '+item['file'])
 for target in (['host','rv32'] if p.target=='both' else ['host','rv32','rv32-xcal'] if p.target=='all' else [p.target]):build(target,[int(x) for x in p.bits.split(',')],not p.no_node_cache)
if __name__=='__main__':main()
