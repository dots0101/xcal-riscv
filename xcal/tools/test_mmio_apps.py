#!/usr/bin/env python3
"""Execute unchanged numerical applications on RV32IM + a real AXI peripheral.

No custom instructions are enabled in this platform. Output is required to be
bit-for-bit equal to the independently validated software-exact applications.
"""
import hashlib,json,os,re,subprocess
from pathlib import Path
from test_core import elf_to_hex
ROOT=Path(__file__).resolve().parents[1]
def main():
 out=ROOT/'build/mmio';out.mkdir(parents=True,exist_ok=True)
 reports=ROOT/'results/axi';reports.mkdir(exist_ok=True)
 cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
 flags=['-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-fno-stack-protector',
  '-ffunction-sections','-fdata-sections','-ffp-contract=off','-Iinclude','-DXCAL_TARGET=1']
 subprocess.run([cc,*flags,'-c','src/xc_acc.c','-o',str(out/'acc.o')],cwd=ROOT,check=True)
 sources=[ROOT/'rtl'/p for p in ['rv32_xcal_core.sv','xc_acc_unit.sv','xc_acc_axi.sv','rv32_xcal_mmio.sv']]
 tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
 with (out/'generate.log').open('w') as log:subprocess.run([tool,'--cc','-Wno-fatal','--top-module','rv32_xcal_mmio','--prefix','Vcore','--Mdir',str(out),*map(str,sources)],check=True,stdout=log,stderr=subprocess.STDOUT)
 include=Path(os.environ['VERILATOR_ROOT'])/'include';exe=out/('mmio.exe' if os.name=='nt' else 'mmio')
 cmd=[os.environ.get('CXX','g++'),'-std=c++17','-O3','-pthread','-I'+str(out),'-I'+str(include),'-I'+str(include/'vltstd'),
  str(ROOT/'tools/verilator_core.cpp'),*map(str,sorted(out.glob('*.cpp'))),str(include/'verilated.cpp'),str(include/'verilated_threads.cpp'),'-o',str(exe)]
 with (out/'build.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
 rows=[]
 for case in range(8):
  elf=out/f'app{case}.elf';image=elf.with_suffix('.hex')
  cmd=[cc,*flags,f'-DBENCH_CASE={case}','-Dxc_dot64=xc_dot64_mmio','examples/start.S','examples/refine_bench.c',
   'src/xc_vector.c','src/xc_acc_mmio.c','src/xcalculus.c','src/xcal_ref.c','src/xc_memory.c',str(out/'acc.o'),
   'build/libxc_math_rv32.a','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld','-lgcc','-o',str(elf)]
  subprocess.run(cmd,cwd=ROOT,check=True);meta=elf_to_hex(elf,image)
  for wait in ([0,3] if case in (0,7) else [0]):
   binary=out/f'app{case}_wait{wait}.bin'
   run=subprocess.run([str(exe),f'+image={image}',f'+output={binary}',f'+memory_wait={wait}','+max_cycles=150000000'],capture_output=True,text=True,timeout=900)
   log=run.stdout+run.stderr;(reports/f'app{case}_wait{wait}.log').write_text(log)
   if run.returncode:raise RuntimeError(log)
   match=re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+)',log);assert match and int(match[1])==0,log
   reference=ROOT/f'build/refine/app{case}_software_rtl.bin'
   assert binary.read_bytes()==reference.read_bytes(),('software/MMIO mismatch',case,wait)
   rows.append({'case':case,'memory_wait':wait,'cycles':int(match[2]),'instret':int(match[3]),'software_bit_match':True,
    'output_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),**meta})
   print('MMIO_APP_PASS',case,'wait',wait,'cycles',match[2],flush=True)
 paths=sources+[ROOT/p for p in ['include/xc_acc_mmio.h','src/xc_acc_mmio.c','src/xc_acc.c','src/xc_vector.c',
  'examples/refine_bench.c','tools/verilator_core.cpp','tools/test_mmio_apps.py']]
 result={'passed':True,'platform':'Xcal RV32IM; all custom opcode decoders disabled; clocked RTL AXI4-Lite slave',
  'comparison':'Bit equality to software exact application output; instruction/data RAM wait variants',
  'sources':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
  'math_archive_sha256':hashlib.sha256((ROOT/'build/libxc_math_rv32.a').read_bytes()).hexdigest(),'runs':rows}
 (reports/'applications.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
