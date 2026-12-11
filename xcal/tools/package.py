#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Create one portable source/evidence package, including selected built ELFs."""
import argparse, hashlib, json, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT.parent/'Xcal_RISC-V_Calculus_Complete.zip');args=p.parse_args()
    for name in ['docs/RESULTS_ZH_TW.md','results/verification_run.json','results/highprec.json','results/mp_validation.json']:
        if not (ROOT/name).is_file():raise SystemExit('Required final evidence missing: '+name)
    verification=json.loads((ROOT/'results/verification_run.json').read_text())
    if not verification.get('passed'):raise SystemExit('Verification has not passed')
    mp_path=ROOT/'results/mp_validation.json';mp=json.loads(mp_path.read_text())
    cert=json.loads((ROOT/'results/highprec.json').read_text()).get('native_mp_string_certificates',{})
    if not cert.get('passed') or cert.get('source_sha256')!=hashlib.sha256(mp_path.read_bytes()).hexdigest():
        raise SystemExit('Regenerate tools/certify_examples.py --require-mp after MP validation')
    mappings=[mp.get('source_sha256',{}),mp.get('elf_sha256',{}),verification.get('source_sha256',{})]
    for mapping in mappings:
        for relative,digest in mapping.items():
            path=ROOT/relative
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise SystemExit('Stale verification evidence: '+relative)
    paths=[]
    for name in ['README.md','SPEC.md','LICENSE','Makefile','requirements-highprec.txt']:
        path=ROOT/name
        if not path.exists():raise SystemExit('Required file missing: '+name)
        paths.append(path)
    for folder in ['docs','include','src','rtl','examples','tests','tools','vendor','results']:
        paths.extend(path for path in (ROOT/folder).rglob('*') if path.is_file()
                     and '__pycache__' not in path.parts and path.suffix not in ('.pyc','.o','.vvp','.hex'))
    built=['build/bench/*.elf','build/bench/*.dis','build/mp-rv32*/*.elf',
           'build/mp-host/mp_demo_*','build/mp-host/mp_suite*','build/mp-host-nocache/mp_demo_*',
           'build/mp_heap.elf','build/math-target-test/math_rv32.elf','build/core_selftest/*.elf','build/numeric_demo',
           'build/numeric_demo_rv32.elf','build/integral_modes.elf','build/rv32fast',
           'build/libxc*.a','build/libxc_math.so','build/build_project.json']
    for pattern in built:paths.extend(path for path in ROOT.glob(pattern) if path.is_file())
    paths=sorted(set(paths));manifest=''.join(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(ROOT).as_posix()+'\n' for path in paths)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for path in paths:archive.write(path,'xcal/'+path.relative_to(ROOT).as_posix())
        archive.writestr('xcal/MANIFEST.sha256',manifest)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:raise SystemExit('Archive CRC check failed')
        for line in manifest.splitlines():
            digest,name=line.split('  ',1)
            if hashlib.sha256(archive.read('xcal/'+name)).hexdigest()!=digest:
                raise SystemExit('Archive manifest check failed: '+name)
    print(json.dumps({'file':str(args.output.resolve()),'files':len(paths)+1,'bytes':args.output.stat().st_size,
        'sha256':hashlib.sha256(args.output.read_bytes()).hexdigest()}))
if __name__=='__main__':main()
