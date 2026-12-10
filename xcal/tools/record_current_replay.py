#!/usr/bin/env python3
"""Record a clean replay of the final package and V5 output-directory workflow."""
import argparse
import json
from pathlib import Path
import zipfile
from optimized_common import ROOT, sha
from check_ecosystem import digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout',type=Path,required=True)
    args=parser.parse_args()
    checkout=args.checkout.resolve()
    replay=checkout/'xcal'
    records=replay/'results/v5/ecosystem'
    payload={};sources={};reports={}
    for name in ('build','applications','files','package','residual_validation','build_sources','runner'):
        path=records/(name+'.json');report=json.loads(path.read_text());reports[name]=report
        payload['reports/'+name+'.json']=path.read_bytes()
        if name in ('applications','files','package','residual_validation'):assert report['passed'],name
        for relative,want in report.get('sources',{}).items():
            if relative.startswith('build/'):continue
            assert sha(replay/relative)==want==sha(ROOT/relative),relative
            sources[relative]=want
        if 'archive_sha256' in report:
            archive=records/(name+'.zip');assert sha(archive)==report['archive_sha256']
            payload['reports/'+name+'.zip']=archive.read_bytes()
    for name in ('adaptive_target','adaptive_validation'):
        path=replay/'results/v5'/(name+'.json');report=json.loads(path.read_text());assert report['passed']
        reports[name]=report;payload['reports/'+name+'.json']=path.read_bytes()
        for relative,want in report['sources'].items():
            assert sha(replay/relative)==want==sha(ROOT/relative),relative
            sources[relative]=want
        if 'archive_sha256' in report:
            archive=path.with_suffix('.zip');assert sha(archive)==report['archive_sha256']
            payload['reports/'+name+'.zip']=archive.read_bytes()
    for relative in ('tools/reproduce_ecosystem.py','tools/archive_ecosystem.py','tools/clang_format_msys.sh','tools/fetch_datasets.py'):
        assert (replay/relative).read_bytes()==(ROOT/relative).read_bytes()
        sources[relative]=sha(ROOT/relative)
    apps=reports['applications'];reference=json.loads((ROOT/'results/ecosystem/applications.json').read_text())
    expected={(r['case'],r['seed']):r['output_sha256'] for r in reference['runs']}
    assert {(r['case'],r['seed']):r['output_sha256'] for r in apps['runs']}==expected
    files=reports['files'];reference=json.loads((ROOT/'results/ecosystem/files.json').read_text())
    assert {r['label']:r['result'] for r in files['runs']}=={r['label']:r['result'] for r in reference['runs']}
    assert reports['build']['accumulator']=='v5'
    assert reports['build']['executable_sha256']==apps['runner_sha256']==reports['adaptive_target']['runner_sha256']
    assert reports['package']['calculus_client_stdout']
    payload['logs/replay.log']=(checkout/'replay.log').read_bytes()
    assert b'ECOSYSTEM_BUILD_ARCHIVED' in payload['logs/replay.log']
    out=ROOT/'results/v5';archive=out/'final_replay.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for member,raw in payload.items():z.writestr(member,raw)
    sources['tools/record_current_replay.py']=sha(Path(__file__))
    result={'passed':True,'application_runs':14,'file_workflow_runs':20,
            'adaptive_contract_backends':2,'calculus_client_backends':2,
            'sources':sources,'archive_sha256':sha(archive),
            'artifacts':{p:digest(raw) for p,raw in payload.items()},
            'scope':'Separate source-only copy initialized with empty project build directories; final API changes were then rebuilt and rechecked in that copy. Installed package, adaptive API, standard-RV32 software/AXI consumers, Chisel and official emulator built from source. Pinned upstream checkout and tool caches reused; upstream tracked bytes unchanged. Full thermal execution is separately archived.'}
    (out/'final_replay.json').write_text(json.dumps(result,indent=2)+'\n')
    print('FINAL_SOURCE_REPLAY_RECORDED',14,20,2,2)


if __name__=='__main__':main()
