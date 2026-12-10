#!/usr/bin/env python3
"""Independent exact-rational checks for custom binary64 ABI operations."""
import argparse,json,math,os,random,struct,subprocess,sys
from fractions import Fraction
from pathlib import Path
from optimized_common import ROOT,run_core,sha
sys.path.insert(0,str(ROOT/'tests'))
from test_acc import oracle,bits,number
QNAN=0x7ff8000000000000
INF=0x7ff0000000000000
SIGN=1<<63

def expected(kind,aa,bb):
    if kind==0:return oracle([(aa,bits(1)),(bb,bits(1))],0)
    if kind==1:return oracle([(aa,bits(1)),(bb^SIGN,bits(1))],0)
    if kind==2:return oracle([(aa,bb)],0)
    a,b=number(aa),number(bb)
    relevant=[aa] if kind==4 else [aa,bb]
    if any(math.isnan(number(x)) for x in relevant):
        return QNAN,16 if any(math.isnan(number(x)) and not x&(1<<51) for x in relevant) else 0
    if kind==3:
        sign=(aa^bb)&SIGN
        if (not a and not b) or (math.isinf(a) and math.isinf(b)):return QNAN,16
        if math.isinf(a):return sign|INF,0
        if not b:return sign|INF,8
        if math.isinf(b) or not a:return sign,0
        exact=Fraction.from_float(a)/Fraction.from_float(b)
        try:rounded=float(exact)
        except OverflowError:return sign|INF,5
        if Fraction.from_float(rounded)==exact:return bits(rounded),0
        return bits(rounded),1|(2 if abs(rounded)<sys.float_info.min else 0)
    if a<0:return QNAN,16
    if not a or math.isinf(a):return aa,0
    exact=Fraction.from_float(a)
    # Host sqrt only supplies a seed. Rational comparisons find the adjacent
    # representable bracket and select against the exact squared midpoint.
    lo=bits(math.sqrt(a))
    square=lambda k:Fraction.from_float(number(k))**2
    while square(lo)>exact:lo-=1
    while square(lo+1)<=exact:lo+=1
    if square(lo)==exact:return lo,0
    midpoint=(Fraction.from_float(number(lo))+Fraction.from_float(number(lo+1)))/2
    if exact>midpoint**2 or (exact==midpoint**2 and lo&1):lo+=1
    return lo,1

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',default='cached');a=ap.parse_args()
    rng=random.Random(0x46503634)
    edges=[0,SIGN,1,SIGN|1,0xfffffffffffff,0x10000000000000,bits(1),bits(-1),bits(2),bits(3),
           bits(sys.float_info.max),bits(-sys.float_info.max),INF,INF|SIGN,INF|1,QNAN]
    pairs=[(x,y) for x in edges for y in edges]+[(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(1200)]
    table=',\n'.join('{UINT64_C(0x%016x),UINT64_C(0x%016x)}'%p for p in pairs)
    build=ROOT/'build/optimized/scalar_test';build.mkdir(parents=True,exist_ok=True)
    source=build/'validation.c'
    source.write_text('''#include "xc_fma.h"
#include "target_io.h"
extern double __adddf3(double,double),__subdf3(double,double),__muldf3(double,double),__divdf3(double,double),xc_fp_sqrt(double,double);
static const uint64_t input[][2]={'''+table+'''};
static uint32_t output[sizeof(input)/sizeof(input[0])*5*3];
int main(void){unsigned k=0;
 for(unsigned op=0;op<5;++op)for(unsigned i=0;i<sizeof(input)/sizeof(input[0]);++i){
  double a=xc_bits_double(input[i][0]),b=xc_bits_double(input[i][1]),r;
  xc_fma_clear();
  switch(op){case 0:r=__adddf3(a,b);break;case 1:r=__subdf3(a,b);break;
   case 2:r=__muldf3(a,b);break;case 3:r=__divdf3(a,b);break;default:r=xc_fp_sqrt(a,b);break;}
  uint64_t v=xc_double_bits(r);output[k++]=v;output[k++]=v>>32;output[k++]=xc_fma_flags();
 }
 return target_write(output,k*4)==k*4?0:1;
}
''')
    elf=source.with_suffix('.elf');binary=source.with_suffix('.bin')
    cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
    cmd=[cc,'-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-ffp-contract=off',
         '-Iinclude','-nostdlib','-T','examples/linker.ld','examples/start.S',str(source),'src/xc_fp_runtime.S','-lgcc','-o',str(elf)]
    subprocess.run(cmd,cwd=ROOT,check=True)
    rows=[]
    for wait in (0,2):
        row=run_core(a.mode,elf,binary,wait=wait,limit=100000000,timeout=180)
        raw=binary.read_bytes();assert len(raw)==len(pairs)*5*12
        offset=0
        for kind in range(5):
            for i,(x,y) in enumerate(pairs):
                got=struct.unpack_from('<QI',raw,offset);offset+=12
                want=expected(kind,x,y)
                assert got==want,(kind,i,hex(x),hex(y),tuple(hex(v) for v in got),tuple(hex(v) for v in want))
        rows.append(row)
    result={'passed':True,'seed':'0x46503634','cases_per_operation':len(pairs),'operations':['add','sub','mul','div','sqrt'],
      'rounding':'RNE; all 5 IEEE exception flags checked','oracle':'Python Fraction; exact squared midpoint for sqrt',
      'cpu_runs':rows,'sources':{p:sha(ROOT/p) for p in ['rtl/xc_fp_unit.sv','src/xc_fp_runtime.S','tools/test_fp_runtime.py']}}
    (ROOT/'results/optimized/scalar_validation.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SCALAR_PASS',5*len(pairs),'cases at each of 2 memory latencies',flush=True)
if __name__=='__main__':main()
