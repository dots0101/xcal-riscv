#!/usr/bin/env python3
"""Build a bounded MP workload suitable for complete clocked RTL runs."""
import hashlib,json,os,subprocess
from pathlib import Path
from build_mp import build
ROOT=Path(__file__).resolve().parents[1]
def main():
 vendor=ROOT/'vendor/libbf-2025-06-03'
 for item in json.loads((vendor/'manifest.json').read_text())['files']:
  if hashlib.sha256((vendor/item['file']).read_bytes()).hexdigest()!=item['sha256']:raise RuntimeError('Vendor checksum: '+item['file'])
 cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc');rows=[]
 for native in (False,True):
  build('rv32-xcal' if native else 'rv32',[])
  archive=ROOT/'build'/('libxc_mp_rv32_xcal.a' if native else 'libxc_mp_rv32.a')
  for bits in (128,256,512):
   elf=ROOT/f'build/refine/mp{bits}_{"custom" if native else "base"}.elf'
   cmd=[cc,'-std=c11','-O2','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin',
    '-ffunction-sections','-fdata-sections','-U__SIZEOF_INT128__','-Iinclude','-Ivendor/libbf-2025-06-03',
    '-Ivendor/libbf-2025-06-03/target','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld',
    f'-DXC_MP_BITS={bits}','examples/start.S','examples/mp_kernel.c',str(archive),'-lgcc','-o',str(elf)]
   subprocess.run(cmd,cwd=ROOT,check=True);rows.append({'bits':bits,'native':native,'elf':elf.name,'sha256':hashlib.sha256(elf.read_bytes()).hexdigest()})
 (ROOT/'results/refine/mp_kernel_build.json').write_text(json.dumps({'builds':rows},indent=2)+'\n')
 print('Built six bounded MP kernels')
if __name__=='__main__':main()
