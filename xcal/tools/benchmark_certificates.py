#!/usr/bin/env python3
"""Clock the complete public verifier, including validation and outward bounds.

This compares two backends of the SAME API, not a new best-software ranking.
The broader exact-software ranking is in benchmark_residuals.py.
"""
import json,os,struct,subprocess,zipfile
from fractions import Fraction
from optimized_common import ROOT,run_core,sha
from test_file_workflow import read_problem,values,exact_bounds


def main():
    out=ROOT/'results/ecosystem';files=[];runs=[]
    reference=json.loads((out/'files.json').read_text())
    cc=os.environ.get('RISCV_CC','riscv-none-elf-gcc')
    for name in ('1138_bus','thermal1','bcsstk18'):
        build=ROOT/'build/ecosystem/certificates'/name;build.mkdir(parents=True,exist_ok=True)
        data=ROOT/f'build/sparse/{name}.xcsr';sol=ROOT/f'build/ecosystem/files/{name}_host.mtx'
        n,row,col,val,b=read_problem(data);x=values(sol)
        header=build/'certificate_data.h';code=[f'#define DIMENSION {n}u']
        for kind,label,seq in [('size_t','row',row),('size_t','column',col),('double','value',val),('double','rhs',b),('double','solution',x)]:
            code.append(f'static const {kind} {label}[]={{'+','.join(v.hex() if isinstance(v,float) else str(v) for v in seq)+'};')
        header.write_text('\n'.join(code)+'\n');files.extend([data,sol,header])
        ref=next(r['result'] for r in reference['runs'] if r['label']==name+'_host_verify')
        expected=struct.pack('<IIddI',n,0,ref['residual_inf_upper'],ref['backward_error_upper'],ref['worst_row'])
        exact_residual,exact_backward=exact_bounds(data,x)
        for mode in ('native','software'):
            elf=build/(mode+'.elf');output=build/(mode+'.bin')
            cmd=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin',
                 '-fno-stack-protector','-ffunction-sections','-fdata-sections','-ffp-contract=off','-fno-fast-math',
                 '-Iinclude','-I'+str(build),'-nostdlib','-Wl,--gc-sections','-T','examples/large_linker.ld']
            if mode=='native':cmd+=['-DXCAL_DOT_NATIVE=1']
            cmd+=['examples/start.S','examples/certificate_bench.c','src/xc_verify.c','src/xc_acc.c',
                  'src/xc_memory.c','src/xc_fp_runtime.S','-lgcc','-o',str(elf)]
            subprocess.run(cmd,cwd=ROOT,check=True)
            report=run_core('signfill' if mode=='native' else 'fpu',elf,output,timeout=7200)
            assert output.read_bytes()==expected,(name,mode,'Certificate differs from public CLI')
            _,status,residual,backward,worst=struct.unpack('<IIddI',output.read_bytes())
            assert status==0 and Fraction(residual)>=exact_residual and Fraction(backward)>=exact_backward and backward<=1e-8
            report.update(matrix=name,backend=mode,result=ref,build_command=cmd,
                          elf=elf.relative_to(ROOT).as_posix(),output=output.relative_to(ROOT).as_posix())
            runs.append(report);files.extend([elf,output,output.with_suffix('.log')])
            print('CLOCKED_CERTIFICATE_PASS',name,mode,report['cycles'],flush=True)
    archive=out/'certificates.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    sources=['examples/certificate_bench.c','examples/start.S','examples/large_linker.ld','src/xc_verify.c','src/xc_acc.c',
             'src/xc_memory.c','src/xc_fp_runtime.S','include/xc_verify.h','tools/benchmark_certificates.py',
             'tools/test_file_workflow.py','tools/optimized_common.py','tools/test_core.py']
    result={'passed':True,'runs':runs,'archive_sha256':sha(archive),'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
            'sources':{p:sha(ROOT/p) for p in sources},
            'scope':'Whole public certificate API on matched clocked RV32/CVFPU. Includes CSR validation, both exact sums, directed rounding, scalar division, upper-step and output. Comparison is the same API software backend, not the strongest external exact algorithm.'}
    (out/'certificates.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()
