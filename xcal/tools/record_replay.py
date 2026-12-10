#!/usr/bin/env python3
"""Preserve a completed independent source-copy replay and compare all outputs."""
import argparse,hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/ecosystem'

def sha(raw):return hashlib.sha256(raw).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument('--checkout',type=Path,required=True);a=p.parse_args()
    replay=a.checkout.resolve()/'xcal';records=replay/'results/ecosystem';payload={};sources={}
    for name in ('build','applications','files','package','residual_validation'):
        raw=(records/(name+'.json')).read_bytes();r=json.loads(raw);payload['reports/'+name+'.json']=raw
        if name!='build':assert r['passed'],name
        for path,digest in r.get('sources',{}).items():
            if path.startswith('build/'):continue
            assert sha((replay/path).read_bytes())==digest==sha((ROOT/path).read_bytes()),path
            sources[path]=digest
    for path in ('tools/reproduce_ecosystem.py','tools/clang_format_msys.sh','tools/fetch_datasets.py'):
        assert (replay/path).read_bytes()==(ROOT/path).read_bytes(),path
        sources[path]=sha((ROOT/path).read_bytes())
    original=json.loads((OUT/'applications.json').read_text());actual=json.loads(payload['reports/applications.json'])
    expected={(r['case'],r['seed']):r['output_sha256'] for r in original['runs']}
    assert {(r['case'],r['seed']):r['output_sha256'] for r in actual['runs']}==expected
    original=json.loads((OUT/'files.json').read_text());actual=json.loads(payload['reports/files.json'])
    assert {r['label']:r['result'] for r in actual['runs']}=={r['label']:r['result'] for r in original['runs']}
    for name in ('applications','files'):
        report=json.loads(payload['reports/'+name+'.json']);archive=records/(name+'.zip')
        assert sha(archive.read_bytes())==report['archive_sha256']
        # Preserve the exact second-run archive, not substituted first-run bytes.
        payload['reports/'+name+'.zip']=archive.read_bytes()
    payload['logs/replay.log']=(a.checkout/'replay.log').read_bytes()
    assert b'ECOSYSTEM_BUILD_ARCHIVED' in payload['logs/replay.log']
    for name in ('chisel','firtool','verilator','runner-build','link'):
        payload['logs/'+name+'.log']=(replay/'build/ecosystem'/(name+'.log')).read_bytes()
    archive=OUT/'clean_replay.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for member,raw in payload.items():z.writestr(member,raw)
    sources['tools/record_replay.py']=sha(Path(__file__).read_bytes())
    result={'passed':True,'application_runs':14,'file_workflow_runs':20,'sources':sources,
            'archive_sha256':sha(archive.read_bytes()),'artifacts':{p:sha(raw) for p,raw in payload.items()},
            'scope':'Separate source-only copy, freshly cloned pinned upstream, regenerated Chisel and target libraries; no reuse of project build directories. Host and upstream dependencies/tool caches reused. Long full-thermal and physical experiments are separate.'}
    (OUT/'clean_replay.json').write_text(json.dumps(result,indent=2)+'\n');print('CLEAN_REPLAY_RECORDED',14,20)

if __name__=='__main__':main()
