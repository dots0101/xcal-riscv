#!/usr/bin/env python3
"""Verify the complete published experiment without compilers or build files.

Check actual archived output bytes, all 1138 residual rows with Fraction,
receipt/source identity, upstream source identity and three physical seeds.
This checks evidence consistency; rebuilding remains the independent replay.
"""
import hashlib
import json
import math
import struct
import zipfile
from fractions import Fraction
from pathlib import Path
from optimized_evidence import ROOT, OUT, read, digest, sources, executions, output_path, elf_path


def main():
    required = ['1138_bus_' + name + '.json' for name in (
        'acc_wait0', 'cached_wait0', 'windowed_wait0', 'windowed_wait2',
        'signfill_wait0', 'signfill_wait2', 'fpu_wait0', 'plain_fma',
        'plain_stream', 'fpe1', 'lazy_fpe1', 'lazy_fpe2', 'lazy_fpe4', 'lazy_fpe8')]
    required += ['scalar_validation.json', 'protocol_validation.json',
                 'acc_signfill_rtl.json', 'acc_signfill_rtl_parallel.json',
                 'application_suite.json', 'signfill_application_suite.json',
                 'fpe_validation.json', 'fpe_lazy_validation.json']
    assert all((OUT / p).exists() for p in required), 'Required result is still missing'
    index = read('artifacts.json')
    archive = OUT / index['file']
    assert digest(archive.read_bytes()) == index['sha256']
    with zipfile.ZipFile(archive) as z:
        artifacts = {p: z.read(p) for p in index['entries']}
    for p, want in index['entries'].items():
        assert digest(artifacts[p]) == want, p

    def source_check(report):
        for p, want in sources(report).items():
            data = artifacts[p] if p.startswith('build/') else (ROOT / p).read_bytes()
            if digest(data) != want:
                from published_adapters import published_adapter
                historical = published_adapter(p, want)
                if historical is not None: data = historical
            assert digest(data) == want, ('stale source', p)

    source_check(index)
    count = 0
    for receipt in sorted(OUT.glob('*.json')):
        if receipt.name in ('checked.json', 'artifacts.json'):
            continue
        report = json.loads(receipt.read_text())
        source_check(report)
        if 'passed' in report:
            assert report['passed'], receipt
        for row in executions(report):
            assert row['passed'] and row['cycles'] > row['retired_instructions'] > 0
            assert digest(artifacts[output_path(row)]) == row['stdout_sha256']
            assert len(artifacts[output_path(row)]) == row['stdout_size_bytes']
            assert digest(artifacts[elf_path(row)]) == row['elf_sha256']
            assert row['simulator_sha256'] == read(row['mode'] + '_build.json')['sha256']
            count += 1

    for entry in json.loads((ROOT / 'tools/cvfpu_extra_blobs.json').read_text()):
        data = (ROOT / 'vendor/cvfpu_extra' / entry['path']).read_bytes()
        assert hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == entry['git_blob_sha']

    scalar = read('scalar_validation.json')
    assert scalar['cases_per_operation'] == 1456 and len(scalar['operations']) == 5
    assert [r['memory_wait'] for r in scalar['cpu_runs']] == [0, 2]
    protocol = read('protocol_validation.json')
    assert protocol['commands'] == 4432 and protocol['cancelled_operations'] == 84 and protocol['negative_control_rejected']
    rtl = read('acc_signfill_rtl.json')
    assert rtl['vector_cases'] == 4182 and rtl['products'] == 48997 and rtl['commands'] == 206513
    assert rtl['negative_control_rejected'] and read('acc_signfill_rtl_parallel.json')['negative_control_rejected']
    for name in ('fpe_validation.json', 'fpe_lazy_validation.json'):
        report = read(name)
        assert report['oracle_cases'] == 211
        assert [r['expansion_length'] for r in report['runs']] == [0, 1, 2, 4, 8]
        assert all(r['all_values_exact'] for r in report['runs'])

    reference = json.loads((ROOT / 'results/refine/applications_core_verilator.json').read_text())
    reference = {r['case']: r['output_sha256'] for r in reference['runs'] if r['mode'] == 'software'}
    for name, expected in (('application_suite.json', 16), ('signfill_application_suite.json', 8)):
        rows = read(name)['runs']
        assert len(rows) == expected
        assert all(r['full_output_bit_match'] and r['stdout_sha256'] == reference[r['case']] for r in rows)

    with zipfile.ZipFile(ROOT / 'results/sparse/target_artifacts.zip') as z:
        data = z.read('1138_bus.xcsr')
        exact = z.read('target_solution.bin')
    assert data == artifacts['build/sparse/1138_bus.xcsr']
    n, nnz = struct.unpack_from('<II', data, 8)
    assert n == 1138 and nnz == 4054
    ptr = struct.unpack_from(f'<{n+1}I', data, 16)
    offset = 16 + 4 * (n + 1)
    col = struct.unpack_from(f'<{nnz}I', data, offset)
    val = list(map(Fraction, struct.unpack_from(f'<{nnz}d', data, offset + 4 * nnz)))
    b = struct.unpack_from(f'<{n}d', data, offset + 12 * nnz)
    comparisons = []
    for filename in required:
        if not filename.startswith('1138_bus_'):
            continue
        row = read(filename)
        raw = artifacts[output_path(row)]
        dim, status, iters, reserved = struct.unpack_from('<4I', raw)
        assert dim == n and status == 0 and reserved == 0 and len(raw) == 24 + 8 * n
        x = list(map(Fraction, struct.unpack_from(f'<{n}d', raw, 24)))
        residual = [float(Fraction(b[i]) - sum((val[k] * x[col[k]] for k in range(ptr[i], ptr[i+1])), Fraction())) for i in range(n)]
        relative = math.hypot(*residual) / math.hypot(*b)
        assert relative <= 1e-8 and math.isclose(relative, row['relative_true_residual_exact'], rel_tol=1e-14)
        plain = 'plain' in filename
        if 'full_solution_bit_match' in row:
            assert row['full_solution_bit_match'] == (raw == exact)
        assert iters == row['iterations'] == (153 if plain else 151)
        if not plain:
            assert raw == exact
        else:
            assert raw != exact
        comparisons.append({'receipt': filename, 'cycles': row['cycles'], 'exact_contract': not plain,
                            'relative_true_residual': relative, 'memory_wait': row['memory_wait']})
    physical = {}
    for mode in ('fpu', 'windowed', 'signfill'):
        report = read(f'physical_{mode}/summary.json')
        source_check(report)
        assert report['target_mhz'] == 25 and [r['seed'] for r in report['runs']] == [1, 2, 3]
        assert all(r['timing_passed'] and all(c['achieved'] >= 25 for c in r['fmax'].values()) for r in report['runs'])
        info = report['raw_archive']
        path = OUT / f'physical_{mode}' / info['file']
        assert digest(path.read_bytes()) == info['sha256']
        with zipfile.ZipFile(path) as z:
            for p, want in info['entries'].items():
                assert digest(z.read(p)) == want, (mode, p)
        physical[mode] = {'fmax_mhz': [next(iter(r['fmax'].values()))['achieved'] for r in report['runs']],
                          'utilization': report['runs'][0]['utilization']}
    result = {'passed': True, 'archived_execution_runs_checked': count, 'complete_solution_values': n,
              'comparisons': comparisons, 'physical': physical,
              'sources': {p: digest((ROOT / p).read_bytes()) for p in ('tools/check_optimized.py', 'tools/optimized_evidence.py')},
              'boundary': 'Source/artifact/output consistency and exact-rational residual checks; clocked RTL plus place/route, not physical board or power measurements.'}
    (OUT / 'checked.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'passed': True, 'archived_execution_runs_checked': count, 'full_solution_cases': len(comparisons), 'three_seed_physical_configurations': len(physical)}))


if __name__ == '__main__':
    main()
