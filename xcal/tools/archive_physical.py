#!/usr/bin/env python3
"""Keep complete timing paths/logs in lossless archives and compact summaries."""
import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def archive(directory,summary_name,prefix):
 path=directory/summary_name
 if not path.exists():return
 data=json.loads(path.read_text());files=[]
 for row in data['runs']:
  report=directory/f'{prefix}seed{row["seed"]}.json'
  log=report.with_suffix('.log')
  for f in (report,log):
   if f.exists():files.append(f)
  if 'metrics' in row:row['metrics']={k:v for k,v in row['metrics'].items() if k in ('fmax','utilization')}
 synthesis=directory/(prefix+'synthesis.log')
 if synthesis.exists():files.append(synthesis)
 target=directory/(prefix+'raw.zip')
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for f in files:z.write(f,f.name)
 data['raw_archive']={'file':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
  'entries':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
 path.write_text(json.dumps(data,indent=2)+'\n')
 print('ARCHIVED',target.name,target.stat().st_size)
if __name__=='__main__':
 for mode in ('acc','fma','base'):archive(ROOT/'results/physical',mode+'_summary.json',mode+'_')
 archive(ROOT/'results/polkadot','physical.json','')
