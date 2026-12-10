#!/usr/bin/env python3
"""Same RV32 core/ELFs, with an unmodified public exact-dot arithmetic unit.

The generated core changes one instance type only. Full CPU mapping includes
readout and software-interface timing. We report failed timing too.
"""
import argparse,hashlib,json,os,re,subprocess
from pathlib import Path
from test_core import elf_to_hex
ROOT=Path(__file__).resolve().parents[1]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--route',action='store_true');a=ap.parse_args()
 build=ROOT/'build/polkadot_core';build.mkdir(parents=True,exist_ok=True)
 reports=ROOT/'results/polkadot';reports.mkdir(exist_ok=True)
 original=ROOT/'rtl/rv32_xcal_core.sv';data=original.read_text();needle='xc_acc_unit unit('
 assert data.count(needle)==1
 core=build/'rv32_xcal_core.sv';core.write_text(data.replace(needle,'polkadot_acc_adapter unit('))
 sources=[ROOT/'vendor/polkadot/polkadot.v',ROOT/'rtl/polkadot_acc_adapter.sv',ROOT/'rtl/xcal_unit.sv',ROOT/'rtl/xcal_umac_unit.sv',core]
 paths=sources+[original,ROOT/'tools/verilator_core.cpp',Path(__file__)]
 hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 if not a.route:
  tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
  with (build/'generate.log').open('w') as log:subprocess.run([tool,'--cc','-Wno-fatal','--top-module','rv32_xcal_core','--prefix','Vcore',
   '--Mdir',str(build),'-GENABLE_XACC=1',*map(str,sources)],check=True,stdout=log,stderr=subprocess.STDOUT)
  inc=Path(os.environ['VERILATOR_ROOT'])/'include';exe=build/('polka_core.exe' if os.name=='nt' else 'polka_core')
  cmd=[os.environ.get('CXX','g++'),'-std=c++17','-O3','-pthread','-I'+str(build),'-I'+str(inc),'-I'+str(inc/'vltstd'),
   str(ROOT/'tools/verilator_core.cpp'),*map(str,sorted(build.glob('*.cpp'))),str(inc/'verilated.cpp'),str(inc/'verilated_threads.cpp'),'-o',str(exe)]
  with (build/'build.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
  rows=[]
  for case in range(8):
   elf=ROOT/f'build/refine/app{case}_native.elf';image=build/f'app{case}.hex';meta=elf_to_hex(elf,image);binary=build/f'app{case}.bin'
   run=subprocess.run([str(exe),f'+image={image}',f'+output={binary}','+max_cycles=100000000'],capture_output=True,text=True,timeout=900)
   (reports/f'app{case}.log').write_text(run.stdout+run.stderr)
   assert run.returncode==0,run.stderr
   match=re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+)',run.stdout);assert match and int(match[1])==0
   assert binary.read_bytes()==(ROOT/f'build/refine/app{case}_software_rtl.bin').read_bytes(),case
   rows.append({'case':case,'cycles':int(match[2]),'instret':int(match[3]),'software_bit_match':True,**meta,
    'output_sha256':hashlib.sha256(binary.read_bytes()).hexdigest()});print('POLKADOT_APP_PASS',case,match[2],flush=True)
  (reports/'applications.json').write_text(json.dumps({'passed':True,'sources':hashes,'runs':rows},indent=2)+'\n')
 else:
  yosys=os.environ.get('YOSYS','yosys')
  top=ROOT/'rtl/rv32_physical_top.sv';net=build/'netlist.json'
  # The full parallel binary64 adder exceeds Yosys's default 4000-unroll
  # safety cap in the ECP5 technology library. Raising the frontend cap does
  # not change arithmetic or optimization, and preserves every check pass.
  script='verilog_defaults -add -unroll-limit 10000; read_slang --top rv32_physical_top -G ENABLE_XACC=1 '+' '.join(map(str,sources+[top]))+f'; synth_ecp5 -top rv32_physical_top -json {net}; check; stat'
  with (reports/'synthesis.log').open('w') as log:subprocess.run([yosys,'-Q','-T','-p',script],cwd=ROOT,check=True,stdout=log,stderr=subprocess.STDOUT)
  print('POLKADOT_MAPPED',flush=True);runs=[]
  for seed in (1,2,3):
   report=reports/f'seed{seed}.json'
   cmd=['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6','--json',str(net),'--freq','25','--seed',str(seed),
    '--lpf-allow-unconstrained','--report',str(report),'--detailed-timing-report','--textcfg',str(build/f'seed{seed}.config')]
   with (reports/f'seed{seed}.log').open('w') as log:run=subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
   row={'seed':seed,'exit_code':run.returncode,'timing_passed':run.returncode==0,'command':cmd}
   if report.exists():row['metrics']=json.loads(report.read_text())
   runs.append(row);print('POLKADOT_ROUTE',seed,run.returncode,flush=True)
  hashes[top.relative_to(ROOT).as_posix()]=hashlib.sha256(top.read_bytes()).hexdigest()
  result={'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':25,'sources':hashes,
   'netlist_sha256':hashlib.sha256(net.read_bytes()).hexdigest(),'runs':runs,
   'boundary':'Same full CPU/debug mux/automatically assigned pins as XACC and CVFPU; no board or external-memory timing',
   'yosys':subprocess.check_output([yosys,'-V'],text=True).strip(),
   'nextpnr':subprocess.run(['nextpnr-ecp5','--version'],capture_output=True,text=True).stderr.strip()}
  (reports/'physical.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
