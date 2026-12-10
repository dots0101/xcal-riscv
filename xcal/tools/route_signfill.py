#!/usr/bin/env python3
"""Identical ECP5 full-core physical flow for scalar-FPU comparison modes."""
import argparse,json,os,re,subprocess,zipfile
from pathlib import Path
from build_signfill import source_set
from cvfpu_sources import options
from optimized_common import ROOT,sha

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['fpu','acc','cached','signfill'],required=True)
    ap.add_argument('--seeds',default='1,2,3');a=ap.parse_args()
    build,paths=source_set(a.mode)
    paths.append(ROOT/'rtl/rv32_physical_top.sv')
    out=ROOT/f'results/optimized/physical_{a.mode}';out.mkdir(parents=True,exist_ok=True)
    net=build/'netlist.json';yosys=os.environ.get('YOSYS','yosys')
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in paths}
    read=f'read_slang --top rv32_physical_top -G ENABLE_XACC={int(a.mode!="fpu")} -G ENABLE_FMA=1 '+ ' '.join(options(ROOT))+' '+' '.join(map(str,paths))
    command=[yosys,'-Q','-T','-p',f'{read}; synth_ecp5 -top rv32_physical_top -json {net}; check; stat']
    with (out/'synthesis.log').open('w') as log:subprocess.run(command,check=True,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    print('MAPPED',a.mode,flush=True);rows=[]
    for seed in map(int,a.seeds.split(',')):
        report=out/f'seed{seed}.json';logpath=out/f'seed{seed}.log'
        cmd=['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6','--json',str(net),'--freq','25',
          '--seed',str(seed),'--lpf-allow-unconstrained','--report',str(report),'--detailed-timing-report',
          '--textcfg',str(build/f'seed{seed}.config')]
        with logpath.open('w') as log:r=subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        metrics=json.loads(report.read_text()) if report.exists() else {}
        clocks=metrics.get('fmax',{})
        row={'seed':seed,'exit_code':r.returncode,'command':cmd,'fmax':clocks,'utilization':metrics.get('utilization',{}),
          'timing_passed':r.returncode==0 and bool(clocks) and all(v['achieved']>=25 for v in clocks.values()),
          'errors':re.findall(r'^ERROR:.*$',logpath.read_text(),re.M)}
        rows.append(row);print('ROUTED',a.mode,seed,row['timing_passed'],clocks,flush=True)
    assert hashes=={p.relative_to(ROOT).as_posix():sha(p) for p in paths}
    files=sorted([*out.glob('*.log'),*out.glob('seed*.json')])
    archive=out/'raw.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.name)
    result={'mode':a.mode,'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':25,
      'sources':hashes,'netlist_sha256':sha(net),'synthesis_command':command,'runs':rows,
      'boundary':'Full CPU including scalar CVFPU divide/sqrt/FMA, observable debug mux; auto-assigned pins, external RAM excluded, no board/power measurement.',
      'yosys':subprocess.check_output([yosys,'-V'],text=True).strip(),
      'nextpnr':subprocess.run(['nextpnr-ecp5','--version'],capture_output=True,text=True).stderr.strip(),
      'raw_archive':{'file':'raw.zip','sha256':sha(archive),'entries':{p.name:sha(p) for p in files}}}
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
