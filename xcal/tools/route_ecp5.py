#!/usr/bin/env python3
"""Matched FPGA mapping/place/route, with fixed device, frequency and seeds.

No board measurement or power claim. Unconstrained package pins are assigned
by nextpnr; this is a device implementation experiment, not a board bitstream.
"""
import argparse,hashlib,json,subprocess
from pathlib import Path
from cvfpu_sources import sources,options
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--mode',choices=['base','acc','fma'],required=True);p.add_argument('--seeds',default='1,2,3');p.add_argument('--mhz',type=float,default=25);a=p.parse_args()
 out=ROOT/'results/physical';out.mkdir(exist_ok=True);build=ROOT/'build/physical';build.mkdir(exist_ok=True)
 paths=sources(ROOT)+[ROOT/'rtl'/x for x in ['xcal_unit.sv','xcal_umac_unit.sv','xc_acc_unit.sv','rv32_xcal_core.sv','rv32_physical_top.sv']]
 hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 net=build/f'{a.mode}.json'
 read=f'read_slang --top rv32_physical_top -G ENABLE_XACC={int(a.mode=="acc")} -G ENABLE_FMA={int(a.mode=="fma")} '+ ' '.join(options(ROOT))+' '+' '.join(map(str,paths))
 script=f'{read}; synth_ecp5 -top rv32_physical_top -json {net}; check; stat'
 with (out/f'{a.mode}_synthesis.log').open('w') as log:subprocess.run(['yosys','-Q','-T','-p',script],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
 print('mapped',a.mode,flush=True);runs=[]
 for seed in map(int,a.seeds.split(',')):
  report=out/f'{a.mode}_seed{seed}.json'
  cmd=['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6','--json',str(net),'--freq',str(a.mhz),'--seed',str(seed),
   '--lpf-allow-unconstrained','--report',str(report),'--detailed-timing-report','--textcfg',str(build/f'{a.mode}_seed{seed}.config')]
  with (out/f'{a.mode}_seed{seed}.log').open('w') as log:run=subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
  row={'seed':seed,'exit_code':run.returncode,'command':cmd,'report':report.name,'timing_passed':run.returncode==0}
  if report.exists():row['metrics']=json.loads(report.read_text())
  runs.append(row);print(a.mode,'seed',seed,'exit',run.returncode,flush=True)
 assert hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 result={'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':a.mhz,'mode':a.mode,
  'sources':hashes,'netlist_sha256':hashlib.sha256(net.read_bytes()).hexdigest(),
  'boundary':'Full placed/routed CPU plus observable debug mux; automatic package pin assignment, no external-memory timing or board/power measurement',
  'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
  'nextpnr':subprocess.run(['nextpnr-ecp5','--version'],capture_output=True,text=True).stderr.strip(),'runs':runs}
 (out/f'{a.mode}_summary.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
