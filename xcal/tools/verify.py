#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproduce verification, stop on failures, preserve logs and exact source hashes."""
import argparse, hashlib, json, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--full',action='store_true')
    parser.add_argument('--reuse-mp',action='store_true',help='Reuse passed MP evidence only after checking every recorded source/ELF SHA-256.')
    args=parser.parse_args();py=sys.executable
    required=['cc','riscv64-unknown-elf-gcc','riscv64-unknown-elf-objdump','qemu-riscv32']
    if args.full:required+=['iverilog','vvp','yosys']
    missing=[name for name in required if not shutil.which(name)]
    if missing:raise SystemExit('Missing programs on PATH: '+', '.join(missing))
    if not (ROOT/'build/numeric_demo').exists():raise SystemExit('Run make build first')
    reused=[]
    if args.reuse_mp:
        evidence=ROOT/'results/mp_validation.json';data=json.loads(evidence.read_text())
        if not data.get('passed'):raise SystemExit('MP evidence is not passed')
        for section in ('source_sha256','elf_sha256'):
            mapping=data.get(section,{})
            if not mapping:raise SystemExit('MP evidence lacks '+section)
            for relative,expected in mapping.items():
                path=ROOT/relative
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
                    raise SystemExit('MP evidence is stale: '+relative)
        for record in data['records']:
            if not record.get('host_target_identical'):raise SystemExit('MP target check missing')
            if args.full and not record.get('xcal_comparison',{}).get('passed'):
                raise SystemExit('MP Xcal comparison missing')
        reused.append({'evidence':'results/mp_validation.json','sha256':hashlib.sha256(evidence.read_bytes()).hexdigest(),
                       'source_and_elf_hashes_verified':True,'passed':True})
    commands=[
        [py,'tests/test_math.py','--samples','256','--target'],
        [py,'-m','unittest','discover','-s','tests','-p','test_rv32emu.py','-v'],
        [py,'tests/test_calculus.py'],[py,'tests/test_dual.py'],
        [py,'tests/test_integral_modes.py'],[py,'tests/test_fast.py'],
        [py,'tools/benchmark.py'],
        [py,'-m','unittest','discover','-s','tests','-p','test_highprec.py','-v'],
    ]
    if not args.reuse_mp:commands.append([py,'tests/test_mp.py','--target']+(['--custom'] if args.full else []))
    commands.append([py,'tools/certify_examples.py','--require-mp'])
    if args.full:commands+=[
        [py,'tools/test_rtl.py','--formal','--synth'],
        [py,'tools/test_core.py','--selftest'],
        [py,'tools/test_core.py','--benchmarks'],
        [py,'tools/test_core.py','--synth'],
    ]
    logs=ROOT/'results/reproduce';logs.mkdir(parents=True,exist_ok=True)
    report={'profile':'full' if args.full else 'software','passed':False,'reused_evidence':reused,'runs':[]}
    for i,cmd in enumerate(commands):
        print(f'[{i+1}/{len(commands)}] '+ ' '.join(cmd),flush=True)
        path=logs/f'{i+1:02d}.log';started=time.monotonic()
        with path.open('w') as stream:
            completed=subprocess.run(cmd,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
        report['runs'].append({'command':cmd,'exit_code':completed.returncode,
            'seconds':time.monotonic()-started,'log':str(path.relative_to(ROOT))})
        (ROOT/'results/verification_run.json').write_text(json.dumps(report,indent=2)+'\n')
        if completed.returncode:
            print(path.read_text()[-6000:]);raise SystemExit(completed.returncode)
        print('PASS',flush=True)
    extensions={'.c','.h','.sv','.py','.S','.ld'}
    report['source_sha256']={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in ['src','include','rtl','tools','tests','examples']
        for path in sorted((ROOT/folder).rglob('*')) if path.is_file() and path.suffix in extensions}
    report['passed']=True
    (ROOT/'results/verification_run.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Verification complete: '+report['profile'],flush=True)
if __name__=='__main__':main()

