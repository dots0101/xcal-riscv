#!/usr/bin/env python3
"""Audit the independent review and its historical controls from a clean checkout.

No archived program is executed. Recompute numerical answers with Fraction,
check complete output bytes, and bind every cycle count to its execution log.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

from check_ecosystem import ROOT, exact, solution, bound_checks
from source_identity import same_header_declarations
from published_adapters import published_adapter
from archive_review import VARIANTS, COURSE_PROFILES, ROUTED_COURSE_PROFILES, LARGE_COURSE_PROFILES

OUT = ROOT / 'results/review'
NAMES = ('1138_bus', 'thermal1', 'bcsstk18')
METHODS = {'xsum', 'fpe1', 'fpe2', 'fpe4', 'fpe8'}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(name):
    return json.loads((OUT / (name + '.json')).read_text())


def archive(name):
    report = read(name)
    raw = (OUT / (name + '.zip')).read_bytes()
    assert digest(raw) == report['archive_sha256'], name
    z = zipfile.ZipFile(OUT / (name + '.zip'))
    for member, expected in report.get('artifacts', {}).items():
        assert digest(z.read(member)) == expected, (name, member)
    return report, z


def sources(report, snapshot):
    from archive_review import driver
    for path, expected in report.get('sources', {}).items():
        current = ROOT / path
        if current.exists() and digest(current.read_bytes()) == expected:
            continue
        key = 'sources/' + expected + '/' + path
        measured = snapshot.read(key)
        assert digest(measured) == expected, ('Missing measured source', path)
        assert driver(path) or (current.is_file() and same_header_declarations(
            path, measured, current.read_bytes())), ('Current numerical source changed', path)


def counter(raw, cycles, instructions):
    found = re.search(rb'CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)', raw)
    assert found and tuple(map(int, found.groups())) == (cycles, instructions)
    assert cycles > instructions > 0


def competitors(snapshot):
    from test_exact_competitors import cases
    from test_acc import bits, oracle
    expected_test = b''.join(
        struct.pack('<Q', oracle([(bits(x if sx else row[0][0]),
                                   bits(y if sy else row[0][1])) for x, y in row], 0)[0])
        for row in cases() for sx, sy in ((1, 1), (2, 3), (-1, -2), (0, 1), (1, 0)))
    before = read('competitors_before')
    assert not before['passed'] and len(before['runs']) == 9
    for row in before['runs']:
        adapter = row['method'].rstrip('0123456789')
        published_adapter('tools/' + adapter + '.c', row['source_sha256'])
        assert row['cases'] == 640 and row['failure_count'] > 0
        assert row['first_failure']['actual'] != row['first_failure']['expected']
    host = read('exact_competitors_host')
    assert host['passed'] and len(host['runs']) == 9
    for row in host['runs']:
        path = ROOT / 'tools' / (row['method'].rstrip('0123456789') + '.c')
        assert digest(path.read_bytes()) == row['source_sha256']
        assert row['cases'] == 640 and not row['failures']
    wide = read('exact_competitors_range')
    assert wide['passed'] and wide['case_family'] == 'wide_range' and len(wide['runs']) == 9
    assert wide['test_source_sha256'] == digest((ROOT/'tests/test_exact_competitors.py').read_bytes())
    for row in wide['runs']:
        path = ROOT/'tools'/(row['method'].rstrip('0123456789')+'.c')
        assert digest(path.read_bytes()) == row['source_sha256']
        assert row['cases'] == 8310 and not row['failures']
    built = read('fpu_build')
    sources(built, snapshot)
    optimized = json.loads((ROOT/'results/optimized/artifacts.json').read_text())
    path = ROOT/'results/optimized/artifacts.zip'
    assert digest(path.read_bytes()) == optimized['sha256']
    with zipfile.ZipFile(path) as z:
        expected_solve = z.read('build/optimized/applications/1138_bus_signfill_wait0.bin')
    results, expected_residual = {}, {}
    # Residual timing checks a frozen supplied solution. It is not necessarily
    # the later certified/refined answer used by the file-workflow experiments.
    for name in NAMES:
        meta = json.loads((ROOT/f'results/ecosystem/{name}_residuals.json').read_text())
        path = ROOT/f'results/ecosystem/{name}_residuals.zip'
        assert digest(path.read_bytes()) == meta['archive_sha256']
        with zipfile.ZipFile(path) as data:
            members = [member for member in data.namelist()
                       if member.startswith(f'build/sparse/{name}_xcal_') and member.endswith('.mtx')]
            assert len(members) == 1
            raw = exact(data.read(f'build/sparse/{name}.xcsr'), solution(data.read(members[0])))[0]
            assert raw == data.read(f'build/ecosystem/residuals/{name}/oracle.bin')
            expected_residual[name] = raw
    expected_outputs = {'test': expected_test, 'solve': expected_solve,
                        **{'residual_' + name: value for name, value in expected_residual.items()}}
    _, prior_sources = archive('cancellation_fix/sources')
    for prefix in ('', 'cancellation_fix/'):
        prior = bool(prefix)
        for label, expected in expected_outputs.items():
            report, z = archive(prefix + label)
            if prior:
                checked = dict(report)
                checked['sources'] = dict(report['sources'])
                for path in ('tools/fma_adapter.c', 'tools/fpe_adapter.c', 'tools/fpe_lazy_adapter.c'):
                    assert digest(prior_sources.read(path)) == checked['sources'].pop(path)
                sources(checked, snapshot)
            else:
                sources(report, snapshot)
            wanted = METHODS | {'eager1', 'eager2', 'eager4', 'eager8'} if label == 'test' else METHODS
            actual = {row['method'] for row in report['runs']}
            assert report['passed'] and not report.get('partial',False) and actual == wanted
            assert len(report['runs']) == len(actual)
            assert report['expected_sha256'] == digest(expected), (prefix, label, 'oracle input/output mismatch')
            base = 'build/review/competitors/' + label + '/'
            assert z.read(base + 'expected.bin') == expected
            results.setdefault(label, {})
            for row in report['runs']:
                name = base + row['method']
                raw = z.read(name + '.bin')
                assert raw == expected and digest(raw) == row['output_sha256']
                assert digest(z.read(name + '.elf')) == row['elf_sha256']
                assert row['simulator_sha256'] == built['sha256']
                counter(z.read(name + '.log'), row['cycles'], row['instructions'])
                method = ('original_guard_' if prior else 'zero_aware_') + row['method']
                results[label][method] = row['cycles']
            z.close()
    prior_sources.close()

    return results


def candidate(snapshot, variant):
    report, z = archive(f'{variant}_unit/unit')
    sources(report, snapshot)
    with zipfile.ZipFile(ROOT / 'results/optimized/artifacts.zip') as old:
        assert z.read(f'build/{variant}/unit/vectors.txt') == old.read('build/optimized/signfill_test/acc_vectors.txt')
    assert len(report['runs']) == 2
    for row in report['runs']:
        serial = int(row['serial_multiplier'])
        assert row['passed'] and row['commands'] == 206513
        assert b'ACC_PASS commands=206513' in z.read(f'build/{variant}/unit/unit{serial}.log')
        assert b'FATAL:' in z.read(f'build/{variant}/unit/bad{serial}.log')
    z.close()
    built = read(f'{variant}/{variant}_build')
    sources(built, snapshot)
    report, z = archive(f'{variant}/{variant}_applications')
    sources(report, snapshot)
    assert report['passed'] and report['executable_sha256'] == built['executable_sha256']
    assert len(report['runs']) == 7
    controls = [zipfile.ZipFile(ROOT / 'results/optimized/artifacts.zip'),
                zipfile.ZipFile(ROOT / 'results/ecosystem/certificates.zip')]
    controls += [zipfile.ZipFile(ROOT / f'results/ecosystem/{name}_residuals.zip') for name in NAMES]
    cycles = {}
    for row in report['runs']:
        raw = z.read(row['output'])
        reference = [c.read(row['reference']) for c in controls if row['reference'] in c.namelist()]
        assert reference and all(raw == expected for expected in reference)
        assert digest(raw) == row['output_sha256']
        assert digest(z.read(row['elf'])) == row['elf_sha256']
        counter(z.read(row['output'].replace('.bin', '.log')), row['cycles'], row['instructions'])
        cycles[row['label']] = row['cycles']
    z.close()
    for c in controls:
        c.close()
    physical, z = archive(f'{variant}/{variant}_physical')
    sources(physical, snapshot)
    assert physical['completed'] and [row['seed'] for row in physical['runs']] == [1, 2, 3]
    passed = []
    for row in physical['runs']:
        metrics = json.loads(z.read(f"build/v5/{variant}/seed{row['seed']}.json"))
        assert metrics['fmax'] == row['fmax'] and metrics['utilization'] == row['utilization']
        success = row['exit_code'] == 0 and bool(row['fmax']) and all(c['achieved'] >= 25 for c in row['fmax'].values())
        assert success == row['passed']
        passed.append(success)
    z.close()
    return {'variant': variant, 'cycles': cycles, 'physical_seeds_passed': passed,
            'eligible_at_25mhz': all(passed)}


def public_files(snapshot, profile):
    course_profile = profile in COURSE_PROFILES
    built = read(profile + '/build')
    sources(built, snapshot)
    assert built['accumulator'] == COURSE_PROFILES.get(profile, 'v5') and not built['upstream_modified']
    report, z = archive(profile + '/files')
    sources(report, snapshot)
    assert report['runner_sha256'] == built['executable_sha256']
    assert len(report['runs']) == 20
    if course_profile:
        assert report['isa'] == 'rv32im'
        for member in z.namelist():
            if member.endswith('.elf'): rv32im_elf(z.read(member))
    old = json.loads((ROOT / 'results/v5/ecosystem/files.json').read_text())
    expected = {row['label']: row for row in old['runs']}
    improvements = []
    for row in report['runs']:
        assert json.loads(z.read(row['stdout'])) == row['result'] == expected[row['label']]['result']
        assert row['exit_code'] == row['expected_exit']
        if row['target'] != 'host':
            raw = z.read(row['stderr'])
            count = re.search(rb'instructions=(\d+)', raw)
            assert count and int(count[1]) == row['instructions']
            if row['label'].endswith('_solve'):
                improvements.append({'label': row['label'],
                                     'reference_rv32imfd_instructions': expected[row['label']]['instructions'],
                                     'current_isa': 'rv32im' if course_profile else 'rv32imfd',
                                     'after_instructions': row['instructions']})
    assert sum(row['expected_exit'] == 4 for row in report['runs']) == 6
    for name in NAMES:
        x = solution(z.read(f'build/ecosystem/files/{name}_host.mtx'))
        _, residual, backward = exact(z.read(f'build/sparse/{name}.xcsr'), x)
        bound_checks(expected[name + '_host_solve']['result'], residual, backward)
    z.close()
    return improvements


def rv32im_elf(raw):
    """Check ELF attributes and reject floating/vector/compressed opcodes."""
    assert raw[:7] == b'\x7fELF\x01\x01\x01'
    assert struct.unpack_from('<H', raw, 18)[0] == 243
    offset = struct.unpack_from('<I', raw, 32)[0]
    size, count, strings = struct.unpack_from('<HHH', raw, 46)
    sections = [struct.unpack_from('<10I', raw, offset + i*size) for i in range(count)]
    names = raw[sections[strings][4]:sections[strings][4]+sections[strings][5]]
    attributes, instructions = None, 0
    # RV32I/M opcodes. The course path uses MMIO, not custom instruction ABI.
    allowed = {0x03, 0x0f, 0x13, 0x17, 0x23, 0x33, 0x37, 0x63, 0x67, 0x6f, 0x73}
    for section in sections:
        name = names[section[0]:].split(b'\0', 1)[0]
        data = raw[section[4]:section[4]+section[5]]
        if name == b'.riscv.attributes':
            match = re.search(rb'rv32i[^\0]+', data)
            assert match
            attributes = match[0].decode()
            assert not re.search(r'_(?:a|c|f|d|v)\d', attributes), attributes
        if section[2] & 4:  # SHF_EXECINSTR
            assert len(data) % 4 == 0, (name, len(data))
            for at in range(0, len(data), 4):
                word = struct.unpack_from('<I', data, at)[0]
                if word == 0:  # Section alignment padding, not an instruction.
                    continue
                assert word & 0x7f in allowed, ('Not RV32IM', name, hex(at), hex(word))
                instructions += 1
    assert attributes and instructions > 0
    return attributes



def isa_negative_controls(raw):
    offset = struct.unpack_from('<I', raw, 32)[0]
    size, count = struct.unpack_from('<HH', raw, 46)
    executable = next(struct.unpack_from('<10I', raw, offset+i*size)
                      for i in range(count)
                      if struct.unpack_from('<10I', raw, offset+i*size)[2] & 4)
    opcode = bytearray(raw)
    struct.pack_into('<I', opcode, executable[4], 0x00000053)  # FADD.S
    attributes = raw.replace(b'_m2p0', b'_f2p0', 1)
    assert attributes != raw
    for broken in (opcode, attributes):
        try:
            rv32im_elf(broken)
        except AssertionError:
            continue
        raise AssertionError('ISA checker accepted a forbidden floating-point input')


def course_contracts(snapshot, profile='rv32im'):
    built = read(profile+'/build')
    assert built['isa'] == 'rv32im' and built['accumulator'] == COURSE_PROFILES[profile]
    assert all('CONFIG_EXT_'+extension+'=n\n' in built['upstream_effective_config'] for extension in ('F','D'))
    negative_checked = False
    for label in ('applications', 'adaptive_target'):
        report, z = archive(profile+'/' + label)
        sources(report, snapshot)
        assert report['passed'] and report['isa'] == 'rv32im'
        assert report['runner_sha256'] == built['executable_sha256']
        for member in z.namelist():
            if member.endswith('.elf'):
                raw = z.read(member)
                rv32im_elf(raw)
                if not negative_checked:
                    isa_negative_controls(raw)
                    negative_checked = True
        if label == 'applications':
            assert len(report['runs']) == 14
            with zipfile.ZipFile(OUT/'ecosystem/applications.zip') as control:
                for row in report['runs']:
                    raw = z.read(row['output'])
                    assert raw == control.read(row['output'])
                    assert digest(raw) == row['output_sha256']
                    assert digest(z.read(row['elf'])) == row['elf_sha256']
        else:
            assert len(report['runs']) == len(report['calculus_clients']) == 2
            for row in report['runs']:
                assert row['passed'] and not row['fmadd_d_present']
                name = 'build/review/adaptive_rv32im/' + row['backend']
                assert digest(z.read(name+'.elf')) == row['elf_sha256']
                assert b'XCAL_RV32 exit=0' in z.read(name+'.log')
        z.close()
    assert negative_checked
    for label, cases, rows in (('residual_validation', 725, 3556), ('adaptive_validation', 1223, 6088)):
        report = read(profile+'/' + label)
        sources(report, snapshot)
        assert report['passed'] and report['cases'] == cases and report['rows'] == rows
    package = read(profile+'/package')
    sources(package, snapshot)
    assert package['passed'] and package['client_stdout'] and package['calculus_client_stdout']


def large_course_solves(snapshot, profile):
    built = read(profile+'/build')
    _, files = archive(profile+'/files')
    software, z = archive(profile+'/full_software')
    sources(software, snapshot)
    assert software['passed'] and software['isa'] == 'rv32im'
    assert software['runner_sha256'] == built['executable_sha256']
    assert {row['matrix'] for row in software['runs']} == {'thermal1', 'bcsstk18'}
    rv32im_elf(z.read('build/library-rv32im-software/xcal.elf'))
    for row in software['runs']:
        name = row['matrix']
        x = solution(z.read(row['solution']))
        assert x == solution(files.read(f'build/ecosystem/files/{name}_host.mtx'))
        _, residual, backward = exact(z.read(f'build/sparse/{name}.xcsr'), x)
        bound_checks(row['result'], residual, backward)
        log = z.read(f'build/ecosystem/full_software/{name}.stderr')
        assert b'reads=0 writes=0' in log
        assert int(re.search(rb'instructions=(\d+)', log)[1]) == row['instructions']
    z.close()
    thermal, z = archive(profile+'/thermal_complete')
    sources(thermal, snapshot)
    assert thermal['passed'] and thermal['isa'] == 'rv32im'
    assert thermal['runner_sha256'] == built['executable_sha256']
    rv32im_elf(z.read('build/ecosystem/thermal/xcal.elf'))
    x = solution(z.read('build/ecosystem/thermal/solution.mtx'))
    assert x == solution(files.read('build/ecosystem/files/thermal1_host.mtx'))
    _, residual, backward = exact(z.read('build/sparse/thermal1.xcsr'), x)
    bound_checks(thermal['result'], residual, backward)
    log = z.read('build/ecosystem/thermal/stderr.log')
    assert int(re.search(rb'instructions=(\d+)', log)[1]) == thermal['instructions']
    counters = re.search(rb'XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)', log)
    assert tuple(map(int, counters.groups())) == tuple(thermal[k] for k in ('device_clocks', 'reads', 'writes'))
    assert thermal['reads'] > 0 and thermal['writes'] > 0
    z.close()
    files.close()



def clean_host(snapshot):
    report, z = archive('clean_host')
    sources(report, snapshot)
    assert report['passed'] and not report['tracked_changes']
    for name, count in (('residual_validation',725),('adaptive_validation',1223)):
        result = json.loads(z.read(name+'.json'))
        sources(result, snapshot)
        assert result['passed'] and result['cases'] == count
    package = json.loads(z.read('package.json'))
    sources(package, snapshot)
    assert package['passed'] and package['client_stdout'] and package['calculus_client_stdout']
    log = z.read('rebuild.log')
    assert b'Building C object CMakeFiles/xcal.dir/' in log
    assert b'CERTIFIED_SOLVER_FAILURE_CONTRACTS_PASS' in log
    assert b'"certificate_passed":true' in log
    z.close()


def relinked_inputs(snapshot):
    from relink_review import load_image
    report, z = archive('relinked')
    sources(report, snapshot)
    assert report['passed'] and len(report['runs']) == 29
    seen = set()
    for row in report['runs']:
        key = row['label'], row['method']
        assert key not in seen
        seen.add(key)
        execution = next(value for value in read(row['label'])['runs'] if value['method'] == row['method'])
        assert row['elf_sha256'] == execution['elf_sha256']
        rebuilt = z.read(row['rebuilt_elf'])
        assert digest(rebuilt) == row['relinked_sha256']
        with zipfile.ZipFile(OUT/(row['label']+'.zip')) as original:
            member = f'build/review/competitors/{row["label"]}/{row["method"]}.elf'
            raw = original.read(member)
        assert digest(raw) == row['elf_sha256']
        assert load_image(raw) == load_image(rebuilt) == row['load_image']
        assert row['log'] in z.namelist()
    z.close()




def native_inputs(snapshot):
    from relink_review import load_image
    report, z = archive('native_inputs')
    sources(report, snapshot)
    assert report['passed'] and len(report['runs']) == 7
    control, original = archive('v8/v8_applications')
    by_label = {row['label']:row for row in control['runs']}
    assert {row['label'] for row in report['runs']} == set(by_label)
    for row in report['runs']:
        before = original.read(by_label[row['label']]['elf'])
        after = z.read(row['elf'])
        assert digest(before) == row['original_elf_sha256']
        assert digest(after) == row['elf_sha256']
        assert load_image(before) == load_image(after) == row['load_image']
        assert z.read(row['output']) == original.read(by_label[row['label']]['output'])
    z.close()
    original.close()



def course_physical(snapshot, profile):
    report, z = archive(profile+'/physical')
    sources(report, snapshot)
    built = read(profile+'/build')
    assert report['completed'] and report['accumulator'] == built['accumulator']
    for path, value in report['sources'].items():
        if path in built['sources']:
            assert value == built['sources'][path]
    assert [row['seed'] for row in report['runs']] == [1, 2, 3]
    passed = []
    for row in report['runs']:
        raw = json.loads(z.read(f"build/ecosystem/physical/seed{row['seed']}.json"))
        assert raw['fmax'] == row['fmax'] and raw['utilization'] == row['utilization']
        success = row['exit_code'] == 0 and bool(row['fmax']) and all(
            value['achieved'] >= 25 for value in row['fmax'].values())
        assert success == row['passed']
        passed.append(success)
    assert report['passed'] == all(passed)
    z.close()
    return {'profile': profile, 'accumulator': report['accumulator'],
            'resources': report['runs'][0]['utilization'], 'physical_seeds_passed': passed,
            'eligible_at_25mhz': all(passed),
            'minimum_mhz': min(value['achieved'] for row in report['runs'] for value in row['fmax'].values())}


def hardware_selection(checked, course):
    selection = read('selection')
    native_eligible = [row for row in checked if row['eligible_at_25mhz']]
    areas = {row['variant']: read(row['variant']+'/'+row['variant']+'_physical')['runs'][0]['utilization']
             for row in native_eligible}
    course_eligible = {row['accumulator']: row for row in course if row['eligible_at_25mhz']}
    eligible = [row for row in native_eligible if row['variant'] in course_eligible]
    selected = min(eligible, key=lambda row: areas[row['variant']]['TRELLIS_COMB']['used'])['variant']
    assert selection['variant'] == selected
    assert selection['course_profile'] == course_eligible[selected]['profile']
    assert selection['resources'] == areas[selected]
    assert selection['applications'] == f'results/review/{selected}/{selected}_applications.json'
    assert selection['physical'] == f'results/review/{selected}/{selected}_physical.json'
    fastest = min(native_eligible, key=lambda row: row['cycles']['complete_1138'])['variant']
    assert selection['fastest_eligible']['variant'] == fastest


def clean_course_replay(profile):
    replay, z = archive(profile+'/replay')
    assert replay['passed'] and not replay['project']['tracked_changes'] and not replay['upstream']['tracked_changes']
    assert replay['upstream']['commit'] == read(profile+'/build')['commit']
    assert b'ECOSYSTEM_BUILD_ARCHIVED' in z.read('rebuild.log')
    z.close()


def published_blas_accuracy(snapshot):
    from check_blas_accuracy import audit_archive, PREFIX, BACKENDS
    report, z = archive('blas_accuracy')
    sources(report, snapshot)
    built = read(read('selection')['course_profile']+'/build')
    assert report['passed'] and report['isa'] == 'rv32im'
    assert report['runner_sha256'] == built['executable_sha256']
    assert report['accumulator'] == built['accumulator']
    assert report['upstream']['commit'] == '92cc7c553e4b67f695b013e074feb5b19749ae14'
    assert re.fullmatch(r'[0-9a-f]{64}', report['generator_executable_sha256'])
    assert not {PREFIX+'inputs', PREFIX+'inputs.exe'} & set(z.namelist())
    assert [row['backend'] for row in report['executions']] == list(BACKENDS)
    for row in report['executions']:
        backend = row['backend']
        assert digest(z.read(PREFIX+backend+'.bin')) == row['output_sha256']
        if backend in ('software','mmio'):
            elf = z.read(PREFIX+backend+'.elf')
            assert digest(elf) == row['elf_or_executable_sha256']
            rv32im_elf(elf)
            log = z.read(PREFIX+backend+'.log')
            assert int(re.search(rb'XCAL_RV32 exit=0 instructions=(\d+)',log)[1]) == row['instructions']
            bus = re.search(rb'XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)',log)
            assert tuple(map(int,bus.groups())) == tuple(row[k] for k in ('device_clocks','reads','writes'))
            assert (row['reads']>0 and row['writes']>0) if backend=='mmio' else row['reads']==row['writes']==0
    result = audit_archive(report,z)
    z.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-only', action='store_true', help='Skip the three historical control audits')
    args = parser.parse_args()
    if not args.review_only:
        for name in ('check_optimized.py', 'check_ecosystem.py', 'check_v5.py'):
            run = subprocess.run([sys.executable, str(ROOT / 'tools' / name)], capture_output=True, text=True)
            if run.returncode:
                raise RuntimeError(name + '\n' + run.stdout[-2000:] + run.stderr[-2000:])
            print('HISTORICAL_CONTROL_CHECKED', name, flush=True)
    manifest, snapshot = archive('sources')
    assert manifest['complete']
    sys.path.insert(0, str(ROOT / 'tests'))
    results = competitors(snapshot)
    print('REPAIRED_COMPETITORS_CHECKED both guard variants: 5760 target cases and 4 complete workloads each', flush=True)
    relinked_inputs(snapshot)
    native_inputs(snapshot)
    clean_host(snapshot)
    hardware = [candidate(snapshot, variant) for variant in VARIANTS]
    peripherals = [course_physical(snapshot, profile) for profile in ROUTED_COURSE_PROFILES]
    hardware_selection(hardware, peripherals)
    workflow = public_files(snapshot, 'ecosystem')
    course = {}
    for profile in COURSE_PROFILES:
        course[profile] = public_files(snapshot, profile)
        course_contracts(snapshot, profile)
    for profile in ('clean_course', 'rv32im_v10', 'rv32im_v13'):
        clean_course_replay(profile)
    for profile in LARGE_COURSE_PROFILES:
        large_course_solves(snapshot, profile)
    blas = published_blas_accuracy(snapshot)
    summary = {'passed': True, 'published_blas_accuracy': blas, 'competitors': results, 'hardware_candidate': hardware,
               'course_peripherals': peripherals, 'public_solve': workflow, 'rv32im_solve': course,
               'fresh_checkout_profiles': ['clean_course', 'rv32im_v10', 'rv32im_v13'], 'isa_negative_controls': 2,
               'checker_sha256': digest(Path(__file__).read_bytes())}
    (OUT / 'checked.json').write_text(json.dumps(summary, indent=2) + '\n')
    print('INDEPENDENT_REVIEW_EVIDENCE_CHECKED', flush=True)


if __name__ == '__main__':
    main()
