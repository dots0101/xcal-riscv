#!/usr/bin/env python3
"""Full-application alternatives: ordinary FMA and filtered exact reduction."""
import argparse,json,math,os,struct,subprocess
from fractions import Fraction
from pathlib import Path
from optimized_common import ROOT,run_core,sha

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--kind',choices=['plain','fpe'],required=True)
    ap.add_argument('--length',type=int,choices=[1,2,4,8],default=1);a=ap.parse_args()
    out=ROOT/'results/optimized';build=ROOT/'build/optimized/applications'
    name='1138_bus_'+('plain_fma' if a.kind=='plain' else f'lazy_fpe{a.length}')
    baseline=json.loads((ROOT/'results/sparse/fma_build.json').read_text())
    for p,digest in baseline['sources'].items():assert sha(ROOT/p)==digest,p
    cmd=baseline['command'].copy();cmd[0]=os.environ.get('RISCV_CC',cmd[0])
    elf=build/f'{name}.elf';binary=build/f'{name}.bin';cmd[cmd.index('-o')+1]=str(elf)
    cmd.insert(cmd.index('-lgcc'),'src/xc_fp_runtime.S')
    if a.kind=='plain':cmd[cmd.index('-DXCAL_BENCH_REDUCTION=6')]='-DXCAL_BENCH_REDUCTION=5'
    else:
        cmd[cmd.index('tools/fma_adapter.c')]='tools/fpe_lazy_adapter.c'
        cmd.insert(1,f'-DXCAL_FPE_LENGTH={a.length}')
    subprocess.run(cmd,cwd=ROOT,check=True)
    row=run_core('fpu',elf,binary,timeout=3600)
    raw=binary.read_bytes();n,status,iters,reserved=struct.unpack_from('<4I',raw)
    assert n==1138 and status==0 and reserved==0 and len(raw)==24+n*8
    values=struct.unpack_from(f'<{n}d',raw,24);assert all(math.isfinite(v) for v in values)
    data=(ROOT/'build/sparse/1138_bus.xcsr').read_bytes();dim,nnz=struct.unpack_from('<II',data,8);assert dim==n
    ptr=struct.unpack_from(f'<{n+1}I',data,16);offset=16+4*(n+1)
    col=struct.unpack_from(f'<{nnz}I',data,offset);offset+=4*nnz
    val=struct.unpack_from(f'<{nnz}d',data,offset);offset+=8*nnz
    b=struct.unpack_from(f'<{n}d',data,offset);fx=list(map(Fraction,values))
    residual=[float(Fraction(b[i])-sum((Fraction(val[k])*fx[col[k]] for k in range(ptr[i],ptr[i+1])),Fraction())) for i in range(n)]
    relative=math.hypot(*residual)/math.hypot(*b);assert relative<=1e-8
    same=raw==(ROOT/'build/sparse/target_solution.bin').read_bytes()
    if a.kind=='fpe':assert same,'Exact filtered reduction changed the full solution'
    row.update({'kind':a.kind,'expansion_length':a.length if a.kind=='fpe' else None,
      'full_solution_bit_match':same,'complete_solution_values':n,'iterations':iters,
      'relative_true_residual_exact':relative,'build_command':cmd,
      'sources':{**baseline['sources'],'src/xc_fp_runtime.S':sha(ROOT/'src/xc_fp_runtime.S'),
         'tools/fpe_lazy_adapter.c':sha(ROOT/'tools/fpe_lazy_adapter.c'),'tools/benchmark_lazy_fpe.py':sha(Path(__file__))},
      'numerical_contract':'RNE exact product sum, including guarded full-range fallback' if a.kind=='fpe' else 'Ordinary sequential binary64 FMA; not exact-product-sum semantics'})
    (out/f'{name}.json').write_text(json.dumps(row,indent=2)+'\n')
    print('REDUCTION_CANDIDATE_PASS',a.kind,row['cycles'],iters,relative,same,flush=True)
if __name__=='__main__':main()
