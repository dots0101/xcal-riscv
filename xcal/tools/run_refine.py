#!/usr/bin/env python3
"""Reproducible numerical/application comparison; optionally clocked RTL.

mpmath/numpy are host-only validation tools. No reference replaces target code.
"""
import argparse,concurrent.futures,hashlib,json,math,os,struct,subprocess,sys
from pathlib import Path
import mpmath as mp
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
MODES=['software','native','sequential','neumaier','xsum_small','xsum_large']
def expected(case):
 mp.mp.dps=90
 seed=0x13579bd;a=[];b=[]
 for i in range(256):
  seed=(1664525*seed+1013904223)&0xffffffff;a.append(((seed>>8)-0x800000)*2**-18)
  seed=(1664525*seed+1013904223)&0xffffffff;b.append(((seed>>8)-0x800000)*2**-19)
 if case==0:return [float(sum(mp.mpf(x)*mp.mpf(y) for x,y in zip(a,b))),1]
 if case==1:return [float(sum(mp.mpf(a[i*16+k])*mp.mpf(b[k*8+j]) for k in range(16))) for i in range(8) for j in range(8)][:20]
 if case==2:
  basis=[lambda x:2*x*x-3*x+1,lambda x:4*x*(1-x),lambda x:2*x*x-x]
  return [float(mp.quad(lambda x:mp.exp(mp.mpf(.7)*x)*basis[i](x)*basis[j](x),[0,1])) for i in range(3) for j in range(3)]
 if case==3:return [.7*-1.2+math.sin(.3),.7*.7+.3,-1.2*.3,-1.2,.7,math.cos(.3),1.4,0,1,0,.3,-1.2,-2.4,-.7,math.cos(.3),.7]
 if case==4:return [math.pi]
 if case==5:
  p=mp.mpf(.7);return [float(mp.exp(p)*(mp.ei(2-p)-mp.ei(-p)))]
 if case==6:return [1/1.3,1/1.3**2,2/1.3**3]
 if case==7:
  n=31;h=1/(n+1);xx=np.arange(1,n+1)*h;km=np.exp(.7*(xx-h/2))/h**2;kp=np.exp(.7*(xx+h/2))/h**2
  mat=np.diag(km+kp)+np.diag(-km[1:],-1)+np.diag(-kp[:-1],1)
  rhs=np.exp(.7*xx)*(math.pi**2*np.sin(math.pi*xx)-.7*math.pi*np.cos(math.pi*xx))
  return np.linalg.solve(mat,rhs).tolist()
def main():
 p=argparse.ArgumentParser();p.add_argument('--rtl',action='store_true');p.add_argument('--simulator',choices=['icarus','verilator'],default='icarus');p.add_argument('--cases',default='0,1,2,3,4,5,6,7');p.add_argument('--modes',default=','.join(MODES));p.add_argument('--jobs',type=int,default=2);a=p.parse_args()
 modes=a.modes.split(',');cases=list(map(int,a.cases.split(',')));references={i:expected(i) for i in cases}
 out=ROOT/'results/refine';build=ROOT/'build/refine'
 source_files=[ROOT/p for p in ['rtl/rv32_xcal_core.sv','rtl/xcal_unit.sv','rtl/xcal_umac_unit.sv','rtl/xc_acc_unit.sv','src/xc_acc.c','src/xc_vector.c','examples/refine_bench.c','rtl/xc_fma_unit.sv','tools/fma_adapter.c']]
 source_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
 if any(m.startswith('fma') for m in modes) and (not a.rtl or a.simulator!='verilator'):p.error('FMA comparisons require clocked Verilator')
 if a.rtl and a.simulator=='icarus':
  for native in (False,True):
   target=ROOT/'build'/('core_acc.vvp' if native else 'core.vvp')
   subprocess.run(['iverilog','-g2012','-s','tb_core','-P',f'tb_core.ENABLE_XACC={int(native)}','-o',str(target),
    *map(str,[ROOT/'rtl/xcal_unit.sv',ROOT/'rtl/xcal_umac_unit.sv',ROOT/'rtl/xc_acc_unit.sv',ROOT/'rtl/rv32_xcal_core.sv',ROOT/'tests/tb_core.sv'])],check=True)
 def run(case,mode):
  stem=f'app{case}_{mode}';elf=build/(stem+'.elf');report=out/(stem+('_verilator' if a.rtl and a.simulator=='verilator' else '_core' if a.rtl else '_emu')+'.json')
  binary=build/(stem+('_rtl' if a.rtl else '_emu')+'.bin')
  if a.rtl:
   cmd=[sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator',a.simulator,'--no-compile','--json',str(report),'--stdout-out',str(binary),'--max-cycles','100000000','--timeout','900']
   if mode=='native':cmd+=['--enable-xacc']
   if mode in ('fma','fma_xsum'):cmd+=['--enable-fma']
  else:cmd=[str(build/('rv32fast.exe' if os.name=='nt' else 'rv32fast')),str(elf),'--json',str(report)]
  proc=subprocess.run(cmd,capture_output=True,timeout=950)
  if proc.returncode:raise RuntimeError(stem+' '+proc.stderr.decode(errors='replace')+' '+proc.stdout.decode(errors='replace')[:1200])
  raw=binary.read_bytes() if a.rtl else proc.stdout
  if not a.rtl:binary.write_bytes(raw)
  if len(raw)!=176:raise AssertionError((stem,'output bytes',len(raw)))
  values=struct.unpack('<20d',raw[:160]);status=struct.unpack('<4I',raw[160:]);ref=references[case]
  if status[0]!=0:raise AssertionError((stem,status))
  if case==7:
   error=max(abs(x-y) for x,y in zip(values[3:20],ref[:17]));acceptable=error<1e-8 and values[0]<.002 and values[1]<1e-8
  else:
   error=max(abs(x-y) for x,y in zip(values,ref));acceptable=all(abs(x-y)<=max(1e-10,abs(y)*1e-11) for x,y in zip(values,ref))
  row=json.loads(report.read_text());row.update(case=case,mode=mode,values=list(values),status=list(status),
   numerical_max_absolute_error=error,numerical_tolerance_passed=bool(acceptable),elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest(),output_sha256=hashlib.sha256(raw).hexdigest())
  # Accuracy failures of weaker baselines are data, not hidden exclusions.
  if mode in ('software','native') and not acceptable:raise AssertionError((stem,error,values,ref))
  row['sources']=source_hashes
  report.write_text(json.dumps(row,indent=2)+'\n')
  print(stem,'cycles' if a.rtl else 'instret',row['cycles'] if a.rtl else row['retired_instructions'],'accuracy',acceptable,flush=True)
  return row
 rows=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
  for future in concurrent.futures.as_completed([pool.submit(run,c,m) for c in cases for m in modes]):rows.append(future.result())
 for case in cases:
  pair=[r for r in rows if r['case']==case and r['mode'] in ('native','software')]
  if len(pair)==2 and pair[0]['output_sha256']!=pair[1]['output_sha256']:raise AssertionError(('native/software bit mismatch',case))
 rows.sort(key=lambda r:(r['case'],r['mode']))
 if source_hashes!={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}:raise RuntimeError('Sources changed during the run; results are not accepted')
 result={'passed':True,'simulator':a.simulator if a.rtl else 'instruction interpreter','measurement':'actual clocked RTL cycles' if a.rtl else 'architectural instruction counts; not cycle timing',
  'numerical_contracts':{'software':'full exact products and sum','native':'full exact products and sum',
  'sequential':'rounded product and rounded sequential sum','neumaier':'rounded products and compensated sum',
  'xsum_small':'upstream xsum, exact sum of rounded products','xsum_large':'upstream xsum, exact sum of rounded products','fma':'upstream CVFPU FP64 FMA; one rounding per product-add','fma_xsum':'CVFPU TwoProduct + upstream xsum; guarded full-range software fallback; numeric value only, no flags'},
  'cost_boundary':'Includes runtime data generation, program start, input load, reduction setup/readout, output stores and execution-environment calls. No context switch or OS.',
  'sources':source_hashes,'runs':rows}
 (out/('applications_core_verilator.json' if a.rtl and a.simulator=='verilator' else 'applications_core.json' if a.rtl else 'applications_emu.json')).write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
