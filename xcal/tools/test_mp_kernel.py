#!/usr/bin/env python3
"""Fresh full-CPU cycles for bounded 128/256/512-bit LibBF workloads."""
import hashlib,json,os,struct,subprocess,sys
from pathlib import Path
import mpmath as mp
ROOT=Path(__file__).resolve().parents[1]
def main():
 rows=[]
 for bits in (128,256,512):
  outputs=[]
  for mode in ('base','custom','umac_only'):
   stem=f'mp{bits}_{mode}';elf=ROOT/f'build/refine/mp{bits}_{"base" if mode=="base" else "custom"}.elf'
   report=ROOT/f'results/refine/{stem}_core.json';output=ROOT/f'build/refine/{stem}.bin'
   cmd=[sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator','verilator','--json',str(report),'--stdout-out',str(output),'--max-cycles','50000000']
   if mode=='umac_only':cmd+=['--umac-only']
   subprocess.run(cmd,capture_output=True,check=True)
   raw=output.read_bytes();assert len(raw)==16
   value,flags,precision=struct.unpack('<dII',raw);assert precision==bits
   with mp.workprec(bits):
    a=mp.mpf('1.23456789012345678901234567890123456789');b=mp.mpf('0.987654321098765432109876543210987654321')
    for i in range(8):a=a*b+b
    expected=float(a)
   assert value==expected,(stem,value,expected)
   emu_report=ROOT/f'results/refine/{stem}_emu.json'
   emu=ROOT/'build/refine'/('rv32fast.exe' if os.name=='nt' else 'rv32fast')
   emu_raw=subprocess.run([str(emu),str(elf),'--json',str(emu_report)],capture_output=True,check=True).stdout
   assert emu_raw==raw
   counts=json.loads(emu_report.read_text())
   outputs.append(raw);row=json.loads(report.read_text());row.update(bits=bits,mode=mode,reference=expected,numerical_status=flags);assert row['retired_instructions']==counts['retired_instructions'];row.update(custom_instructions=counts['custom_count'],custom_histogram=counts['custom_histogram']);rows.append(row)
   print(stem,row['cycles'],value,flush=True)
  assert outputs[0]==outputs[1]==outputs[2]
 result={'passed':True,'workload':'Parse two arbitrary decimal inputs; eight multiplications/additions at selected precision; final binary64 output, allocation and I/O included',
  'scope':'Bounded multiprecision kernel; not a rerun of the long 512-bit li root/integration demo',
  'oracle':'independent mpmath arithmetic at the same precision, followed by binary64 rounding',
  'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['examples/mp_kernel.c','rtl/rv32_xcal_core.sv','rtl/xcal_unit.sv','rtl/xcal_umac_unit.sv']},'runs':rows}
 (ROOT/'results/refine/mp_kernel.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
