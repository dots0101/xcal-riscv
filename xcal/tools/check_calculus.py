#!/usr/bin/env python3
"""Audit the frozen calculus evidence using integers and Fractions only.

No archived executable is run. Numerical references, full outputs, counters,
simulator identity and measured source bytes are checked independently.
"""
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from test_calculus_hardware import products, verify_core_receipt
from check_ecosystem import solution, exact, binary64, bound_checks

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def accuracy(value, bits, goal='both'):
    lo, hi = Fraction(value['lower']), Fraction(value['upper'])
    assert lo <= hi
    if goal in ('relative', 'both') and lo <= 0 <= hi:
        assert lo == hi == 0, ('unresolved relative accuracy', value)
    if goal == 'absolute' or (goal == 'mixed' and lo <= 0 <= hi):
        scale = Fraction(1)
    elif goal == 'relative':
        scale = min(abs(lo), abs(hi))
    else:
        scale = min(Fraction(1), abs(lo), abs(hi))
    assert hi-lo <= scale/2**bits, ('accuracy', value, bits, goal)
    return lo, hi


def contains(value, reference, bits, goal='both'):
    lo, hi = accuracy(value, bits, goal)
    rl, rh = Fraction(reference['reference_lower']), Fraction(reference['reference_upper'])
    assert rl <= rh
    assert lo <= rl <= rh <= hi if lo != hi else rl <= lo <= rh


def check_heat(value, reference):
    center = Fraction(value['center_temperature'])
    error = Fraction(value['discrete_forward_error_upper'])
    rl, rh = Fraction(reference['reference_lower']), Fraction(reference['reference_upper'])
    n = value['unknowns']
    assert n >= 7 and not ((n+1) & n)
    required = Fraction((n+1)**2, 8)*(Fraction(value['load_error_upper']) +
                                      Fraction(value['residual_upper']))
    assert 0 <= required <= error < Fraction(1, 10**8)
    assert center-error <= rl <= rh <= center+error


def main():
    directory = ROOT/'results/calculus'
    manifest = json.loads((directory/'manifest.json').read_text())
    raw = (directory/'evidence.zip').read_bytes()
    assert digest(raw) == manifest['archive_sha256']
    archive = zipfile.ZipFile(io.BytesIO(raw))
    assert set(archive.namelist()) == set(manifest['artifacts'])
    for name, expected in manifest['artifacts'].items():
        assert digest(archive.read(name)) == expected, name
        if name.startswith('sources/'):
            assert digest((ROOT/name[8:]).read_bytes()) == expected, ('source changed', name)

    def read(name):
        return json.loads(archive.read(name))

    for platform, executable in [('host', 'host.exe'), ('rv32', 'rv32.elf'), ('mmio', 'mmio.elf')]:
        report = read('validation/'+platform+'.json')
        assert report['passed']
        assert digest(archive.read('validation/'+executable)) == report['executable_sha256']
        assert len(report['results']) == 93*len(report['requested_bits'])+20
        for name, expected in report['sources'].items():
            assert digest(archive.read('sources/'+name)) == expected, (platform, name)
        for row in report['results']:
            if row.get('rejected'):
                continue
            value = row['result']
            if value['guarantee'] == 'estimate':
                assert row['arguments'] == ['eval', 'pi', '0', '128', '--estimate']
                continue
            contains(value, row, value['precision_bits'], value['accuracy_goal'])
        print('CALCULUS_FUNCTIONAL_CHECKED', platform, len(report['results']), flush=True)
    host = read('validation/host.json')
    rv32 = read('validation/rv32.json')
    assert read('validation/mmio.json')['runner_sha256'] == rv32['runner_sha256']
    build = read('comparison/build.json')
    comparison = read('comparison/results.json')
    assert comparison['passed'] and len(comparison['records']) == 48
    assert comparison['build_sha256'] == digest(archive.read('comparison/build.json'))
    assert comparison['runner_sha256'] == rv32['runner_sha256']
    assert build['source_archive_sha256'] == digest(archive.read('comparison/xcal_sources.zip'))
    snapshot = zipfile.ZipFile(io.BytesIO(archive.read('comparison/xcal_sources.zip')))
    for name, expected in build['sources'].items():
        assert digest(snapshot.read(name)) == expected
        assert digest(archive.read('sources/'+name)) == expected, ('benchmark source changed', name)
    for row in comparison['records']:
        method = row['method']
        executable = archive.read('comparison/'+method+'.elf')
        assert digest(executable) == row['executable_sha256']
        assert json.loads(archive.read('comparison/'+row['stdout'])) == row['result']
        counter = re.search(rb'XCAL_RV32 exit=0 instructions=(\d+)', archive.read('comparison/'+row['stderr']))
        assert counter and int(counter[1]) == row['instructions'] > 0
        contains(row['result'], row, row['bits'])
        assert row['result']['heap_high_water_bytes'] > 0
    guards = list(range(4, 17))+[32, 64]
    assert comparison['flint_guards'] == guards
    tuning = comparison['flint_tuning']
    assert len(tuning) == 12*len(guards)
    for row in tuning:
        assert row['method'] == 'flint' and row['repeats'] == 1
        assert digest(archive.read('comparison/flint.elf')) == row['executable_sha256']
        counter = re.search(rb'XCAL_RV32 exit=(-?\d+) instructions=(\d+)',
                            archive.read('comparison/'+row['stderr']))
        assert counter and tuple(map(int, counter.groups())) == (row['target_exit'], row['instructions'])
        valid = False
        if row['returncode'] == 0:
            assert json.loads(archive.read('comparison/'+row['stdout'])) == row['result']
            try:
                contains(row['result'], row, row['bits'])
                valid = row['target_exit'] == 0
            except AssertionError:
                pass  # Retain candidates that fail the identical numerical contract.
        assert valid == row['valid']
    for comparison_row in comparison['comparisons']:
        rows = [r for r in comparison['records'] if r['bits'] == comparison_row['bits'] and
                r['expression'] == comparison_row['expression']]
        counts = {(r['method'], r['repeats']): r['instructions'] for r in rows}
        cold = counts['flint', 1]/counts['xcal', 1]
        warm = (counts['flint', 3]-counts['flint', 1])/(counts['xcal', 3]-counts['xcal', 1])
        assert cold == comparison_row['cold_flint_over_xcal']
        assert warm == comparison_row['warm_flint_over_xcal']
        candidates = [r for r in tuning if r['bits'] == comparison_row['bits'] and
                      r['expression'] == comparison_row['expression']]
        assert sorted(r['flint_work_guard'] for r in candidates) == guards
        best = min((r for r in candidates if r['valid']), key=lambda r: r['instructions'])
        assert best['flint_work_guard'] == comparison_row['flint_work_guard']
        assert counts['flint', 1] == best['instructions']
        for row in rows:
            if row['method'] == 'flint':
                assert row['flint_work_guard'] == best['flint_work_guard']
                assert row['arguments'][-1] == str(best['flint_work_guard'])
    print('CALCULUS_COMPETITORS_CHECKED 48 runs and 180 precision candidates, cold and warm retained', flush=True)

    hardware_build = read('hardware/build.json')
    for name, expected in hardware_build['sources'].items():
        assert digest(archive.read('sources/'+name)) == expected
    multipliers = read('hardware/multipliers/results.json')
    assert {r['pattern'] for r in multipliers} == set(range(4))
    for row in multipliers:
        prefix = 'hardware/multipliers/pattern'+str(row['pattern'])
        assert row['passed'] and row['shapes'] == 3969
        assert digest(archive.read(prefix+'.elf')) == row['elf_sha256']
        raw = archive.read(prefix+'.out')
        assert digest(raw) == row['output_sha256']
        assert raw == products(row['pattern'])
        assert row['runner_sha256'] == rv32['runner_sha256']
        assert re.search(rb'XCAL_RV32 exit=0 instructions=\d+', archive.read(prefix+'.log'))
    print('CALCULUS_INTEGER_PRODUCTS_CHECKED 15876', flush=True)

    pipeline = {}
    for backend in ('host', 'software', 'mmio'):
        report = read(f'pipeline/{backend}.json')
        assert report['passed'] and len(report['records']) == 6
        extension = 'exe' if backend == 'host' else 'elf'
        assert digest(archive.read(f'pipeline/{backend}.{extension}')) == report['executable_sha256']
        for name, expected in report['sources'].items():
            assert digest(archive.read('sources/'+name)) == expected
        for row in report['records']:
            assert json.loads(row['stdout']) == row['result']
            check_heat(row['result'], row)
            if backend != 'host':
                assert report['runner_sha256'] == rv32['runner_sha256']
                assert re.search(r'XCAL_RV32 exit=0 instructions=\d+', row['stderr'])
        pipeline[backend] = report
    for i in range(6):
        assert len({pipeline[b]['records'][i]['stdout'] for b in pipeline}) == 1
    print('COUPLED_HEAT_PIPELINE_CHECKED 18 runs, identical outputs', flush=True)
    cpu = read('hardware/core/results.json')
    assert {(r['case'], r['backend']) for r in cpu} == {(i, b) for i in range(5) for b in ('software', 'custom1')}
    receipt = verify_core_receipt(read('hardware/core/simulator_build.json'))
    for row in cpu:
        prefix = f"hardware/core/case{row['case']}_{row['backend']}"
        assert row['simulator_sha256'] == receipt['executable_sha256']
        assert digest(archive.read('validation/'+row['backend']+'.a')) == row['library_sha256']
        assert digest(archive.read(prefix+'.elf')) == row['metadata']['elf_sha256']
        value = json.loads(archive.read(prefix+'.out'))
        assert value == row['result']
        counter = re.search(rb'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)', archive.read(prefix+'.log'))
        assert counter and tuple(map(int, counter.groups())) == (row['cycles'], row['instructions'])
        if row['case'] == 4:
            reference = next(r for r in pipeline['host']['records'] if r['arguments'] == ['3', 'exp(-x*x)'])
            check_heat(value, reference)
            continue
        lo, hi = accuracy(value, value['precision_bits'])
        if row['case'] == 0:
            assert 0 < lo < hi and lo**3 < 2 < hi**3 and value['unique_root']
        else:
            parameters = {1: ['integrate', 'exp(-x*x)', '0', '1', '512'],
                          2: ['pv', 'exp(x)', '-1', '1', '0', '256'],
                          3: ['integrate', '1/(1+x*x)', '0', 'inf', '256']}[row['case']]
            reference = next(r for r in host['results'] if r['arguments'] == parameters)
            contains(value, reference, value['precision_bits'])
    for case in range(5):
        assert archive.read(f'hardware/core/case{case}_software.out') == archive.read(f'hardware/core/case{case}_custom1.out')
    package = read('validation/package.json')
    assert package['passed']
    for name, expected in package['sources'].items():
        assert digest(archive.read('sources/'+name)) == expected
    files = read('validation/files.json')
    raw = archive.read('validation/files.zip')
    assert files['passed'] and digest(raw) == files['archive_sha256']
    assert files['runner_sha256'] == rv32['runner_sha256']
    for name, expected in files['sources'].items():
        assert digest(archive.read('sources/'+name)) == expected
    with zipfile.ZipFile(io.BytesIO(raw)) as records:
        for name, expected in files['artifacts'].items():
            assert digest(records.read(name)) == expected
        assert len(files['runs']) == 20
        assert {r['matrix'] for r in files['certificates']} == {'1138_bus', 'thermal1', 'bcsstk18'}
        for certificate in files['certificates']:
            name = certificate['matrix']
            problem = records.read(f'build/sparse/{name}.xcsr')
            x = solution(records.read(f'build/ecosystem/files/{name}_host.mtx'))
            _, residual, backward = exact(problem, x)
            assert str(backward) == certificate['exact_backward_error']
            for row in files['runs']:
                if row['label'].startswith(name+'_'):
                    bound_checks(row['result'], residual, backward)
        for label, problem, answer in [('corrupted', 'build/sparse/1138_bus.xcsr', 'corrupted.mtx'),
                                       ('false_zero', 'build/ecosystem/files/false_zero.xcsr', 'false_zero.mtx')]:
            _, residual, backward = exact(records.read(problem), solution(records.read('build/ecosystem/files/'+answer)))
            for row in files['runs']:
                if row['label'].startswith(label+'_'):
                    assert row['expected_exit'] == 4 and not row['result']['certificate_passed']
                    bound_checks(row['result'], residual, backward)
        for row in files['runs']:
            assert row['exit_code'] == row['expected_exit']
            assert json.loads(records.read(row['stdout'])) == row['result']
            if row['target'] != 'host':
                counter = re.search(rb'XCAL_RV32 exit=(\d+) instructions=(\d+)', records.read(row['stderr']))
                assert counter and tuple(map(int, counter.groups())) == (row['exit_code'], row['instructions'])
        host_answer = binary64(solution(records.read('build/ecosystem/files/1138_bus_host.mtx')))
        for backend in ('software', 'mmio'):
            assert binary64(solution(records.read(f'build/ecosystem/files/1138_bus_{backend}.mtx'))) == host_answer
    print('CURRENT_MATRIX_WORKFLOW_CHECKED 20 runs, all CSR rows checked exactly', flush=True)
    print('CALCULUS_FULL_CPU_CHECKED 5 complete workloads, identical outputs', flush=True)
    print('CURRENT_CALCULUS_EVIDENCE_CHECKED', flush=True)


if __name__ == '__main__':
    main()
