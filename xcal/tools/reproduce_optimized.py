#!/usr/bin/env python3
"""Replay the engineering/scalar-FPU refinement after reproduce_refinement.py.

Download the three official SuiteSparse archives into build/datasets first.
No installed compiler, external dataset or published historical binary is
silently substituted. Each subprocess must succeed before its dependent step.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--physical', action='store_true', help='Also replay all three full-CPU physical flows')
    parser.add_argument('--plan', action='store_true', help='Print commands without changing files or running tools')
    args = parser.parse_args()
    host = os.environ.copy()
    cad = host.copy()
    for env, variable in ((host, 'XCAL_HOST_PATH'), (cad, 'XCAL_CAD_PATH')):
        if os.environ.get(variable):
            env['PATH'] = os.environ[variable] + os.pathsep + env.get('PATH', '')
    suffix = '.dll' if os.name == 'nt' else '.so'
    exe = 'build/sparse/sparse_solve' + ('.exe' if os.name == 'nt' else '')
    sparse_lib = 'build/sparse/xc_sparse' + suffix
    exact_lib = 'build/refine/xc_numeric' + suffix
    archive = ROOT / 'build/refine/libxc_math_rv32_current.a'
    host['XCAL_RV_MATH'] = str(archive)
    cad['XCAL_RV_MATH'] = str(archive)

    def py(name, *options, hardware=False):
        command = [sys.executable, 'tools/' + name + '.py', *map(str, options)]
        print('+', ' '.join(command), flush=True)
        if not args.plan:
            subprocess.run(command, cwd=ROOT, env=cad if hardware else host, check=True)

    if not args.plan:
        for path in ('results/refine/build.json', 'results/refine/applications_core_verilator.json', exact_lib):
            if not (ROOT / path).exists():
                raise SystemExit(f'Missing {path}; run tools/reproduce_refinement.py first')
        expected = json.loads((ROOT / 'results/sparse/engineering.json').read_text())
        for case in expected['cases']:
            path = ROOT / 'build/datasets' / (case['name'] + '.tar.gz')
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != case['archive_sha256']:
                raise SystemExit(f'Download the pinned archive for {case["source"]} into {path}')
    py('build_math', '--target', 'rv32')
    if not args.plan:
        shutil.copyfile(ROOT / 'build/libxc_math_rv32.a', archive)
    py('build_sparse')
    # Test script lives in tests/, keeping its independent oracle separate.
    py('../tests/test_sparse', '--library', sparse_lib)
    py('benchmark_sparse', '--executable', exe, '--library', sparse_lib)
    py('run_sparse_target')
    py('compare_sparse_fma')
    py('check_sparse')
    py('profile_sparse')
    for mode in ('acc', 'cached', 'windowed', 'fpu'):
        py('build_optimized', '--mode', mode)
    py('build_signfill', '--mode', 'signfill')
    py('test_fp_runtime', '--mode', 'cached')
    py('test_fp_protocol')
    py('test_acc_rtl', '--library', exact_lib, '--cached', hardware=True)
    py('test_acc_rtl', '--library', exact_lib, '--windowed', '--cases', '4000', hardware=True)
    py('test_acc_rtl', '--library', exact_lib, '--windowed', '--parallel-multiplier', hardware=True)
    # Final serial test leaves its 4,182-case vectors for the evidence archive.
    py('test_acc_signfill', '--library', exact_lib, '--windowed', '--parallel-multiplier', hardware=True)
    py('test_acc_signfill', '--library', exact_lib, '--windowed', '--cases', '4000', hardware=True)
    py('test_fpe')
    py('test_fpe_lazy')
    for mode in ('acc', 'cached', 'windowed', 'fpu'):
        py('benchmark_optimized', '--mode', mode)
    py('benchmark_optimized', '--mode', 'windowed', '--wait', '2')
    for wait in (0, 2):
        py('benchmark_signfill', '--mode', 'signfill', '--wait', wait)
    py('benchmark_reduction_candidates', '--kind', 'plain')
    py('benchmark_plain_stream')
    py('benchmark_reduction_candidates', '--kind', 'fpe', '--length', '1')
    for length in (1, 2, 4, 8):
        py('benchmark_lazy_fpe', '--kind', 'fpe', '--length', length)
    py('benchmark_optimized_suite')
    py('benchmark_signfill_suite')
    if args.physical:
        for mode in ('fpu', 'windowed'):
            py('route_optimized', '--mode', mode, hardware=True)
        py('route_signfill', '--mode', 'signfill', hardware=True)
    py('archive_optimized')
    py('check_optimized')
    py('render_sparse_results')
    py('render_optimized')


if __name__ == '__main__':
    main()
