#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Ablate only the node cache, including setup, on the final RV32 program."""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def run(command,timeout=1800):
    start=time.perf_counter()
    process=subprocess.run([str(v) for v in command],capture_output=True,text=True,timeout=timeout)
    if process.returncode:
        raise RuntimeError(process.stdout+process.stderr)
    return process.stdout,time.perf_counter()-start

def numerical_output(row):
    return {key:value for key,value in row.items() if key not in
            ('generated_nodes','reused_nodes','cache_evictions')}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bits',type=int,default=512)
    args=parser.parse_args()
    validation=json.loads((ROOT/'results/mp_validation.json').read_text())
    assert validation['passed']
    for name,digest in validation['source_sha256'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    cached=next(row for row in validation['records'] if row['precision_bits']==args.bits)
    measured=cached['xcal_comparison']
    for variant in ('baseline','xcal'):
        record=measured[variant]
        assert hashlib.sha256((ROOT/record['elf']).read_bytes()).hexdigest()==record['elf_sha256']
    text,_=run(['python3',ROOT/'tools/build_mp.py','--target','both','--bits',args.bits,'--no-node-cache'])
    print(text,end='',flush=True)
    host=ROOT/'build/mp-host-nocache'/f'mp_demo_{args.bits}'
    elf=ROOT/'build/mp-rv32-nocache'/f'mp_demo_{args.bits}.elf'
    text,host_seconds=run([host]);uncached=json.loads(text)
    assert numerical_output(uncached)==numerical_output(cached['host'])
    assert uncached['reused_nodes']==0
    assert uncached['generated_nodes']==cached['host']['generated_nodes']+cached['host']['reused_nodes']
    text,qemu_seconds=run(['qemu-riscv32',elf]);assert json.loads(text)==uncached
    path=ROOT/'results'/f'mp_instructions_nocache_{args.bits}.json'
    text,interpreter_seconds=run([ROOT/'build/rv32fast',elf,'--json',path,'--max-steps','100000000000'])
    assert json.loads(text)==uncached
    raw=json.loads(path.read_text());assert raw['custom_count']==0
    no_cache=raw['retired_instructions'];cache=measured['baseline']['retired_instructions'];native=measured['xcal']['retired_instructions']
    report={
        'passed':no_cache>cache>native,
        'precision_bits':args.bits,
        'method':'Same source and allocator; only XC_MP_CACHE_NODES changes. Each execution starts with an empty context and counts cache creation and destruction.',
        'metric':'Architectural retired instructions; serviced ECALL are reported separately.',
        'source_sha256':validation['source_sha256'],
        'uncached_rv32':dict(raw,elf=str(elf.relative_to(ROOT)),elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest(),output=uncached,host_seconds=host_seconds,qemu_seconds=qemu_seconds,interpreter_seconds=interpreter_seconds),
        'cached_rv32':measured['baseline'],
        'cached_xcal':measured['xcal'],
        'cache_only_reduction_percent':100*(no_cache-cache)/no_cache,
        'xumac_only_reduction_percent':100*(cache-native)/cache,
        'combined_reduction_percent':100*(no_cache-native)/no_cache,
        'cached_output':cached['host'],
        'all_numerical_outputs_identical':True,
    }
    (ROOT/'results/mp_cache_ablation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({key:report[key] for key in ('passed','cache_only_reduction_percent','xumac_only_reduction_percent','combined_reduction_percent')}),flush=True)
    if not report['passed']:
        raise SystemExit(1)

if __name__=='__main__':
    main()
