#!/usr/bin/env python3
"""Validate and time expansion-length candidates before full applications."""
import json,os,random,struct,subprocess,sys
from pathlib import Path
from optimized_common import ROOT,run_core,sha
sys.path.insert(0,str(ROOT/'tests'))
from test_acc import bits,oracle

def main():
    rng=random.Random(0xf9e64);rows=[]
    for n in (0,1,2,3,7,16,31,64,129):
        for case in range(12):
            pairs=[(bits(rng.uniform(-10,10)),bits(rng.uniform(-10,10))) for _ in range(n)]
            rows.append(pairs)
            if n>1:
                cancel=pairs[:-1]+[(a^(1<<63),b) for a,b in pairs[:-1]]+pairs[-1:]
                rng.shuffle(cancel);rows.append(cancel)
        rows.append([(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(n)])
    rows += [[(bits(1e300),bits(1e300)),(bits(1),bits(1)),(bits(-1e300),bits(1e300))],
             [(1,bits(.5))]*8,[(bits(-0.),bits(1))]*8]
    # EFT exponent guard boundaries, subnormal residuals and long cancellation.
    import math
    for e in (-972,-970,-969,0,969,970,972):
        vals=[(bits(math.ldexp(1+rng.random(),e)),bits(1+rng.random())) for _ in range(32)]
        rows.append(vals+[(x^(1<<63),y) for x,y in vals]+[(bits(1),bits(1))])
    build=ROOT/'build/optimized/fpe_lazy';build.mkdir(parents=True,exist_ok=True)
    flat=[pair for row in rows for pair in row];offsets=[0]
    for row in rows:offsets.append(offsets[-1]+len(row))
    table=',\n'.join('{UINT64_C(0x%016x),UINT64_C(0x%016x)}'%p for p in flat)
    source=build/'validation.c'
    source.write_text('''#include "xc_fma.h"
#include "target_io.h"
extern double xc_fma_dot(const double*,ptrdiff_t,const double*,ptrdiff_t,size_t);
static const uint64_t inputs[][2]={'''+table+'''};
static const unsigned offsets[]={'''+','.join(map(str,offsets))+'''};
static uint64_t output[sizeof(offsets)/sizeof(offsets[0])-1];
int main(void){double x[257],y[257];for(unsigned i=0;i<sizeof(output)/sizeof(output[0]);++i){
 unsigned start=offsets[i],n=offsets[i+1]-start;if(n>257)return 2;
 for(unsigned j=0;j<n;++j){x[j]=xc_bits_double(inputs[start+j][0]);y[j]=xc_bits_double(inputs[start+j][1]);}
 output[i]=xc_double_bits(xc_fma_dot(x,1,y,1,n));
 }return target_write(output,sizeof(output))==sizeof(output)?0:1;}
''')
    reports=[];cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
    want=b''.join(struct.pack('<Q',oracle(pairs,0)[0]) for pairs in rows)
    for length in (0,1,2,4,8):
        adapter='tools/fpe_lazy_adapter.c' if length else 'tools/fma_adapter.c'
        elf=build/f'fpe{length}.elf';binary=elf.with_suffix('.bin')
        cmd=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-ffp-contract=off',
         '-ffunction-sections','-fdata-sections','-Iinclude','-Ivendor/xsum','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld',
         '-DXCAL_BENCH_REDUCTION=6',f'-DXCAL_FPE_LENGTH={length}',
         'examples/start.S',str(source),'src/xc_acc.c','src/xc_memory.c','src/xc_fp_runtime.S',adapter,'build/refine/xsum.o','-lgcc','-o',str(elf)]
        subprocess.run(cmd,cwd=ROOT,check=True)
        row=run_core('fpu',elf,binary,limit=500000000,timeout=600)
        assert binary.read_bytes()==want,('FPE exact-value mismatch',length)
        row.update({'expansion_length':length,'oracle_cases':len(rows),'all_values_exact':True,'build_command':cmd})
        reports.append(row);print('FPE_PASS',length,row['cycles'],flush=True)
    result={'passed':True,'oracle_cases':len(rows),'runs':reports,'sources':{p:sha(ROOT/p) for p in
      ['tools/fpe_lazy_adapter.c','tools/fma_adapter.c','src/xc_acc.c','src/xc_fp_runtime.S','tools/test_fpe_lazy.py']},
      'boundary':'Scalar ExBLAS-style filtering adaptation + upstream xsum; not an upstream ExBLAS AVX benchmark. Values RNE, not a full exception-flag comparison.'}
    (ROOT/'results/optimized/fpe_lazy_validation.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
