#!/usr/bin/env python3
"""Check published hardware/integration receipts without local build products."""
import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data).hexdigest()
def read(path):return json.loads((ROOT/path).read_text())
def sources(report):
 for key,want in {**report.get('sources',{}),**report.get('source_sha256',{})}.items():
  path=key.replace('\\','/')
  # Generated core and simulator files are artifacts, not tracked sources.
  if '/build/' in path or path.startswith('build/'):continue
  assert digest((ROOT/path).read_bytes())==want,('stale source',path)
def archive(directory,info):
 path=ROOT/directory/info['file'];assert digest(path.read_bytes())==info['sha256'],path
 with zipfile.ZipFile(path) as z:
  for name,want in info['entries'].items():assert digest(z.read(name))==want,(path,name)
def main():
 checks=[]
 for name in ('validation','validation_chisel'):
  j=read('results/axi/'+name+'.json');assert j['passed'] and j['commands']==8635 and j['rounding_checks']==1005 and j['negative_control_rejected']
  sources(j);checks.append(name)
 generated=read('results/axi/mycpu_build.json');assert generated['passed'];sources(generated)
 path=ROOT/'results/axi/chisel_generated.zip';assert digest(path.read_bytes())==generated['archive_sha256']
 with zipfile.ZipFile(path) as z:
  for name,want in generated['generated_sha256'].items():assert digest(z.read(name))==want,name
  for name,want in read('results/axi/validation_chisel.json')['sources'].items():
   if '/build/' in name:assert digest(z.read(name))==want,name
 checks.append('course_bundle_chisel_generated_rtl')
 originals={(r['case'],r['mode']):r for r in read('results/refine/applications_core_verilator.json')['runs']}
 for path,count in [('results/axi/applications.json',10),('results/polkadot/applications.json',8)]:
  j=read(path);assert j['passed'] and len(j['runs'])==count;sources(j)
  assert set(r['case'] for r in j['runs'])==set(range(8))
  for r in j['runs']:assert r['software_bit_match'] and r['output_sha256']==originals[r['case'],'software']['output_sha256']
  checks.append(path)
 p=read('results/polkadot/oracle.json');assert p['characterization_completed'] and p['rounding_checks']==6000
 assert p['value_mismatches']==0 and p['flag_mismatches']==150 and len(p['mismatches'])==150;sources(p)
 checks.append('public_exact_dot_oracle_with_retained_flag_differences')
 heat=read('results/polkadot/heat_scaling.json');sources(heat)
 reference={r['n']:r for r in read('results/refine/heat_scaling.json')['runs'] if r['mode']=='native'}
 assert heat['passed'] and [r['n'] for r in heat['runs']]==[31,63,127]
 for r in heat['runs']:
  original=reference[r['n']]
  assert r['output_bit_match'] and r['output_sha256']==original['stdout_sha256']
  assert r['elf_sha256']==original['elf_sha256'] and r['instret']==original['retired_instructions']
 checks.append('public_exact_dot_heat_scaling_same_elf_and_solution')
 for mode in ('acc','fma'):
  j=read(f'results/physical/{mode}_summary.json');sources(j)
  assert [r['seed'] for r in j['runs']]==[1,2,3]
  assert all(r['timing_passed'] and next(iter(r['metrics']['fmax'].values()))['achieved']>=25 for r in j['runs'])
  archive('results/physical',j['raw_archive']);checks.append(mode+'_25mhz_three_seeds')
 if (ROOT/'results/polkadot/physical.json').exists():
  j=read('results/polkadot/physical.json');sources(j)
  assert [r['seed'] for r in j['runs']]==[1,2,3]
  archive('results/polkadot',j['raw_archive']);checks.append('public_exact_dot_route_outcomes')
 for mode in ('acc','polkadot'):
  path=f'results/physical_nomfs/{mode}_summary.json'
  if not (ROOT/path).exists():continue
  j=read(path);sources(j);archive('results/physical_nomfs',j['raw_archive'])
  assert '&mfs' not in j['mapping_script']
  assert [r['seed'] for r in j['runs']]==[1,2,3]
  for r in j['runs']:
   clocks=list(r.get('metrics',{}).get('fmax',{}).values())
   assert r['timing_passed']==(r['exit_code']==0 and bool(clocks) and all(c['achieved']>=25 for c in clocks))
   if not clocks:assert r['exit_code']!=0 and r['errors']
  checks.append(mode+'_matched_no_mfs_outcomes')
 report={'passed':True,'checked':checks,'boundary':'Receipt/source/archive consistency and retained outcomes; not board validation or a global SOTA proof'}
 (ROOT/'results/axi/final_checks.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':main()
