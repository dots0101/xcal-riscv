#!/usr/bin/env python3
"""Verify the published evidence without running archived executables.

Uses the Python standard library. Checks every archived output row against
independent rational arithmetic, as well as source, ELF and log provenance.
"""
import hashlib,io,json,math,re,struct,zipfile
from fractions import Fraction as F
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/ecosystem'

def digest(raw):return hashlib.sha256(raw).hexdigest()
def read_json(name):return json.loads((OUT/(name+'.json')).read_text())
def need(condition,message):
    if not condition:raise AssertionError(message)

def source_checks(report,*,thermal=False):
    snapshots=[OUT/'build_sources.zip',ROOT/'results/optimized/artifacts.zip',ROOT/'results/polkadot/raw.zip']
    for path,want in report.get('sources',{}).items():
        if not path.startswith('build/'):
            raw=(ROOT/path).read_bytes()
            if digest(raw)==want:continue
            from published_adapters import published_adapter
            if published_adapter(path,want) is not None:continue
            # This directory preserves the V4 control. Packaging, replay and
            # accumulator-selection drivers evolved for V5; require their
            # exact frozen bytes below. Numerical/RTL sources remain strict.
            historical_drivers={'cmake/rv32.cmake','CMakeLists.txt','tools/build_ecosystem.py',
                'tools/test_ecosystem.py','tools/run_thermal_ecosystem.py',
                'tools/test_install.py','examples/client.c','tools/reproduce_ecosystem.py',
                'tools/compare_full_hardware.py','tools/test_file_workflow.py',
                'tools/test_full_software.py','tests/test_verify.py','examples/xcal_tool.c'}
            need(path in historical_drivers,f'Current numerical source changed: {path}')
        found=False
        for archive in snapshots:
            with zipfile.ZipFile(archive) as z:
                for member in (path,'sources/'+want+'/'+path):
                    if member in z.namelist() and digest(z.read(member))==want:found=True;break
                if found:break
        need(found,f'Missing pinned generated/historical source: {path}')

def archive_files(name,report):
    path=OUT/(name+'.zip');need(digest(path.read_bytes())==report['archive_sha256'],f'Archive changed: {name}')
    z=zipfile.ZipFile(path)
    for member,want in report.get('artifacts',{}).items():need(digest(z.read(member))==want,member)
    return z

def matrix(raw):
    need(raw[:8]==b'XCSR64\0\1','XCSR header');n,nz=struct.unpack_from('<II',raw,8);at=16
    def take(kind,count):
        nonlocal at
        v=struct.unpack_from('<'+str(count)+kind,raw,at);at+=struct.calcsize(kind)*count;return v
    row,col,val,b=take('I',n+1),take('I',nz),take('d',nz),take('d',n)
    need(at==len(raw) and row[0]==0 and row[-1]==nz,'XCSR size/shape')
    return n,row,col,val,b

def solution(raw):
    lines=[s for s in raw.decode().splitlines() if s.strip() and not s.lstrip().startswith('%')]
    n,m=map(int,lines[0].split());x=[float(v) for s in lines[1:] for v in s.split()]
    need(m==1 and len(x)==n and all(map(math.isfinite,x)),'Solution shape/values');return x


def binary64(values):
    """Compare represented bits, including the sign of zero."""
    return struct.pack('<'+str(len(values))+'d',*values)

def exact(raw,x):
    n,row,col,val,b=matrix(raw);need(len(x)==n,'Dimension mismatch');fx=list(map(F,x))
    residual=[];infinity=F(0);backward=F(0)
    for i in range(n):
        products=[F(val[k])*fx[col[k]] for k in range(row[i],row[i+1])]
        r=F(b[i])-sum(products,F(0));denominator=abs(F(b[i]))+sum(map(abs,products),F(0))
        infinity=max(infinity,abs(r));backward=max(backward,abs(r)/denominator if denominator else F(0))
        residual.append(float(r))
    return struct.pack('<'+str(n)+'d',*residual),infinity,backward

def bound_checks(report,rinfinity,backward):
    need(report['residual_inf_upper'] is not None and F(report['residual_inf_upper'])>=rinfinity,'Residual bound is too small')
    need(report['backward_error_upper'] is not None and F(report['backward_error_upper'])>=backward,'Backward-error bound is too small')
    need(report['certificate_passed']==(report['backward_error_upper']<=report['threshold']),'Incorrect acceptance decision')

def main():
    build=read_json('build');source_checks(build)
    need(build['upstream']=='sysprog21/rv32emu' and not build['upstream_modified'],'Official emulator provenance')
    lock=json.loads((ROOT/'integrations/rv32emu/UPSTREAM.json').read_text());need(build['commit']==lock['rv32emu']['commit'],'Wrong upstream revision')
    for name in ('residual_validation','package'):report=read_json(name);need(report['passed'],name);source_checks(report)
    snapshot=read_json('build_sources')
    with archive_files('build_sources',snapshot):pass
    runner=read_json('runner')
    with archive_files('runner',runner) as z:
        candidates=['build/ecosystem/xcal-rv32.exe','build/ecosystem/xcal-rv32']
        need(any(p in z.namelist() and digest(z.read(p))==build['executable_sha256'] for p in candidates),'Runner executable changed')
    apps=read_json('applications');source_checks(apps)
    reference=json.loads((ROOT/'results/refine/applications_core_verilator.json').read_text())
    expected={r['case']:r['output_sha256'] for r in reference['runs'] if r['mode']=='software'}
    with archive_files('applications',apps) as z:
        need(digest(z.read('inputs/math.a'))==apps['math_archive_sha256'],'Target math library changed')
        need(len(apps['runs'])==14 and {r['case'] for r in apps['runs']}==set(range(8)),'Incomplete application suite')
        for row in apps['runs']:
            need(digest(z.read(row['elf']))==row['elf_sha256'],'Application ELF changed')
            need(digest(z.read(row['output']))==row['output_sha256']==expected[row['case']],'Application output differs')
            need(row['reads']>0 and row['writes']>0,'Accelerator bypassed')
    files=read_json('files');source_checks(files);total_rows=0
    with archive_files('files',files) as z:
        for cert in files['certificates']:
            name=cert['matrix'];raw=z.read(f'build/sparse/{name}.xcsr');x=solution(z.read(f'build/ecosystem/files/{name}_host.mtx'))
            _,rinfinity,backward=exact(raw,x);total_rows+=len(x)
            need(str(backward)==cert['exact_backward_error'],'Stored rational oracle changed')
            matched=[r for r in files['runs'] if r['label'].startswith(name+'_')]
            for row in matched:bound_checks(row['result'],rinfinity,backward)
        for row in files['runs']:
            need(row['exit_code']==row['expected_exit'],'Wrong process status')
            need(json.loads(z.read(row['stdout']))==row['result'],'Result not backed by stdout')
            if row['target']!='host':
                log=z.read(row['stderr']).decode();m=re.search(r'XCAL_RV32 exit=(\d+) instructions=(\d+)',log)
                need(m and int(m[1])==row['exit_code'] and int(m[2])==row['instructions'],'ISA log mismatch')
        need(sum(r['expected_exit']==4 for r in files['runs'])==6,'Missing corrupted-answer or false-zero controls')
        for target in ('software','mmio'):
            need(binary64(solution(z.read(f'build/ecosystem/files/1138_bus_{target}.mtx')))==binary64(solution(z.read('build/ecosystem/files/1138_bus_host.mtx'))),'Complete target solution differs')
    comparisons=[];residual_runs=0
    for name in ('1138_bus','thermal1','bcsstk18'):
        report=read_json(name+'_residuals');source_checks(report)
        with archive_files(name+'_residuals',report) as z:
            need({r['method'] for r in report['runs']}=={'native','software','xsum','fpe1','fpe2','fpe4','fpe8','plain','native_wait2'},'Missing residual comparator')
            residual_runs+=len(report['runs'])
            mode='jacobi' if name=='bcsstk18' else 'ic0'
            raw=z.read(f'build/sparse/{name}.xcsr');x=solution(z.read(f'build/sparse/{name}_xcal_{mode}.mtx'))
            expected,_,_=exact(raw,x)
            for row in report['runs']:
                need(digest(z.read(row['elf']))==row['elf_sha256'],'Residual ELF changed')
                actual=z.read(row['output']);need(digest(actual)==row['stdout_sha256'],'Residual output hash')
                if row['method']!='plain':need(actual==expected,'Residual differs from Fraction')
                differences=sum(actual[i:i+8]!=expected[i:i+8] for i in range(0,len(expected),8))
                av=struct.unpack('<'+str(len(x))+'d',actual);ev=struct.unpack('<'+str(len(x))+'d',expected)
                if row['method']!='native_wait2':
                    need(differences==row['different_rows'],'Residual difference count')
                    need(sum(a==0 and e!=0 for a,e in zip(av,ev))==row['false_zero_rows'],'False-zero count')
                model=json.loads((ROOT/f"results/optimized/{row['mode']}_build.json").read_text())
                need(row['simulator_sha256']==model['sha256'],'Residual simulator identity')
                log=z.read(str(Path(row['output']).with_suffix('.log')).replace('\\','/')).decode()
                m=re.search(r'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)',log)
                need(m and int(m[1])==row['cycles'] and int(m[2])==row['retired_instructions'],'Clocked CPU log mismatch')
            candidates=[r for r in report['runs'] if r['method'] not in ('native','native_wait2','plain')]
            fastest=min(candidates,key=lambda r:r['cycles']);native=next(r for r in report['runs'] if r['method']=='native')
            need(fastest['method']==report['fastest_exact_comparator'],'Comparator selection mismatch')
            need(fastest['cycles']/native['cycles']==report['speedup_over_fastest_exact'],'Wrong speedup')
            comparisons.append({'matrix':name,'speedup_over_fastest_exact_software':report['speedup_over_fastest_exact']})
    hardware=read_json('residual_hardware');source_checks(hardware)
    with archive_files('residual_hardware',hardware) as z:
        for row in hardware['runs']:need(digest(z.read('build/ecosystem/residual_hardware/'+row['matrix']+'.bin'))==row['output_sha256'],'Public RTL output changed')
    full_hardware=read_json('full_hardware_comparison');source_checks(full_hardware)
    need(full_hardware['completed'] and not full_hardware['upstream_modified'],'Public comparator provenance')
    optimized=json.loads((ROOT/'results/optimized/1138_bus_signfill_wait0.json').read_text())
    with archive_files('full_hardware_comparison',full_hardware) as z:
        app=full_hardware['application'];prefix='build/ecosystem/full_polkadot/'
        need(digest(z.read(prefix+'application.bin'))==app['output_sha256']==optimized['stdout_sha256'],'Complete public-RTL solve differs')
        need(digest(z.read('build/optimized/applications/1138_bus_signfill_wait0.elf'))==optimized['elf_sha256']==app['elf_sha256'],'Different comparator application ELF')
        with zipfile.ZipFile(ROOT/'results/optimized/artifacts.zip') as baseline:
            original=baseline.read('build/optimized/signfill/rv32_xcal_core.sv').decode().replace('\r\n','\n')
            actual=z.read(prefix+'rv32_xcal_core.sv').decode().replace('\r\n','\n')
            need(original.replace('xc_acc_v4_unit unit(','polkadot_acc_adapter unit(')==actual,'Comparator changed unrelated CPU logic')
        m=re.search(r'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)',z.read(prefix+'application.log').decode())
        need(m and int(m[1])==app['cycles'] and int(m[2])==app['instructions'],'Public RTL execution log')
        need([r['seed'] for r in full_hardware['routes']]==[1,2,3],'Physical seed coverage')
        for route in full_hardware['routes']:
            log=z.read(prefix+f"seed{route['seed']}.log").decode()
            resources={m[0]:{'used':int(m[1]),'available':int(m[2])} for m in re.findall(r'Info:\s+(\w+):\s+(\d+)/\s+(\d+)\s+\d+%',log)}
            need(resources==route['utilization'],'Physical resource log')
            need(re.findall(r'^ERROR:.*$',log,re.M)==route['errors'],'Physical failure log')
    full_software=read_json('full_software');source_checks(full_software)
    need(full_software['runner_sha256']==build['executable_sha256'],'Software control runner')
    with archive_files('full_software',full_software) as z,zipfile.ZipFile(OUT/'files.zip') as f:
        need({r['matrix'] for r in full_software['runs']}=={'thermal1','bcsstk18'},'Large full-solve coverage')
        for row in full_software['runs']:
            name=row['matrix'];x=solution(z.read(row['solution']))
            need(binary64(x)==binary64(solution(f.read(f'build/ecosystem/files/{name}_host.mtx'))),'Full RV32 software solution differs')
            _,rinfinity,backward=exact(z.read(f'build/sparse/{name}.xcsr'),x);bound_checks(row['result'],rinfinity,backward)
            prefix=f'build/ecosystem/full_software/{name}'
            need(json.loads(z.read(prefix+'.stdout'))==row['result'],'Full software stdout')
            log=z.read(prefix+'.stderr').decode();m=re.search(r'XCAL_RV32 exit=0 instructions=(\d+)',log)
            need(m and int(m[1])==row['instructions'] and 'reads=0 writes=0' in log,'Software execution/bypass check')
    thermal=read_json('thermal_complete');source_checks(thermal,thermal=True)
    with archive_files('thermal_complete',thermal) as z:
        raw=z.read('build/sparse/thermal1.xcsr');x=solution(z.read('build/ecosystem/thermal/solution.mtx'))
        _,rinfinity,backward=exact(raw,x);bound_checks(thermal['result'],rinfinity,backward)
        with zipfile.ZipFile(OUT/'files.zip') as f:need(binary64(x)==binary64(solution(f.read('build/ecosystem/files/thermal1_host.mtx'))),'Complete thermal target solution differs')
        need(json.loads(z.read('build/ecosystem/thermal/stdout.json'))==thermal['result'],'Full thermal stdout mismatch')
        log=z.read('build/ecosystem/thermal/stderr.log').decode()
        m=re.search(r'XCAL_RV32 exit=0 instructions=(\d+)',log);bus=re.search(r'XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)',log)
        need(m and int(m[1])==thermal['instructions'],'Full thermal ISA log')
        need(bus and tuple(map(int,bus.groups()))==(thermal['device_clocks'],thermal['reads'],thermal['writes']),'Full thermal bus log')
        need(thermal['reads']>0 and thermal['writes']>0 and thermal['runner_sha256']==build['executable_sha256'],'Full thermal RTL execution')
    certificates=read_json('certificates');source_checks(certificates)
    with archive_files('certificates',certificates) as z:
        need(len(certificates['runs'])==6,'Complete verifier comparison coverage')
        for row in certificates['runs']:
            name=row['matrix'];x=solution(z.read(f'build/ecosystem/files/{name}_host.mtx'))
            _,rinfinity,backward=exact(z.read(f'build/sparse/{name}.xcsr'),x)
            n,status,rbound,bbound,worst=struct.unpack('<IIddI',z.read(row['output']))
            need(n==len(x) and status==0 and rbound==row['result']['residual_inf_upper'] and bbound==row['result']['backward_error_upper'] and worst==row['result']['worst_row'],'Clocked verifier output')
            bound_checks(row['result'],rinfinity,backward)
            need(digest(z.read(row['elf']))==row['elf_sha256'],'Verifier ELF')
            log=z.read(str(Path(row['output']).with_suffix('.log')).replace('\\','/')).decode()
            m=re.search(r'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)',log)
            need(m and int(m[1])==row['cycles'] and int(m[2])==row['retired_instructions'],'Verifier clocked log')
    replay=read_json('clean_replay');source_checks(replay)
    with archive_files('clean_replay',replay) as z:
        for name,original in (('applications',apps),('files',files)):
            second=json.loads(z.read('reports/'+name+'.json'));raw=z.read('reports/'+name+'.zip')
            need(digest(raw)==second['archive_sha256'],'Replay archive changed')
            with zipfile.ZipFile(io.BytesIO(raw)) as outputs:
                if name=='applications':
                    expected={(r['case'],r['seed']):r['output_sha256'] for r in original['runs']}
                    need(len(second['runs'])==len(expected),'Replay application coverage')
                    for row in second['runs']:
                        need(digest(outputs.read(row['output']))==row['output_sha256']==expected[row['case'],row['seed']],'Rebuilt application output')
                        need(digest(outputs.read(row['elf']))==row['elf_sha256'],'Rebuilt application ELF')
                else:
                    expected={r['label']:r['result'] for r in original['runs']}
                    need(len(second['runs'])==len(expected),'Replay file coverage')
                    for row in second['runs']:
                        need(json.loads(outputs.read(row['stdout']))==row['result']==expected[row['label']],'Rebuilt file output')
                        need(row['exit_code']==row['expected_exit'],'Rebuilt file exit status')
                    for cert in second['certificates']:
                        name=cert['matrix'];x=solution(outputs.read(f'build/ecosystem/files/{name}_host.mtx'))
                        _,rinfinity,backward=exact(outputs.read(f'build/sparse/{name}.xcsr'),x)
                        bound_checks(expected[name+'_host_solve'],rinfinity,backward)
    counters=read_json('replay_counters');source_checks(counters)
    with archive_files('replay_counters',counters) as z:
        need(len(counters['runs'])==10,'Replay counter control coverage')
        for first,second in zip(counters['runs'][:5],counters['runs'][5:]):
            need(first['instructions']==second['instructions'],'Rebuild changed matched counters')
        for row in counters['runs']:
            label=row['model']+'_'+str(row['changed_guest_argument'])
            log=z.read('build/ecosystem/replay_counters/'+label+'.stderr').decode()
            need(int(re.search(r'instructions=(\d+)',log)[1])==row['instructions'],'Counter control log')
    # Deliberately too-small certificate and changed output must be rejected.
    rejected=0
    try:bound_checks({'residual_inf_upper':0,'backward_error_upper':0,'certificate_passed':True,'threshold':1e-8},F(1,2**104),F(1,2**105))
    except AssertionError:rejected+=1
    altered=dict(runner);altered['archive_sha256']='0'*64
    try:archive_files('runner',altered)
    except AssertionError:rejected+=1
    try:need(binary64([0.0])==binary64([-0.0]),'Different zero bit patterns')
    except AssertionError:rejected+=1
    need(rejected==3,'Checker negative controls failed')
    result={'passed':True,'independent_solution_rows':total_rows,'application_runs':len(apps['runs']),
            'file_workflow_runs':len(files['runs']),'residual_execution_runs':residual_runs,'public_hardware_runs':len(hardware['runs']),
            'full_software_runs':len(full_software['runs']),'matched_full_hardware_runs':1,
            'clocked_certificate_runs':len(certificates['runs']),
            'clean_source_replay_application_runs':replay['application_runs'],
            'clean_source_replay_file_runs':replay['file_workflow_runs'],
            'full_thermal_unknowns':thermal['result']['n'],'comparisons':comparisons,'checker_negative_controls':rejected}
    (OUT/'checked.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
