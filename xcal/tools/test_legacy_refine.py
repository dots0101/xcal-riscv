#!/usr/bin/env python3
"""Close the legacy saturation-only and missing strong-sqrt baseline gaps."""
import hashlib,json,math,os,random,struct,subprocess,sys
from pathlib import Path
from test_rtl import reference,rne,FRACTIONS,MIN,MAX
ROOT=Path(__file__).resolve().parents[1]
TEMPLATE='''#include "xcal.h"
#include "xc_math.h"
#include "target_io.h"
static volatile const uint32_t inputs[][5]={INPUTS};
static uint32_t output[sizeof inputs/sizeof inputs[0]];
int main(void){
 for(unsigned i=0;i<sizeof output/sizeof output[0];++i){
  unsigned op=inputs[i][0],fmt=inputs[i][1];int32_t a=inputs[i][2],b=inputs[i][3],c=inputs[i][4];
  if(op==0)output[i]=xcal_mac(a,b,c,fmt);
  else if(op==1)output[i]=xcal_diff(a,b,c,fmt);
  else if(op==2)output[i]=xcal_trap(a,b,c,fmt);
  else if(op==4)output[i]=xcal_umac_lo((uint32_t)a,(uint32_t)b,(uint32_t)c);
  else if(op==5)output[i]=xcal_umac_hi((uint32_t)a,(uint32_t)b,(uint32_t)c);
  else{
#if METHOD==2
   static const unsigned fractions[4]={8,16,24,30};
   uint64_t n=(uint64_t)(uint32_t)a<<fractions[fmt];uint32_t root=(uint32_t)xc_sqrt((double)n);
   while((uint64_t)root*root>n)--root;
   while((uint64_t)(root+1)*(root+1)<=n)++root;
   output[i]=root;
#else
   output[i]=xcal_sqrt((uint32_t)a,fmt);
#endif
  }
 }
 return target_write(output,sizeof output)==sizeof output?0:1;
}
'''
def main():
 rng=random.Random(0x1e9ac7);groups={};cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc');rows=[]
 for name in ('normal','rounding','saturating'):
  vectors=[]
  for fmt,f in enumerate(FRACTIONS):
   for op in range(3):
    for i in range(32):
     if name=='normal':a,b,c=[rng.randint(-(1<<(f-1)),1<<(f-1)) for _ in range(3)]
     elif name=='rounding':
      a=1 if i&1 else -1;b=((1<<(f-1))+(i%5-2)) if op==0 else 0
      c=0 if op==0 else (1<<(f if op==2 else f-1))+(i%5-2)
     else:
      sign=1 if i&1 else -1
      a=MAX;b=MIN if op==1 else MAX
      c=MAX if sign==1 else MIN
      if op==0:b=c
     vectors.append((op,fmt,a,b,c))
  groups[name]=vectors
 vectors=[]
 for fmt,f in enumerate(FRACTIONS):
  for k in [0,1,2,3,15,255,4095,65535]:
   for delta in (-1,0,1):vectors.append((3,fmt,max(0,min(0xffffffff,k*k+delta)),0,0))
  for i in range(40):vectors.append((3,fmt,rng.getrandbits(32),0,0))
 groups['sqrt']=vectors
 edge=[0,1,0x7fffffff,0x80000000,0xfffffffe,0xffffffff]
 groups['umac']=[(op,0,a,b,c) for op in (4,5) for a in edge for b in edge for c in edge]
 groups['umac'] += [(op,0,*[rng.getrandbits(32) for j in range(3)]) for op in (4,5) for i in range(128)]
 for group,vectors in groups.items():
  source=ROOT/f'build/refine/legacy_{group}.c'
  text=',\n'.join('{'+','.join(f'0x{x&0xffffffff:08x}u' for x in row)+'}' for row in vectors)
  source.write_text(TEMPLATE.replace('INPUTS',text))
  oracle=b''.join(struct.pack('<I',reference(*row)) for row in vectors)
  clipped=0
  for op,fmt,a,b,c in vectors:
   if op>=3:continue
   f=FRACTIONS[fmt];wide=a*b+(c<<f) if op==0 else (a-b)*c if op==1 else (a+b)*c
   rounded=rne(wide,f+(op==2));clipped+=rounded<MIN or rounded>MAX
  if group in ('normal','rounding'):assert clipped==0
  if group=='saturating':assert clipped==len(vectors)
  for method in ([0,1,2] if group=='sqrt' else [0,1,3] if group=='umac' else [0,1]):
   mode=['reference','custom','musl_corrected','umac_only'][method];stem=f'legacy_{group}_{mode}'
   elf=ROOT/f'build/refine/{stem}.elf';output=elf.with_suffix('.bin');report=ROOT/f'results/refine/{stem}.json'
   cmd=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-ffp-contract=off',
    '-ffunction-sections','-fdata-sections','-Iinclude','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld',
    f'-DXCAL_NATIVE={int(method in (1,3))}',f'-DMETHOD={method}','examples/start.S',str(source),'src/xcal_ref.c','build/libxc_math_rv32.a','-lgcc','-o',str(elf)]
   built=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True)
   if built.returncode:raise RuntimeError(built.stderr)
   subprocess.run([sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator','verilator','--json',str(report),'--stdout-out',str(output),*(['--umac-only'] if method==3 else [])],check=True,capture_output=True)
   assert output.read_bytes()==oracle,stem
   row=json.loads(report.read_text());row.update(group=group,mode=mode,cases=len(vectors),saturating_cases=clipped,input_sha256=hashlib.sha256(source.read_bytes()).hexdigest());rows.append(row)
   print(stem,row['cycles'],'saturating',clipped,'/',len(vectors),flush=True)
 result={'passed':True,'seed':'0x1e9ac7','formats':list(FRACTIONS),'reference':'Python arbitrary-width integers and math.isqrt',
  'sqrt_competitor':'musl 1.2.5 binary64 sqrt plus integer correction; same exact floor contract',
  'cost_boundary':'ELF start, volatile inputs, operation dispatch, numerical kernel and complete output included','runs':rows}
 (ROOT/'results/refine/legacy_ranges.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
