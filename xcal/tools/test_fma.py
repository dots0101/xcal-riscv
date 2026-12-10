#!/usr/bin/env python3
"""Independent exact-rational validation of the upstream FMA CPU adapter."""
import hashlib,json,os,random,struct,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_acc import oracle,bits
def main():
 rng=random.Random(0xcf64);edge=[0,1,1<<63,0xfffffffffffff,0x10000000000000,bits(1),bits(-1),bits(1e308),bits(-1e308),0x7ff0000000000000,0xfff0000000000000,0x7ff0000000000001,0x7ff8000000000000]
 cases=[(a,b,c) for a in edge for b in edge for c in [0,bits(1),bits(-1)]]
 cases += [tuple(rng.getrandbits(64) for _ in range(3)) for i in range(1000)]
 dots=[]
 for i in range(120):
  if i<60:row=[(bits(rng.uniform(-10,10)),bits(rng.uniform(-10,10))) for j in range(8)]
  else:row=[(rng.getrandbits(64),rng.getrandbits(64)) for j in range(8)]
  dots.append(row)
 dots += [[(bits(1e300),bits(1e300)),(bits(1),bits(1)),(bits(-1e300),bits(1e300))]+[(0,0)]*5,
   [(1,bits(.5))]*8,[(bits(-0.),bits(1))]*8]
 table=lambda rows:',\n'.join('{'+','.join(f'UINT64_C(0x{x:016x})' for x in row)+'}' for row in rows)
 source=ROOT/'build/refine/fma_validation.c'
 source.write_text('''#include "xc_fma.h"
#include "target_io.h"
extern double xc_fma_dot(const double*,ptrdiff_t,const double*,ptrdiff_t,size_t);
static volatile const uint64_t triples[][3]={'''+table(cases)+'''};
static volatile const uint64_t dots[][16]={'''+table([[v for pair in d for v in pair] for d in dots])+'''};
static uint32_t output[sizeof(triples)/sizeof(triples[0])*3+sizeof(dots)/sizeof(dots[0])*2];
int main(void){unsigned k=0;
 for(unsigned i=0;i<sizeof(triples)/sizeof(triples[0]);++i){xc_fma_clear();xc_fma_set(triples[i][2]);xc_fma_product(triples[i][0],triples[i][1]);uint64_t r=xc_fma_read();output[k++]=r;output[k++]=r>>32;output[k++]=xc_fma_flags();}
 for(unsigned i=0;i<sizeof(dots)/sizeof(dots[0]);++i){double x[8],y[8];for(unsigned j=0;j<8;++j){x[j]=xc_bits_double(dots[i][2*j]);y[j]=xc_bits_double(dots[i][2*j+1]);}uint64_t r=xc_double_bits(xc_fma_dot(x,1,y,1,8));output[k++]=r;output[k++]=r>>32;}
 return target_write(output,k*4)==k*4?0:1;}
''')
 elf=source.with_suffix('.elf');binary=source.with_suffix('.bin');report=ROOT/'results/refine/fma_cpu.json'
 cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
 cmd=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-ffp-contract=off','-ffunction-sections','-fdata-sections','-Iinclude','-Ivendor/xsum','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld','-DXCAL_BENCH_REDUCTION=6','examples/start.S',str(source),'src/xc_acc.c','src/xc_memory.c','tools/fma_adapter.c','build/refine/xsum.o','-lgcc','-o',str(elf)]
 subprocess.run(cmd,cwd=ROOT,check=True,capture_output=True)
 subprocess.run([sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator','verilator','--enable-fma','--json',str(report),'--stdout-out',str(binary)],check=True,capture_output=True)
 raw=binary.read_bytes();offset=0
 for i,(a,b,c) in enumerate(cases):
  got=struct.unpack_from('<QI',raw,offset);offset+=12;want=oracle([(a,b),(c,bits(1))],0)
  assert got==want,(i,tuple(hex(x) for x in (a,b,c)),got,want)
 for i,row in enumerate(dots):
  got=struct.unpack_from('<Q',raw,offset)[0];offset+=8;want=oracle(row,0)[0]
  assert got==want,('dot',i,hex(got),hex(want))
 assert offset==len(raw)
 result={'passed':True,'fma_cases':len(cases),'guarded_exact_dot_cases':len(dots),'seed':'0xcf64','oracle':'Python Fraction and IEEE binary64 bit patterns; RNE values and five exception bits',
  'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['rtl/xc_fma_unit.sv','include/xc_fma.h','tools/fma_adapter.c','rtl/rv32_xcal_core.sv']},'cpu':json.loads(report.read_text())}
 (ROOT/'results/refine/fma_validation.json').write_text(json.dumps(result,indent=2)+'\n');print('PASS',len(cases),'FMA triples;',len(dots),'guarded exact dots')
if __name__=='__main__':main()
