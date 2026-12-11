#!/usr/bin/env python3
"""Build, execute or route a matched full-CPU counter-design.

Frozen V4 is retained as the control. All candidates share its CPU, scalar
FPU, executable inputs and memory model. Run prepare once to rebuild the seven workloads from pinned inputs.
New evidence goes to results/replay/hardware (or XCAL_HARDWARE_RESULTS).
"""
import argparse,json,os,re,subprocess,time,zipfile
from pathlib import Path
from optimized_common import ROOT,sha
from cvfpu_sources import options
from test_core import elf_to_hex
from matched_core_sources import matched_sources

VARIANTS={
    'v13':('xc_acc_v13_unit',0,1,1),
    'v12':('xc_acc_v12_unit',0,1,1),
    'v11':('xc_acc_v11_unit',0,1,1),
    'v10':('xc_acc_v10_unit',0,1,1),
    'v9':('xc_acc_v9_unit',0,1,1),
    'v8':('xc_acc_v8_unit',0,1,1),
    'v7':('xc_acc_v7_unit',0,1,1),
    'v6':('xc_acc_v6_unit',0,1,1),
    'serial':('xc_acc_v5_unit',1,1,1),
    'parallel':('xc_acc_v5_unit',0,1,1),
    'v4_parallel':('xc_acc_v4_unit',0,0,0),
    'no_normal_cache':('xc_acc_v5_unit',0,0,1),
    'no_trim':('xc_acc_v5_unit',0,1,0),
}

def run(cmd,log,env=None,timeout=None):
    with log.open('w') as f:r=subprocess.run(list(map(str,cmd)),cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env=env,timeout=timeout)
    return r

def archive(out,name,files,report):
    target=out/(name+'.zip')
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    report.update(archive_sha256=sha(target),artifacts={p.relative_to(ROOT).as_posix():sha(p) for p in files})
    (out/(name+'.json')).write_text(json.dumps(report,indent=2)+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--variant',choices=VARIANTS,required=True)
    p.add_argument('action',choices=['prepare','build','run','physical']);a=p.parse_args()
    build=ROOT/'build/v5'/a.variant;build.mkdir(parents=True,exist_ok=True)
    records=Path(os.environ.get('XCAL_HARDWARE_RESULTS',ROOT/'results/replay/hardware'))
    out=records/a.variant;out.mkdir(parents=True,exist_ok=True)
    if a.action=='prepare':
        from relink_review import prepare_hardware_inputs
        prepare_hardware_inputs(records)
        return
    module,serial,norm,trim=VARIANTS[a.variant]
    base=json.loads((ROOT/'results/optimized/signfill_build.json').read_text())
    for path,digest in base['sources'].items():assert sha(ROOT/path)==digest,path
    original=ROOT/'build/optimized/signfill/rv32_xcal_core.sv';core=build/'rv32_xcal_core.sv'
    parameters=f'#(.SERIAL_MUL({serial})'+(f',.CACHE_NORMALIZATION({norm}),.TRIM_PRODUCT({trim})' if module.endswith(('v5_unit','v6_unit','v7_unit','v8_unit','v9_unit','v10_unit','v11_unit','v12_unit','v13_unit')) else '')+')'
    core.write_text(original.read_text().replace('xc_acc_v4_unit unit(',module+' '+parameters+' unit('))
    sources=matched_sources(ROOT,base)
    sources=[v for v in sources if v.name not in ('xc_acc_v4_unit.sv','rv32_xcal_core.sv')]+[ROOT/'rtl'/(module+'.sv'),core]
    hashes={v.relative_to(ROOT).as_posix():sha(v) for v in sources+[ROOT/'tools/verilator_core.cpp',ROOT/'tools/matched_core_sources.py',Path(__file__)]}
    exe=build/('core.exe' if os.name=='nt' else 'core')
    if a.action=='build':
        tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
        cmd=[tool,'--cc','--top-module','rv32_xcal_core','--prefix','Vcore','--Mdir',build,
             '-Wno-fatal','-GENABLE_XACC=1','-GENABLE_FMA=1',*options(ROOT),*sources]
        assert run(cmd,build/'generate.log').returncode==0,'See generate.log'
        inc=Path(os.environ['VERILATOR_ROOT'])/'include';cxx=os.environ.get('CXX','g++')
        cpp=[cxx,'-std=c++17','-O3','-pthread','-I'+str(build),'-I'+str(inc),'-I'+str(inc/'vltstd'),
             ROOT/'tools/verilator_core.cpp',*sorted(build.glob('*.cpp')),inc/'verilated.cpp',inc/'verilated_threads.cpp','-o',exe]
        assert run(cpp,build/'compile.log').returncode==0,'See compile.log'
        report={'variant':a.variant,'sources':hashes,'executable_sha256':sha(exe),'commands':[list(map(str,cmd)),list(map(str,cpp))]}
        (out/(a.variant+'_build.json')).write_text(json.dumps(report,indent=2)+'\n')
        print('V5_FULL_CORE_BUILT',a.variant,flush=True);return
    if a.action=='run':
        built=json.loads((out/(a.variant+'_build.json')).read_text())
        assert built['sources']==hashes and built['executable_sha256']==sha(exe)
        inputs=[('complete_1138',ROOT/'build/optimized/applications/1138_bus_signfill_wait0.elf',ROOT/'build/optimized/applications/1138_bus_signfill_wait0.bin')]
        for name in ('1138_bus','thermal1','bcsstk18'):
            inputs.append(('residual_'+name,ROOT/f'build/ecosystem/residuals/{name}/native.elf',ROOT/f'build/ecosystem/residuals/{name}/native.bin'))
            inputs.append(('certificate_'+name,ROOT/f'build/ecosystem/certificates/{name}/native.elf',ROOT/f'build/ecosystem/certificates/{name}/native.bin'))
        env=os.environ.copy();compiler=Path(built['commands'][1][0])
        if compiler.is_absolute():env['PATH']=str(compiler.parent)+os.pathsep+env['PATH']
        files=[core];rows=[]
        for label,elf,expected in inputs:
            output=build/(label+'.bin');log=output.with_suffix('.log');image=output.with_suffix('.hex')
            metadata=elf_to_hex(elf,image);cmd=[str(exe),f'+image={image}',f'+output={output}','+max_cycles=10000000000','+memory_wait=0']
            start=time.monotonic();r=run(cmd,log,env,7200);elapsed=time.monotonic()-start
            assert r.returncode==0,log.read_text();assert output.read_bytes()==expected.read_bytes(),label
            m=re.search(r'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)',log.read_text());assert m
            rows.append({'label':label,**metadata,'cycles':int(m[1]),'instructions':int(m[2]),'host_seconds':elapsed,
                         'output':output.relative_to(ROOT).as_posix(),'output_sha256':sha(output),
                         'reference':expected.relative_to(ROOT).as_posix(),'elf':elf.relative_to(ROOT).as_posix(),'command':cmd})
            files.extend([elf,output,log]);print('V5_APPLICATION_PASS',a.variant,label,m[1],flush=True)
        report={'passed':True,'variant':a.variant,'runs':rows,'sources':hashes,'executable_sha256':sha(exe)}
        archive(out,a.variant+'_applications',files,report);return
    top=ROOT/'rtl/rv32_physical_top.sv';sources.append(top);hashes[top.relative_to(ROOT).as_posix()]=sha(top)
    net=build/'netlist.json';yosys=os.environ.get('YOSYS','yosys')
    script='read_slang --top rv32_physical_top -G ENABLE_XACC=1 -G ENABLE_FMA=1 '+' '.join(options(ROOT))+' '+' '.join(map(str,sources))+f'; synth_ecp5 -top rv32_physical_top -json {net}; check; stat'
    cmd=[yosys,'-Q','-T','-p',script];r=run(cmd,build/'synthesis.log');assert r.returncode==0,(r.returncode,'See synthesis.log')
    rows=[];print('V5_FULL_CORE_MAPPED',a.variant,flush=True)
    for seed in (1,2,3):
        report=build/f'seed{seed}.json';log=build/f'seed{seed}.log'
        cmd=['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6','--json',str(net),'--freq','25','--seed',str(seed),
             '--lpf-allow-unconstrained','--report',str(report),'--detailed-timing-report','--textcfg',str(build/f'seed{seed}.config')]
        r=run(cmd,log);metrics=json.loads(report.read_text()) if report.exists() else {};fmax=metrics.get('fmax',{})
        rows.append({'seed':seed,'exit_code':r.returncode,'fmax':fmax,'utilization':metrics.get('utilization',{}),
                     'passed':r.returncode==0 and bool(fmax) and all(v['achieved']>=25 for v in fmax.values()),
                     'errors':re.findall(r'^ERROR:.*$',log.read_text(),re.M),'command':cmd})
        print('V5_ROUTED',a.variant,seed,rows[-1]['passed'],fmax,flush=True)
    files=[core,*build.glob('seed*.log'),*build.glob('seed*.json'),build/'synthesis.log']
    report={'completed':True,'variant':a.variant,'sources':hashes,'runs':rows,'netlist_sha256':sha(net),
            'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':25,
            'boundary':'Same full CPU and scalar FPU as V4. External RAM excluded; automatic pins; no board or power measurement.'}
    archive(out,a.variant+'_physical',files,report)

if __name__=='__main__':main()
