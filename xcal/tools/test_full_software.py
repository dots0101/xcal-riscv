#!/usr/bin/env python3
"""Complete large engineering solves using standard RV32IMFD software only."""
import json,os,re,subprocess,time,zipfile
from pathlib import Path
from fractions import Fraction
from test_file_workflow import ROOT,values,binary,exact_bounds,sha

def main():
    build=ROOT/'build/ecosystem/full_software';build.mkdir(parents=True,exist_ok=True)
    out=Path(os.environ.get('XCAL_ECOSYSTEM_RESULTS',ROOT/'results/ecosystem'));runner=ROOT/'build/ecosystem'/('xcal-rv32.exe' if os.name=='nt' else 'xcal-rv32')
    elf=ROOT/'build/library-rv32-software/xcal.elf';files=[elf];rows=[]
    for name,mode in (('thermal1','ic0'),('bcsstk18','jacobi')):
        data=ROOT/f'build/sparse/{name}.xcsr';solution=build/(name+'.mtx')
        stdout=build/(name+'.stdout');stderr=build/(name+'.stderr')
        cmd=[str(runner),str(elf),'solve',str(data),str(solution),mode,'1e-8'];start=time.monotonic()
        with stdout.open('wb') as f,stderr.open('wb') as e:r=subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=e,timeout=7200)
        elapsed=time.monotonic()-start;assert r.returncode==0,(r.returncode,stdout.read_text(),stderr.read_text())
        report=json.loads(stdout.read_text());assert report['certificate_passed']
        host=ROOT/f'build/ecosystem/files/{name}_host.mtx'
        assert binary(values(solution))==binary(values(host)),'Complete solution differs from host'
        residual,backward=exact_bounds(data,values(solution))
        assert Fraction(report['residual_inf_upper'])>=residual and Fraction(report['backward_error_upper'])>=backward
        log=stderr.read_text();m=re.search(r'instructions=(\d+)',log);assert m
        assert 'reads=0 writes=0' in log,'Software control unexpectedly used the accelerator'
        rows.append({'matrix':name,'result':report,'instructions':int(m[1]),'host_seconds':elapsed,
                     'command':cmd,'solution':solution.relative_to(ROOT).as_posix(),'all_values_bit_match':True})
        files.extend([data,solution,stdout,stderr]);print('FULL_STANDARD_RV32_PASS',name,report,flush=True)
    archive=out/'full_software.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    sources=['CMakeLists.txt','cmake/rv32.cmake','examples/xcal_tool.c','src/xc_certified.c','src/xc_verify.c',
             'src/xc_sparse.c','src/xc_acc.c','include/xc_verify.h','integrations/rv32emu/start.S',
             'integrations/rv32emu/syscalls.c','integrations/rv32emu/linker.ld','tools/test_full_software.py']
    result={'passed':True,'runs':rows,'runner_sha256':sha(runner),'sources':{p:sha(ROOT/p) for p in sources},
            'archive_sha256':sha(archive),'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
            'scope':'Full standard RV32IMFD execution in official rv32emu, software exact reductions, no device accesses'}
    (out/'full_software.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
