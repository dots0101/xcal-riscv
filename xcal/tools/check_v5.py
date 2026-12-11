#!/usr/bin/env python3
"""Audit current hardware, cheaper certificates and official-runtime evidence.

No archived executable is launched. Full vectors, rational bounds, source
versions, ELF hashes, execution logs and physical reports are checked together.
"""
import argparse
import io
import json
from pathlib import Path
import re
import struct
import zipfile
from source_identity import same_header_declarations
from check_ecosystem import ROOT, digest, need, exact, solution, binary64, bound_checks

OUT = ROOT / 'results/v5'
NAMES = ('1138_bus', 'thermal1', 'bcsstk18')
VARIANTS = ('parallel', 'serial', 'v4_parallel', 'no_normal_cache', 'no_trim')


def read(name, directory=OUT):
    return json.loads((directory / (name + '.json')).read_text())


def archive(name, report, directory=OUT):
    path = directory / (name + '.zip')
    need(digest(path.read_bytes()) == report['archive_sha256'], 'Archive hash: ' + name)
    z = zipfile.ZipFile(path)
    for member, sha in report.get('artifacts', {}).items():
        need(digest(z.read(member)) == sha, 'Artifact hash: ' + member)
    return z


def sources(report, snapshots):
    for path, sha in report.get('sources', {}).items():
        p = ROOT / path
        if p.exists() and digest(p.read_bytes()) == sha:
            continue
        key = 'sources/' + sha + '/' + path
        if p.is_file() and any(key in z.namelist() and digest(z.read(key)) == sha and
                same_header_declarations(path, z.read(key), p.read_bytes()) for z in snapshots):
            continue
        # Evolving build/test drivers retain their original measured versions.
        # The numerical implementation and selected RTL must still be current.
        need(path.startswith(('build/', 'tools/', 'tests/', 'examples/', 'cmake/')) or
             path == 'CMakeLists.txt', 'Current numerical source mismatch: ' + path)
        key = 'sources/' + sha + '/' + path
        need(any(key in z.namelist() and digest(z.read(key)) == sha for z in snapshots),
             'Missing frozen source: ' + path)


def execution_log(raw, cycles, instructions):
    m = re.search(rb'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)', raw)
    need(m and (int(m[1]), int(m[2])) == (cycles, instructions), 'Execution counters')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--components-only', action='store_true',
                        help='Audit component experiments while the full thermal run is executing')
    args = parser.parse_args()
    snapshots = [archive('sources', read('sources'))]
    old_sources = ROOT / 'results/ecosystem/build_sources.zip'
    snapshots.append(zipfile.ZipFile(old_sources))
    baseline = zipfile.ZipFile(ROOT / 'results/optimized/artifacts.zip')
    # Do not imply that ordinary FMA fails the engineering accuracy threshold
    # merely because its complete answer has different bits.
    ordinary = baseline.read('build/optimized/applications/1138_bus_plain_stream.bin')
    n, status, iterations, reserved = struct.unpack_from('<4I', ordinary)
    need(n == 1138 and status == 0 and reserved == 0 and len(ordinary) == 24 + 8*n,
         'Ordinary-FMA complete answer')
    x = struct.unpack_from(f'<{n}d', ordinary, 24)
    _, _, ordinary_error = exact(baseline.read('build/sparse/1138_bus.xcsr'), x)
    from fractions import Fraction
    ordinary_check = {'iterations': iterations, 'exact_backward_error': str(ordinary_error),
                      'backward_error_approximation': float(ordinary_error),
                      'passes_1e8': ordinary_error <= Fraction(1, 100000000),
                      'output_sha256': digest(ordinary)}
    unit = read('unit')
    sources(unit, snapshots)
    with archive('unit', unit) as z:
        vectors = z.read('build/v5/unit/vectors.txt')
        need(vectors == baseline.read('build/optimized/signfill_test/acc_vectors.txt'),
             'Unit vectors must come from the frozen independent reference')
        need(len(vectors.splitlines()) == 206513, 'Full vector coverage')
        for row in unit['runs']:
            serial = int(row['serial_multiplier'])
            raw = z.read(f'build/v5/unit/unit{serial}.log')
            need(b'ACC_PASS commands=206513' in raw, 'Unit success log')
            need(b'FATAL:' in z.read(f'build/v5/unit/bad{serial}.log'), 'Corrupted vector rejection')
            by_op = {}
            for operation, cycles in re.findall(rb'ACC op=(\d+) cycles=(\d+)', raw):
                by_op.setdefault(operation.decode(), []).append(int(cycles))
            actual = {op: {'min': min(v), 'max': max(v), 'sum': sum(v), 'count': len(v)}
                      for op, v in by_op.items()}
            need(actual == row['cycles_by_op'], 'Unit operation counters')
    references = [baseline, zipfile.ZipFile(ROOT / 'results/ecosystem/certificates.zip')]
    references += [zipfile.ZipFile(ROOT / ('results/ecosystem/' + name + '_residuals.zip')) for name in NAMES]
    applications = {}
    for variant in VARIANTS:
        built = read(variant + '_build')
        sources(built, snapshots)
        simulator = 'build/v5/' + variant + '/core.exe'
        if simulator not in snapshots[0].namelist():
            simulator = simulator[:-4]
        need(digest(snapshots[0].read(simulator)) == built['executable_sha256'], 'Simulator build hash')
        report = read(variant + '_applications')
        sources(report, snapshots)
        need(report['executable_sha256'] == built['executable_sha256'], 'Wrong application simulator')
        need(len(report['runs']) == 7, 'Complete application coverage')
        with archive(variant + '_applications', report) as z:
            from evaluate_v5 import VARIANTS as PARAMETERS
            module, serial, norm, trim = PARAMETERS[variant]
            parameters = f'#(.SERIAL_MUL({serial})' + (f',.CACHE_NORMALIZATION({norm}),.TRIM_PRODUCT({trim})' if module.endswith('v5_unit') else '') + ')'
            original = baseline.read('build/optimized/signfill/rv32_xcal_core.sv').decode().replace('\r\n', '\n')
            actual = z.read(f'build/v5/{variant}/rv32_xcal_core.sv').decode().replace('\r\n', '\n')
            need(original.replace('xc_acc_v4_unit unit(', module+' '+parameters+' unit(') == actual,
                 'Variant changed CPU logic outside the accumulator instance')
            for row in report['runs']:
                raw = z.read(row['output'])
                need(digest(raw) == row['output_sha256'], 'Output hash')
                expected = [p.read(row['reference']) for p in references if row['reference'] in p.namelist()]
                need(expected and all(raw == value for value in expected), 'Complete output differs')
                need(digest(z.read(row['elf'])) == row['elf_sha256'], 'Application ELF')
                execution_log(z.read(str(Path(row['output']).with_suffix('.log')).replace('\\', '/')),
                              row['cycles'], row['instructions'])
        applications[variant] = {r['label']: r['cycles'] for r in report['runs']}
    physical = {}
    for variant in ('parallel', 'serial', 'v4_parallel'):
        report = read(variant + '_physical')
        sources(report, snapshots)
        need([r['seed'] for r in report['runs']] == [1, 2, 3], 'Physical seed coverage')
        with archive(variant + '_physical', report) as z:
            for row in report['runs']:
                prefix = f'build/v5/{variant}/seed{row["seed"]}'
                metrics = json.loads(z.read(prefix + '.json'))
                need(metrics['fmax'] == row['fmax'] and metrics['utilization'] == row['utilization'], 'Physical metrics')
                errors = re.findall(r'^ERROR:.*$', z.read(prefix + '.log').decode(), re.M)
                need(errors == row['errors'], 'Physical error log')
                passed = row['exit_code'] == 0 and bool(row['fmax']) and all(v['achieved'] >= 25 for v in row['fmax'].values())
                need(passed == row['passed'], 'Physical success decision')
                if variant == 'parallel':
                    need(passed, 'Selected V5 implementation must pass every physical seed')
        physical[variant] = [r['passed'] for r in report['runs']]
    rational_cache = {}
    comparisons = {}
    for method in ('interval', 'gamma', 'adaptive_coarse', 'adaptive', 'adaptive_isa'):
        report = read(method + '_applications')
        sources(report, snapshots)
        need({r['matrix'] for r in report['runs']} == set(NAMES), 'Counter-design dataset coverage')
        with archive(method + '_applications', report) as z:
            for row in report['runs']:
                name = row['matrix']
                data = z.read(f'build/sparse/{name}.xcsr')
                answer = z.read(f'build/ecosystem/files/{name}_host.mtx')
                key = digest(data), digest(answer)
                if key not in rational_cache:
                    x = solution(answer)
                    rational_cache[key] = (len(x), *exact(data, x)[1:])
                size, residual, backward = rational_cache[key]
                raw = z.read(row['output'])
                n, status, rb, bb, worst, fallback = struct.unpack('<IIddII', raw)
                need(n == size and status == 0 and worst < n, 'Counter-design output shape')
                need(rb == row['residual_inf_upper'] and bb == row['backward_error_upper'] and bool(fallback) == row['exact_fallback'], 'Counter-design report/output mismatch')
                bound_checks({'residual_inf_upper': rb, 'backward_error_upper': bb,
                              'certificate_passed': True, 'threshold': 1e-8}, residual, backward)
                need(digest(raw) == row['stdout_sha256'] and digest(z.read(row['elf'])) == row['elf_sha256'], 'Counter-design output/ELF hash')
                log = z.read(str(Path(row['output']).with_suffix('.log')).replace('\\', '/'))
                if method.endswith('_isa'):
                    need(b'reads=0 writes=0' in log and int(re.search(rb'instructions=(\d+)', log)[1]) == row['instructions'], 'Standard ISA control')
                else:
                    execution_log(log, row['cycles'], row['retired_instructions'])
        comparisons[method] = {r['matrix']: r.get('cycles', r.get('instructions')) for r in report['runs']}
    for method in ('interval', 'gamma', 'adaptive_coarse', 'adaptive'):
        report = read(method + '_validation')
        sources(report, snapshots)
        need(report['passed'] and report['cases'] >= 1222 and report['invalid_cases'] == 18 and report['false_zero_tight_threshold_rejected'], 'Independent property/failure tests')
    target = read('adaptive_target')
    sources(target, snapshots)
    with archive('adaptive_target', target) as z:
        for row in target['runs']:
            prefix = 'build/v5/adaptive_target/' + row['backend']
            need(digest(z.read(prefix + '.elf')) == row['elf_sha256'], 'Adaptive target ELF')
            need(b'fmadd.d' in z.read(prefix + '.asm'), 'Target FMA instruction')
            log = z.read(prefix + '.log')
            need(b'XCAL_RV32 exit=0' in log, 'Target failure contracts')
            need(row['frozen_cli_unchanged'], 'Optional API changed exact CLI')
        need(len(target['calculus_clients'])==2,'Public calculus target consumers')
        for row in target['calculus_clients']:
            prefix='build/v5/adaptive_target/'+row['backend']+'_calculus'
            need(digest(z.read(prefix+'.elf'))==row['elf_sha256'],'Public calculus ELF')
            log=z.read(prefix+'.log')
            need(b'XCAL_RV32 exit=0' in log and row['stdout'].encode() in log,'Public calculus results')
    check_final_replay(snapshots)
    if not args.components_only:
        check_ecosystem(snapshots, target)
    # Independent checker must refuse a counterfeit certificate.
    rejected = False
    try:
        from fractions import Fraction
        bound_checks({'residual_inf_upper': 0, 'backward_error_upper': 0,
                      'certificate_passed': True, 'threshold': 1e-8}, Fraction(1, 2**104), Fraction(1, 2**105))
    except AssertionError:
        rejected = True
    need(rejected, 'Counterfeit bound accepted')
    result = {'passed': True, 'complete': not args.components_only, 'application_runs': 35,
              'unit_commands_per_datapath': 206513, 'physical': physical,
              'applications': applications, 'counterdesigns': comparisons,
              'final_source_replay_runs':38,
              'ordinary_fma_complete_solution': ordinary_check,
              'checker_negative_control_rejected': True}
    filename = 'component_checked' if args.components_only else 'checked'
    (OUT / (filename + '.json')).write_text(json.dumps(result, indent=2) + '\n')
    print('V5_EVIDENCE_CHECKED', filename)


def check_ecosystem(snapshots, target):
    folder = OUT / 'ecosystem'
    build = read('build', folder)
    snapshots = snapshots + [archive('build_sources', read('build_sources', folder), folder)]
    sources(build, snapshots)
    for name in ('package','residual_validation'):
        report=read(name,folder)
        need(report['passed'],'Current package/property checks')
        sources(report,snapshots)
    need(build['accumulator'] == 'v5' and not build['upstream_modified'], 'Current official V5 integration')
    need(build['executable_sha256'] == target['runner_sha256'], 'Adaptive target used a different runner')
    with archive('runner', read('runner', folder), folder) as z:
        need(any(digest(z.read(n)) == build['executable_sha256'] for n in z.namelist() if '/xcal-rv32' in n), 'Current runner bytes')
    apps = read('applications', folder)
    sources(apps, snapshots)
    expected = {r['case']: r['output_sha256'] for r in read('applications', ROOT / 'results/ecosystem')['runs']}
    with archive('applications', apps, folder) as z:
        need(len(apps['runs']) == 14 and apps['runner_sha256'] == build['executable_sha256'], 'Current application coverage/runner')
        for row in apps['runs']:
            need(digest(z.read(row['output'])) == row['output_sha256'] == expected[row['case']], 'Current application output')
            need(row['reads'] > 0 and row['writes'] > 0, 'Peripheral bypass')
    files = read('files', folder)
    sources(files, snapshots)
    with archive('files', files, folder) as z:
        need(len(files['runs']) == 20 and sum(r['expected_exit'] == 4 for r in files['runs']) == 6, 'File/failure coverage')
        expected = {r['label']: r['result'] for r in read('files', ROOT / 'results/ecosystem')['runs']}
        for row in files['runs']:
            need(json.loads(z.read(row['stdout'])) == row['result'] == expected[row['label']], 'Current file stdout')
            need(row['exit_code'] == row['expected_exit'], 'File exit status')
        thermal = read('thermal_complete', folder)
        sources(thermal, snapshots)
        with archive('thermal_complete', thermal, folder) as t:
            raw = t.read('build/sparse/thermal1.xcsr')
            x = solution(t.read('build/ecosystem/thermal/solution.mtx'))
            need(binary64(x) == binary64(solution(z.read('build/ecosystem/files/thermal1_host.mtx'))), 'Current complete thermal solution')
            _, residual, backward = exact(raw, x)
            bound_checks(thermal['result'], residual, backward)
            need(thermal['runner_sha256'] == build['executable_sha256'] and len(x) == 82654, 'Full thermal runner/coverage')
            log = t.read('build/ecosystem/thermal/stderr.log')
            bus = re.search(rb'clocks=(\d+) reads=(\d+) writes=(\d+)', log)
            need(bus and tuple(map(int, bus.groups())) == (thermal['device_clocks'], thermal['reads'], thermal['writes']), 'Current thermal bus log')
            need(int(re.search(rb'instructions=(\d+)', log)[1]) == thermal['instructions'], 'Current thermal instruction log')
            need(thermal['reads'] > 0 and thermal['writes'] > 0, 'Full thermal bypass')


def check_final_replay(snapshots):
    report=read('final_replay')
    sources(report,snapshots)
    with archive('final_replay',report) as outer:
        build=json.loads(outer.read('reports/build.json'))
        need(build['accumulator']=='v5' and not build['upstream_modified'],'Final replay build')
        for name in ('applications','files','adaptive_target'):
            inner=json.loads(outer.read('reports/'+name+'.json'))
            raw=outer.read('reports/'+name+'.zip')
            need(digest(raw)==inner['archive_sha256'],'Final replay archive')
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for member,want in inner.get('artifacts',{}).items():
                    need(digest(z.read(member))==want,'Final replay artifact')
                if name=='applications':
                    need(inner['runner_sha256']==build['executable_sha256'] and len(inner['runs'])==14,'Final replay application runner/coverage')
                    reference=read('applications',ROOT/'results/ecosystem')
                    expected={(r['case'],r['seed']):r['output_sha256'] for r in reference['runs']}
                    for row in inner['runs']:
                        need(digest(z.read(row['output']))==row['output_sha256']==expected[row['case'],row['seed']],'Final replay application output')
                        need(digest(z.read(row['elf']))==row['elf_sha256'],'Final replay application ELF')
                elif name=='files':
                    reference=read('files',ROOT/'results/ecosystem')
                    expected={r['label']:r['result'] for r in reference['runs']}
                    need(len(inner['runs'])==20,'Final replay file coverage')
                    for row in inner['runs']:
                        need(json.loads(z.read(row['stdout']))==row['result']==expected[row['label']],'Final replay file result')
                        need(row['exit_code']==row['expected_exit'],'Final replay file exit')
                    for matrix in NAMES:
                        x=solution(z.read(f'build/ecosystem/files/{matrix}_host.mtx'))
                        _,residual,backward=exact(z.read(f'build/sparse/{matrix}.xcsr'),x)
                        bound_checks(expected[matrix+'_host_solve'],residual,backward)
                else:
                    need(inner['runner_sha256']==build['executable_sha256'],'Final replay API runner')
                    need(len(inner['runs'])==len(inner['calculus_clients'])==2,'Final replay API coverage')
                    for suffix in ('software','mmio','software_calculus','mmio_calculus'):
                        need(b'XCAL_RV32 exit=0' in z.read('build/v5/adaptive_target/'+suffix+'.log'),'Final replay API consumer')
        package=json.loads(outer.read('reports/package.json'))
        need(package['passed'] and 'xc_verify_adaptive.h' in package['public_headers'] and package['calculus_client_stdout'],'Final installed package')


if __name__ == '__main__':
    main()
