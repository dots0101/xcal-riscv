#!/usr/bin/env python3
"""Reject stale source receipts and compare final interpreter/RTL outputs."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 directory=ROOT/'results/refine';checks=[]
 for name in ['applications_core_verilator','applications_emu','vector','acc_oracle','acc_rtl','acc_rtl_parallel',
              'heat_scaling','fma_validation','mp_kernel','legacy_ranges','xacc_wait2','xacc_cpu_reset','xacc_disabled']:
  report=json.loads((directory/(name+'.json')).read_text());assert report['passed'],name
  for path,want in {**report.get('sources',{}),**report.get('source_sha256',{})}.items():
   assert hashlib.sha256((ROOT/path.replace('\\','/')).read_bytes()).hexdigest()==want,('stale source',name,path)
  checks.append(name)
 rtl=json.loads((directory/'applications_core_verilator.json').read_text())['runs']
 emu={(x['case'],x['mode']):x for x in json.loads((directory/'applications_emu.json').read_text())['runs']}
 assert len(rtl)==64 and len(emu)==48
 for row in rtl:
  if row['mode'] in ('software','native','fma_xsum'):assert row['numerical_tolerance_passed'],row['elf']
  key=(row['case'],row['mode'])
  if key in emu:
   other=emu[key]
   assert row['output_sha256']==other['output_sha256'] and row['retired_instructions']==other['retired_instructions'],key
  elf=ROOT/'build/refine'/row['elf']
  if elf.exists():assert hashlib.sha256(elf.read_bytes()).hexdigest()==row['elf_sha256'],('ELF changed',elf)
 native=next(r for r in rtl if r['case']==0 and r['mode']=='native')
 for name in ('xacc_wait2','xacc_cpu_reset'):
  report=json.loads((directory/(name+'.json')).read_text());assert report['stdout_sha256']==native['output_sha256']
 assert json.loads((directory/'xacc_cpu_reset.json').read_text())['reset_performed']
 # A deliberately difficult cancellation case must remain visible.
 assert not next(r for r in rtl if r['case']==0 and r['mode']=='sequential')['numerical_tolerance_passed']
 assert not next(r for r in rtl if r['case']==0 and r['mode']=='fma')['numerical_tolerance_passed']
 report={'passed':True,'checked_reports':checks,'clocked_applications':64,'interpreter_rtl_equal':48,
  'negative_controls':['sequential dot cancellation','plain FMA dot cancellation'],
  'note':'Does not validate the historical pre-review Icarus benchmark receipts against current sources.'}
 (directory/'final_checks.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':main()
