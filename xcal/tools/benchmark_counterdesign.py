#!/usr/bin/env python3
"""Can cheaper scalar gamma arithmetic certify the real engineering cases?"""
import argparse,json,os,re,struct,subprocess,time,zipfile
from fractions import Fraction
from pathlib import Path
from optimized_common import ROOT,run_core,sha
from test_file_workflow import read_problem,values,exact_bounds

METHODS={
    'interval':('tools/interval_verifier.c','xc_verify_interval',False),
    'gamma':('tools/gamma_verifier.c','xc_verify_gamma',True),
    'adaptive':('src/xc_verify_adaptive.c','xc_verify_solution_adaptive',True),
    'adaptive_coarse':('src/xc_verify_adaptive.c','xc_verify_solution_adaptive',True),
}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--method',choices=METHODS,default='adaptive')
    p.add_argument('--platform',choices=('clocked','isa'),default='clocked')
    p.add_argument('--runner',type=Path)
    a=p.parse_args(argv);source,symbol,stream=METHODS[a.method]
    label=a.method+('_isa' if a.platform=='isa' else '')
    out=ROOT/'results/v5';out.mkdir(parents=True,exist_ok=True);runs=[];files=[]
    cc=os.environ.get('RISCV_CC','riscv-none-elf-gcc')
    sources=['examples/certificate_counterdesign.c',source,'tools/benchmark_counterdesign.py',
             'src/xc_verify.c','src/xc_acc.c','src/xc_memory.c','src/xc_fp_runtime.S',
             'include/xc_verify.h','include/xc_acc.h','include/xc_fma.h',
             'tools/optimized_common.py','tools/test_file_workflow.py']
    if a.method.startswith('adaptive'):sources.append('include/xc_verify_adaptive.h')
    source_hashes={p:sha(ROOT/p) for p in sources}
    for name in ('1138_bus','thermal1','bcsstk18'):
        build=ROOT/'build/v5'/label/name;build.mkdir(parents=True,exist_ok=True)
        data=ROOT/f'build/sparse/{name}.xcsr';sol=ROOT/f'build/ecosystem/files/{name}_host.mtx'
        n,row,col,val,b=read_problem(data);x=values(sol);header=build/'certificate_data.h'
        code=[f'#define DIMENSION {n}u']
        for kind,array_name,seq in [('size_t','row',row),('size_t','column',col),('double','value',val),('double','rhs',b),('double','solution',x)]:
            code.append(f'static const {kind} {array_name}[]={{'+','.join(v.hex() if isinstance(v,float) else str(v) for v in seq)+'};')
        header.write_text('\n'.join(code)+'\n');elf=build/(label+'.elf');output=build/(label+'.bin')
        cmd=[cc,'-std=c11','-O3','-march='+('rv32imfd' if a.platform=='isa' else 'rv32im'),'-mabi=ilp32','-ffreestanding','-fno-builtin','-fno-stack-protector',
             *(['-DXCAL_CVFPU_STREAM=1'] if stream and a.platform=='clocked' else []),
             *(['-DXCAL_DISABLE_TIGHTER_BOUND=1'] if a.method=='adaptive_coarse' else []),
             '-DXCAL_VERIFY_FUNCTION='+symbol,'-ffunction-sections','-fdata-sections','-ffp-contract=off','-fno-fast-math','-Iinclude','-I'+str(build),'-nostdlib',
             '-Wl,--gc-sections','-T','examples/large_linker.ld','examples/start.S','examples/certificate_counterdesign.c',
             source,'src/xc_verify.c','src/xc_acc.c','src/xc_memory.c',*(['src/xc_fp_runtime.S'] if a.platform=='clocked' else []),'-lgcc','-o',str(elf)]
        subprocess.run(cmd,cwd=ROOT,check=True)
        if a.platform=='clocked':result=run_core('fpu',elf,output,timeout=7200)
        else:
            runner=(a.runner or ROOT/'build/ecosystem'/('xcal-rv32.exe' if os.name=='nt' else 'xcal-rv32')).resolve()
            command=[str(runner),str(elf)];start=time.monotonic()
            with output.open('wb') as f,output.with_suffix('.log').open('wb') as e:
                process=subprocess.run(command,stdout=f,stderr=e,timeout=7200)
            assert process.returncode==0,output.with_suffix('.log').read_text()
            log=output.with_suffix('.log').read_text();count=re.search(r'instructions=(\d+)',log)
            assert count and 'reads=0 writes=0' in log
            result={'passed':True,'instructions':int(count[1]),'command':command,
                    'simulation_host_seconds':time.monotonic()-start,'runner_sha256':sha(runner),
                    'elf_sha256':sha(elf),'stdout_sha256':sha(output),'mmio_reads':0,'mmio_writes':0}
        count,status,residual,backward,worst,fallback=struct.unpack('<IIddII',output.read_bytes())
        exact_residual,exact_backward=exact_bounds(data,x)
        assert count==n and status==0 and Fraction(residual)>=exact_residual and Fraction(backward)>=exact_backward
        assert backward<=1e-8 and worst<n
        result.update(matrix=name,exact_fallback=bool(fallback),residual_inf_upper=residual,backward_error_upper=backward,
                      worst_row=worst,build_command=cmd,elf=elf.relative_to(ROOT).as_posix(),output=output.relative_to(ROOT).as_posix())
        runs.append(result);files.extend([data,sol,header,elf,output,output.with_suffix('.log')]);print('CERTIFICATE_COUNTERDESIGN_PASS',label,name,result.get('cycles',result.get('instructions')),'fallback',fallback,flush=True)
    archive=out/(label+'_applications.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    result={'passed':True,'runs':runs,'sources':source_hashes,'archive_sha256':sha(archive),
            'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
            'method':a.method,'platform':a.platform,'contract':'Conservative backward-error certificate <=1e-8, rather than identical exact residual bits. Scalar enclosure; existing exact software fallback. Clocked runs use the same CPU and scalar CVFPU; ISA runs use standard RV32IMFD. No exact accelerator.'}
    (out/(label+'_applications.json')).write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
