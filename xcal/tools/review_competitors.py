#!/usr/bin/env python3
"""Replay repaired exact competitors on a freshly built matched RV32/CVFPU.

No archived executable is used. Frozen problem inputs and expected full output
are read from the published, hash-checked archives. Run prepare first. New
receipts go to results/replay/review (or XCAL_REVIEW_RESULTS).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import zipfile

from test_core import elf_to_hex

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get('XCAL_REVIEW_RESULTS', ROOT/'results/replay/review'))
BUILD = ROOT / 'build/review/competitors'
sys.path.insert(0, str(ROOT / 'tests'))
from test_exact_competitors import cases
from test_acc import bits, oracle


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()



def pinned_archive(relative):
    path = ROOT/relative
    report = json.loads(path.with_suffix('.json').read_text())
    expected = report.get('archive_sha256', report.get('sha256'))
    assert expected and sha(path) == expected, ('Frozen input archive changed', relative)
    return zipfile.ZipFile(path)


def save_input(archive, member, destination):
    with pinned_archive(archive) as z:
        destination.write_bytes(z.read(member))


def execute(elf, expected, build_receipt):
    image = elf.with_suffix('.hex')
    output = elf.with_suffix('.bin')
    meta = elf_to_hex(elf, image)
    simulator = ROOT / 'build/optimized/fpu' / ('core.exe' if os.name == 'nt' else 'core')
    assert sha(simulator) == build_receipt['sha256']
    for name, digest in build_receipt['sources'].items():
        assert sha(ROOT / name) == digest, name
    command = [str(simulator), f'+image={image}', f'+output={output}',
               '+max_cycles=20000000000', '+memory_wait=0']
    start = time.monotonic()
    run = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=14400)
    log = run.stdout + run.stderr
    elf.with_suffix('.log').write_bytes(log)
    assert run.returncode == 0, log[-4000:]
    match = re.search(rb'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)', log)
    assert match, log[-4000:]
    assert output.read_bytes() == expected, ('Complete output mismatch', elf)
    return {**meta, 'cycles': int(match[1]), 'instructions': int(match[2]),
            'host_seconds': time.monotonic() - start, 'command': command,
            'full_output_bit_match': True, 'output_sha256': sha(output),
            'simulator_sha256': sha(simulator)}


def test_source(build):
    rows = cases()
    pairs = [p for row in rows for p in row]
    offsets = [0]
    for row in rows:
        offsets.append(offsets[-1] + len(row))
    data = ',\n'.join('{UINT64_C(0x%016x),UINT64_C(0x%016x)}' % (bits(x), bits(y)) for x, y in pairs)
    source = build / 'contract.c'
    source.write_text('''#include "xc_fma.h"
#include "target_io.h"
extern double xc_fma_dot(const double*,ptrdiff_t,const double*,ptrdiff_t,size_t);
static const uint64_t pairs[][2]={''' + data + '''};
static const unsigned offsets[]={''' + ','.join(map(str, offsets)) + '''};
static const int strides[][2]={{1,1},{2,3},{-1,-2},{0,1},{1,0}};
static double x[1024],y[1024];
static uint64_t output[(sizeof(offsets)/sizeof(offsets[0])-1)*5];
int main(void) {
    unsigned at=0;
    for(unsigned row=0;row+1<sizeof(offsets)/sizeof(offsets[0]);++row) {
        unsigned n=offsets[row+1]-offsets[row];
        for(unsigned s=0;s<5;++s) {
            int sx=strides[s][0],sy=strides[s][1];
            unsigned dx=(n?n:1)*(sx<0?-sx:sx?sx:1);
            unsigned dy=(n?n:1)*(sy<0?-sy:sy?sy:1);
            unsigned ox=dx+1+(sx<0?dx-1:0),oy=dy+1+(sy<0?dy-1:0);
            if(3*dx+4>1024||3*dy+4>1024)return 3;
            for(unsigned k=0;k<1024;++k)x[k]=y[k]=7;
            for(unsigned k=0;k<n;++k) {
                x[ox+k*sx]=xc_bits_double(pairs[offsets[row]+(sx?k:0)][0]);
                y[oy+k*sy]=xc_bits_double(pairs[offsets[row]+(sy?k:0)][1]);
            }
            output[at++]=xc_double_bits(xc_fma_dot(x+ox,sx,y+oy,sy,n));
        }
    }
    return target_write(output,sizeof(output))==sizeof(output)?0:1;
}
''')
    expected = bytearray()
    for row in rows:
        for sx, sy in ((1, 1), (2, 3), (-1, -2), (0, 1), (1, 0)):
            pairs = [(bits(x if sx else row[0][0]), bits(y if sy else row[0][1])) for x, y in row]
            expected += struct.pack('<Q', oracle(pairs, 0)[0])
    return source, bytes(expected)



def prepare():
    """Rebuild the matched scalar CPU and target math without replacing controls."""
    OUT.mkdir(parents=True, exist_ok=True)
    legacy = ROOT/'results/optimized/fpu_build.json'
    previous = legacy.read_bytes() if legacy.exists() else None
    subprocess.run([sys.executable, 'tools/build_math.py', '--target', 'rv32'],
                   cwd=ROOT, check=True)
    try:
        subprocess.run([sys.executable, 'tools/build_optimized.py', '--mode', 'fpu'],
                       cwd=ROOT, check=True)
        (OUT/'fpu_build.json').write_bytes(legacy.read_bytes())
    finally:
        if previous is not None:
            legacy.write_bytes(previous)
        elif legacy.exists():
            legacy.unlink()
    print('REVIEW_PLATFORM_PREPARED', OUT, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'test', 'solve', 'residual'))
    parser.add_argument('--matrix', choices=('1138_bus', 'thermal1', 'bcsstk18'))
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare()
        return
    if args.action == 'residual' and not args.matrix:
        parser.error('residual requires --matrix')
    label = args.action + ('_' + args.matrix if args.matrix else '')
    build = BUILD / label
    build.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    receipt = json.loads((OUT / 'fpu_build.json').read_text())
    cc = os.environ.get('RISCV_CC', 'riscv-none-elf-gcc')
    flags = ['-std=c11', '-O3', '-march=rv32im', '-mabi=ilp32',
             '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
             '-ffunction-sections', '-fdata-sections', '-ffp-contract=off',
             '-Iinclude', '-Ivendor/xsum', '-I' + str(build), '-nostdlib',
             '-Wl,--gc-sections', '-T', 'examples/large_linker.ld']
    obj = build / 'xsum.o'
    subprocess.run([cc, *flags, '-fbuiltin', '-c', 'vendor/xsum/xsum.c', '-o', str(obj)], cwd=ROOT, check=True)
    methods = [('xsum', 'tools/fma_adapter.c', 0)]
    methods += [('fpe' + str(n), 'tools/fpe_lazy_adapter.c', n) for n in (1, 2, 4, 8)]
    extra = []
    if args.action == 'test':
        methods += [('eager' + str(n), 'tools/fpe_adapter.c', n) for n in (1, 2, 4, 8)]
        source, expected = test_source(build)
    elif args.action == 'solve':
        for member in ('sparse_data.h', 'xc_sparse_fma.c'):
            save_input('results/optimized/artifacts.zip', 'build/sparse/' + member, build / member)
        source = ROOT / 'examples/sparse_target.c'
        extra = [str(build / 'xc_sparse_fma.c'), 'build/libxc_math_rv32.a']
        with pinned_archive('results/optimized/artifacts.zip') as z:
            expected = z.read('build/optimized/applications/1138_bus_signfill_wait0.bin')
    else:
        archive = f'results/ecosystem/{args.matrix}_residuals.zip'
        base = f'build/ecosystem/residuals/{args.matrix}/'
        save_input(archive, base + 'residual_data.h', build / 'residual_data.h')
        with pinned_archive(archive) as z:
            expected = z.read(base + 'oracle.bin')
        source = ROOT / 'examples/residual_bench.c'
        flags += ['-DXCAL_RESIDUAL_BACKEND=2']
    (build / 'expected.bin').write_bytes(expected)
    runs = []
    for method, adapter, length in methods:
        elf = build / (method + '.elf')
        command = [cc, *flags, '-DXCAL_BENCH_REDUCTION=6', f'-DXCAL_FPE_LENGTH={length}',
                   'examples/start.S', str(source), 'src/xc_acc.c', 'src/xc_memory.c',
                   'src/xc_fp_runtime.S', adapter, str(obj), *extra, '-lgcc', '-o', str(elf)]
        subprocess.run(command, cwd=ROOT, check=True)
        result = execute(elf, expected, receipt)
        result.update(method=method, build_command=command)
        runs.append(result)
        print('REVIEW_EXACT_PASS', label, method, result['cycles'], flush=True)
        sources = {p: sha(ROOT / p) for p in ('src/xc_acc.c', 'src/xc_memory.c',
                   'src/xc_fp_runtime.S', 'include/xc_acc.h', 'include/xc_fma.h',
                   'tools/fma_adapter.c', 'tools/fpe_adapter.c', 'tools/fpe_lazy_adapter.c',
                   'tools/review_competitors.py', 'vendor/xsum/xsum.c', 'vendor/xsum/xsum.h')}
        record = {'passed': len(runs) == len(methods), 'runs': runs, 'sources': sources,
                  'expected_sha256': sha(build / 'expected.bin'),
                  'numerical_contract': 'One RNE after full-range exact product sum',
                  'platform': 'Fresh matched RV32IM/CVFPU; zero inserted memory wait'}
        (OUT / (label + '.json')).write_text(json.dumps(record, indent=2) + '\n')
    archive = OUT / (label + '.zip')
    files = [p for p in build.iterdir() if p.suffix in ('.c', '.h', '.elf', '.bin', '.log')]
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.write(path, path.relative_to(ROOT).as_posix())
    record.update(archive_sha256=sha(archive), artifacts={p.relative_to(ROOT).as_posix(): sha(p) for p in files})
    (OUT / (label + '.json')).write_text(json.dumps(record, indent=2) + '\n')


if __name__ == '__main__':
    main()
