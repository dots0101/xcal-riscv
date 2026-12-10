#!/usr/bin/env python3
"""Mesh-convergence and hardware comparison for the complete heat solve."""
import hashlib,json,os,struct,subprocess,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
def main():
 cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc');rows=[]
 for n in (31,63,127):
  h=1/(n+1);xx=np.arange(1,n+1)*h;km=np.exp(.7*(xx-h/2))/h**2;kp=np.exp(.7*(xx+h/2))/h**2
  mat=np.diag(km+kp)+np.diag(-km[1:],-1)+np.diag(-kp[:-1],1)
  rhs=np.exp(.7*xx)*(np.pi**2*np.sin(np.pi*xx)-.7*np.pi*np.cos(np.pi*xx));expected=np.linalg.solve(mat,rhs)
  for mode,macro in [('native',0),('fma',5),('fma_xsum',6)]:
   stem=f'heat{n}_{mode}';elf=ROOT/f'build/refine/{stem}.elf';output=elf.with_suffix('.bin');report=ROOT/f'results/refine/{stem}.json'
   cmd=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin','-fno-stack-protector',
    '-ffunction-sections','-fdata-sections','-ffp-contract=off','-Iinclude','-Ivendor/xsum','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld',
    '-DXCAL_TARGET=1','-DBENCH_CASE=7',f'-DBENCH_HEAT_N={n}',f'-DXCAL_DOT_NATIVE={int(mode=="native")}',
    *([f'-DXCAL_BENCH_REDUCTION={macro}'] if macro else []),'examples/start.S','examples/refine_bench.c','src/xc_vector.c','src/xc_acc.c','src/xcalculus.c','src/xcal_ref.c','src/xc_memory.c',
    *(['tools/fma_adapter.c','build/refine/xsum.o'] if macro else []),'build/libxc_math_rv32.a','-lgcc','-o',str(elf)]
   subprocess.run(cmd,cwd=ROOT,check=True,capture_output=True)
   subprocess.run([sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator','verilator','--enable-xacc' if mode=='native' else '--enable-fma',
    '--max-cycles','2000000000','--timeout','900','--json',str(report),'--stdout-out',str(output)],check=True,capture_output=True)
   raw=output.read_bytes();v=struct.unpack('<20d',raw[:160]);status=struct.unpack('<4I',raw[160:]);assert status[0]==0
   error=max(abs(v[i+3]-expected[i]) for i in range(17));assert error<1e-8 and v[1]<np.linalg.norm(rhs)*1e-10
   row=json.loads(report.read_text());row.update(n=n,mode=mode,manufactured_error=v[0],true_residual=v[1],iterations=int(v[2]),reference_max_error=error);rows.append(row)
   print(stem,row['cycles'],'iterations',int(v[2]),'discretization error',v[0],flush=True)
 for mode in ('native','fma','fma_xsum'):
  rr=[r for r in rows if r['mode']==mode]
  for a,b in zip(rr,rr[1:]):assert 3.8<a['manufactured_error']/b['manufactured_error']<4.2
 result={'passed':True,'problem':"-(exp(0.7*x)*u')'=f, u(0)=u(1)=0, manufactured u=sin(pi*x)",
  'reference':'NumPy dense solve of the same conservative discretization, plus second-order mesh convergence against analytic solution',
  'output_scope':'First 17 solution entries, global max discretization error, and true residual norm; not a field dataset',
  'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['examples/refine_bench.c','src/xc_vector.c','src/xc_acc.c','rtl/rv32_xcal_core.sv']},'runs':rows}
 (ROOT/'results/refine/heat_scaling.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
