#!/usr/bin/env python3
"""Matched-clocked-CPU comparison of complete engineering residual vectors."""
import argparse,json,math,os,struct,subprocess,zipfile
from fractions import Fraction as F
from pathlib import Path
from optimized_common import ROOT,run_core,sha
from test_file_workflow import read_problem,values,binary

def main():
    p=argparse.ArgumentParser();p.add_argument('--matrix',choices=['1138_bus','thermal1','bcsstk18'],required=True)
    a=p.parse_args();name=a.matrix
    build=ROOT/'build/ecosystem/residuals'/name;build.mkdir(parents=True,exist_ok=True)
    out=ROOT/'results/ecosystem';data=ROOT/f'build/sparse/{name}.xcsr'
    preconditioner='jacobi' if name=='bcsstk18' else 'ic0'
    solution=ROOT/f'build/sparse/{name}_xcal_{preconditioner}.mtx'
    n,row,col,val,b=read_problem(data);x=values(solution);assert len(x)==n
    header=build/'residual_data.h'
    code=[f'#define DIMENSION {n}u',f'#define MAX_ROW {max(row[i+1]-row[i] for i in range(n))}u']
    for kind,label,seq in [('size_t','row',row),('size_t','column',col),('double','value',val),('double','rhs',b),('double','solution',x)]:
        code.append(f'static const {kind} {label}[]={{'+','.join(v.hex() if isinstance(v,float) else str(v) for v in seq)+'};')
    header.write_text('\n'.join(code)+'\n')
    fx=list(map(F,x));oracle=[]
    for i in range(n):oracle.append(float(F(b[i])-sum((F(val[k])*fx[col[k]] for k in range(row[i],row[i+1])),F(0))))
    expected=binary(oracle);reference=build/'oracle.bin';reference.write_bytes(expected)
    cc=os.environ.get('RISCV_CC','riscv-none-elf-gcc')
    flags=['-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin',
           '-fno-stack-protector','-ffunction-sections','-fdata-sections','-ffp-contract=off',
           '-Iinclude','-Ivendor/xsum','-I'+str(build),'-nostdlib','-Wl,--gc-sections','-T','examples/large_linker.ld']
    obj=build/'xsum.o';subprocess.run([cc,*flags,'-c','vendor/xsum/xsum.c','-o',str(obj)],cwd=ROOT,check=True)
    rows=[];files=[data,solution,header,reference]
    for method in ('native','software','xsum','fpe1','fpe2','fpe4','fpe8','plain'):
        elf=build/(method+'.elf');output=build/(method+'.bin')
        mode='signfill' if method=='native' else 'fpu'
        defs=['-DXCAL_RESIDUAL_BACKEND='+('1' if method=='native' else '0' if method=='software' else '2')]
        if method=='native':defs+=['-DXCAL_DOT_NATIVE=1']
        extra=[]
        if method.startswith('fpe'):defs+=['-DXCAL_FPE_LENGTH='+method[3:]];extra=['tools/fpe_lazy_adapter.c',str(obj)]
        elif method in ('plain','xsum'):defs+=['-DXCAL_BENCH_REDUCTION='+('5' if method=='plain' else '6')];extra=['tools/fma_adapter.c',str(obj)]
        cmd=[cc,*flags,*defs,'examples/start.S','examples/residual_bench.c','src/xc_acc.c',
             'src/xc_memory.c','src/xc_fp_runtime.S',*extra,'-lgcc','-o',str(elf)]
        subprocess.run(cmd,cwd=ROOT,check=True)
        r=run_core(mode,elf,output,timeout=3600);raw=output.read_bytes();assert len(raw)==8*n
        same=raw==expected
        if method!='plain':assert same,(name,method,'full exact residual differs')
        actual=struct.unpack('<'+str(n)+'d',raw);assert all(map(math.isfinite,actual))
        different=sum(struct.pack('<d',u)!=struct.pack('<d',v) for u,v in zip(actual,oracle))
        false_zero=sum(u==0 and v!=0 for u,v in zip(actual,oracle))
        r.update(matrix=name,method=method,rows=n,nnz=len(col),full_exact_match=same,
                 different_rows=different,false_zero_rows=false_zero,
                 maximum_absolute_error=max(abs(u-v) for u,v in zip(actual,oracle)),build_command=cmd,
                 elf=elf.relative_to(ROOT).as_posix(),output=output.relative_to(ROOT).as_posix())
        rows.append(r);files.extend([elf,output,output.with_suffix('.log')])
        print('RESIDUAL_BENCH_PASS',name,method,r['cycles'],'different',different,'false_zero',false_zero,flush=True)
        (out/(name+'_residual_progress.json')).write_text(json.dumps(rows,indent=2)+'\n')
    # Repeat the leading hardware path with memory backpressure.
    stalled=build/'native_wait2.bin';r=run_core('signfill',build/'native.elf',stalled,wait=2,timeout=3600)
    assert stalled.read_bytes()==expected;r.update(matrix=name,method='native_wait2',rows=n,nnz=len(col),full_exact_match=True,
      elf=(build/'native.elf').relative_to(ROOT).as_posix(),output=stalled.relative_to(ROOT).as_posix())
    rows.append(r);files.extend([stalled,stalled.with_suffix('.log')])
    archive=out/(name+'_residuals.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for file in files:z.write(file,file.relative_to(ROOT).as_posix())
    sources=['examples/residual_bench.c','examples/large_linker.ld','examples/start.S','src/xc_acc.c','src/xc_fp_runtime.S','src/xc_memory.c',
             'tools/fma_adapter.c','tools/fpe_lazy_adapter.c','include/xc_fma.h','include/xc_acc.h','vendor/xsum/xsum.c','vendor/xsum/xsum.h',
             'tools/benchmark_residuals.py','tools/test_file_workflow.py','tools/optimized_common.py','tools/test_core.py']
    native=rows[0]['cycles'];competitors=[r for r in rows if r['method'] not in ('native','native_wait2','plain')]
    fastest=min(competitors,key=lambda r:r['cycles'])
    result={'passed':True,'matrix':name,'runs':rows,'fastest_exact_comparator':fastest['method'],
            'speedup_over_fastest_exact':fastest['cycles']/native,'sources':{p:sha(ROOT/p) for p in sources},
            'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'archive_sha256':sha(archive),
            'contract':'Complete b-A*x, same gathering cost, one RNE after exact products and sum in every row',
            'oracle':'Independent Python Fraction on every original binary64 input',
            'scope':'Clocked RV32IM/CVFPU, identical single-port memory, 16 MiB RAM, zero inserted wait unless stated. Scalar FPE ports, not upstream AVX timing.'}
    (out/(name+'_residuals.json')).write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
