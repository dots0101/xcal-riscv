#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compatibility entry point for the single CMake-built Xcal library.

The old archive names are copies of libxcal.a, not separate implementations.
Historical CUSTOM-0/XUMAC measurements must be replayed at their pinned commit;
rv32-xcal now explicitly selects the current CUSTOM-1 accumulator backend.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / 'vendor/libbf-2025-06-03'


def run(command):
    result = subprocess.run(list(map(str, command)), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def build(target, bits, cache=True):
    if target not in ('host', 'rv32', 'rv32-xcal'):
        raise ValueError(target)
    host = target == 'host'
    backend = 'custom1' if target == 'rv32-xcal' else 'software'
    suffix = '' if cache else '-nocache'
    directory = ROOT / 'build' / ('mp-' + target + suffix)
    configure = [os.environ.get('CMAKE', 'cmake'), '-S', ROOT, '-B', directory,
                 '-DCMAKE_BUILD_TYPE=Release', '-DXCAL_BUILD_TOOLS=OFF',
                 '-DXCAL_BUILD_MP_EXAMPLES=ON', '-DXCAL_BACKEND=' + backend,
                 '-DXCAL_CACHE_NODES=' + ('ON' if cache else 'OFF'),
                 '-DXCAL_MP_BITS=' + ';'.join(map(str, bits))]
    if not (directory / 'CMakeCache.txt').exists() and shutil.which('ninja'):
        configure += ['-G', 'Ninja']
    if host and os.environ.get('CC'):
        configure += ['-DCMAKE_C_COMPILER=' + os.environ['CC']]
    if not host:
        configure += ['-DCMAKE_TOOLCHAIN_FILE=' + str(ROOT / 'cmake/rv32.cmake')]
    run(configure)
    run([os.environ.get('CMAKE', 'cmake'), '--build', directory, '--parallel'])
    library = directory / 'libxcal.a'
    legacy_name = {'host': 'libxc_mp', 'rv32': 'libxc_mp_rv32',
                   'rv32-xcal': 'libxc_mp_rv32_xcal'}[target]
    alias = ROOT / 'build' / (legacy_name + ('_nocache' if not cache else '') + '.a')
    shutil.copyfile(library, alias)
    extension = '.exe' if host and os.name == 'nt' else '' if host else '.elf'
    outputs = [directory / (f'mp_demo_{precision}' + extension) for precision in bits]
    result = dict(target=target, backend=backend, precision_bits=bits, node_cache=cache,
                  build_system='CMakeLists.txt; same libxcal.a as the installed public API',
                  outputs=[str(path.relative_to(ROOT)) for path in outputs],
                  library=str(library.relative_to(ROOT)),
                  library_sha256=hashlib.sha256(library.read_bytes()).hexdigest(),
                  compatibility_archive=str(alias.relative_to(ROOT)),
                  xumac_source_sites=0, historical_measurements_reused=False)
    receipts = ROOT / 'results/replay/build'
    receipts.mkdir(parents=True, exist_ok=True)
    (receipts / f'mp_{target}{suffix}.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=['host', 'rv32', 'rv32-xcal', 'both', 'all'], default='both')
    parser.add_argument('--bits', default='128,256,512')
    parser.add_argument('--no-node-cache', action='store_true')
    args = parser.parse_args()
    bits = [int(value) for value in args.bits.split(',') if value]
    if any(value < 32 or value > 1000000 for value in bits):
        parser.error('Precisions must be between 32 and 1000000 bits.')
    for item in json.loads((VENDOR / 'manifest.json').read_text())['files']:
        if hashlib.sha256((VENDOR / item['file']).read_bytes()).hexdigest() != item['sha256']:
            raise RuntimeError('Upstream source changed: ' + item['file'])
    targets = ['host', 'rv32'] if args.target == 'both' else (
        ['host', 'rv32', 'rv32-xcal'] if args.target == 'all' else [args.target])
    for target in targets:
        build(target, bits, not args.no_node_cache)


if __name__ == '__main__':
    main()
