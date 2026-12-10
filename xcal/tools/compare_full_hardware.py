#!/usr/bin/env python3
"""Match the public parallel accumulator to the complete CVFPU-equipped CPU.

Only the exact-accumulator instance changes. Preserve failure-to-fit results
and compare the complete frozen sparse solve, not just standalone dot latency.
"""
import json,os,re,subprocess,time,zipfile
from pathlib import Path
from optimized_common import ROOT,sha
from cvfpu_sources import options
from test_core import elf_to_hex
from matched_core_sources import matched_sources

def main():
    build=ROOT/'build/ecosystem/full_polkadot';build.mkdir(parents=True,exist_ok=True)
    out=ROOT/'results/ecosystem';record=json.loads((ROOT/'results/optimized/signfill_build.json').read_text())
    for p,want in record['sources'].items():assert sha(ROOT/p)==want,p
    original=ROOT/'build/optimized/signfill/rv32_xcal_core.sv';core=build/'rv32_xcal_core.sv'
    text=original.read_text();assert text.count('xc_acc_v4_unit unit(')==1
    core.write_text(text.replace('xc_acc_v4_unit unit(','polkadot_acc_adapter unit('))
    sources=matched_sources(ROOT,record)
    sources=[p for p in sources if p.name not in ('xc_acc_v4_unit.sv','rv32_xcal_core.sv')]
    sources += [ROOT/'vendor/polkadot/polkadot.v',ROOT/'rtl/polkadot_acc_adapter.sv',core]
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in sources+[
        ROOT/'tools/compare_full_hardware.py',ROOT/'tools/matched_core_sources.py',ROOT/'tools/verilator_core.cpp',original]}
    def run(cmd,log,env=None):
        with log.open('w') as f:r=subprocess.run(list(map(str,cmd)),cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env=env)
        return r
    tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
    cmd=[tool,'--cc','--top-module','rv32_xcal_core','--prefix','Vcore','--Mdir',build,
         '-Wno-fatal','-GENABLE_XACC=1','-GENABLE_FMA=1',*options(ROOT),*sources]
    assert run(cmd,build/'generate.log').returncode==0,'See full_polkadot/generate.log'
    inc=Path(os.environ['VERILATOR_ROOT'])/'include';exe=build/('core.exe' if os.name=='nt' else 'core')
    cxx=os.environ.get('CXX','g++');cpp=[cxx,'-std=c++17','-O3','-pthread','-I'+str(build),'-I'+str(inc),'-I'+str(inc/'vltstd'),
          ROOT/'tools/verilator_core.cpp',*sorted(build.glob('*.cpp')),inc/'verilated.cpp',inc/'verilated_threads.cpp','-o',exe]
    assert run(cpp,build/'compile.log').returncode==0,'See full_polkadot/compile.log'
    print('FULL_PUBLIC_COMPARATOR_BUILT',flush=True)
    elf=ROOT/'build/optimized/applications/1138_bus_signfill_wait0.elf';image=build/'application.hex';elfmeta=elf_to_hex(elf,image)
    output=build/'application.bin';log=build/'application.log'
    command=[str(exe),f'+image={image}',f'+output={output}','+max_cycles=10000000000','+memory_wait=0']
    env=os.environ.copy()
    if Path(cxx).is_absolute():env['PATH']=str(Path(cxx).parent)+os.pathsep+env['PATH']
    start=time.monotonic();assert run(command,log,env).returncode==0,log.read_text();elapsed=time.monotonic()-start
    match=re.search(r'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)',log.read_text());assert match
    assert output.read_bytes()==(ROOT/'build/sparse/target_solution.bin').read_bytes()
    application={'passed':True,**elfmeta,'cycles':int(match[1]),'instructions':int(match[2]),
                 'output_sha256':sha(output),'all_1138_values_bit_equal':True,'host_seconds':elapsed,'command':command}
    print('FULL_PUBLIC_COMPARATOR_APPLICATION_PASS',match[1],flush=True)
    top=ROOT/'rtl/rv32_physical_top.sv';net=build/'netlist.json';yosys=os.environ.get('YOSYS','yosys')
    read='verilog_defaults -add -unroll-limit 10000; read_slang --top rv32_physical_top -G ENABLE_XACC=1 -G ENABLE_FMA=1 '
    script=read+' '.join(options(ROOT))+' '+' '.join(map(str,sources+[top]))+f'; synth_ecp5 -top rv32_physical_top -json {net}; check; stat'
    synth=[yosys,'-Q','-T','-p',script];mapped=run(synth,build/'synthesis.log')
    assert mapped.returncode==0,f'Yosys exit {mapped.returncode}; see synthesis.log (Windows builds may need a larger process stack)'
    print('FULL_PUBLIC_COMPARATOR_MAPPED',flush=True);routes=[]
    for seed in (1,2,3):
        report=build/f'seed{seed}.json';route_log=build/f'seed{seed}.log'
        command=['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6','--json',str(net),
                 '--freq','25','--seed',str(seed),'--lpf-allow-unconstrained','--report',str(report),
                 '--detailed-timing-report','--textcfg',str(build/f'seed{seed}.config')]
        r=run(command,route_log);content=route_log.read_text()
        utilization={m[0]:{'used':int(m[1]),'available':int(m[2])} for m in re.findall(r'Info:\s+(\w+):\s+(\d+)/\s+(\d+)\s+\d+%',content)}
        metrics=json.loads(report.read_text()) if report.exists() else {}
        routes.append({'seed':seed,'exit_code':r.returncode,'utilization':utilization,
                       'fmax':metrics.get('fmax',{}),'errors':re.findall(r'^ERROR:.*$',content,re.M),'command':command})
        print('FULL_PUBLIC_COMPARATOR_PLACEMENT',seed,r.returncode,utilization.get('TRELLIS_COMB'),flush=True)
    hashes[top.relative_to(ROOT).as_posix()]=sha(top)
    files=[*build.glob('*.log'),*build.glob('seed*.json'),core,output,elf]
    archive=out/'full_hardware_comparison.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for file in files:z.write(file,file.relative_to(ROOT).as_posix())
    result={'completed':True,'application':application,'routes':routes,'sources':hashes,
            'upstream_commit':'bc1fe724b2130e1dadb89dc9f3bf921e083f235f','upstream_modified':False,
            'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':25,
            'netlist_sha256':sha(net),'build_commands':[list(map(str,cmd)),list(map(str,cpp)),synth],
            'archive_sha256':sha(archive),'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
            'boundary':'Same RV32 CPU, scalar CVFPU, debug mux, ECP5 part and memory boundary as V4. Automatic pin assignment; external RAM not mapped; no board or power measurement.'}
    (out/'full_hardware_comparison.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
