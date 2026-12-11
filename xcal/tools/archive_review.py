#!/usr/bin/env python3
"""Freeze the exact source versions referenced by completed review experiments."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from source_identity import same_header_declarations

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/review'
VARIANTS = tuple('v'+str(n) for n in range(6, 14))
COURSE_PROFILES = {'rv32im': 'v8', 'clean_course': 'v8',
                   'rv32im_v10': 'v10', 'rv32im_v12': 'v12', 'rv32im_v13': 'v13'}
ROUTED_COURSE_PROFILES = ('rv32im', 'rv32im_v10', 'rv32im_v12', 'rv32im_v13')
LARGE_COURSE_PROFILES = ('rv32im', 'rv32im_v12', 'rv32im_v13')
REPORTS = ['blas_accuracy', 'clean_host', 'native_inputs', 'relinked', 'fpu_build', 'test', 'solve',
           'residual_1138_bus', 'residual_thermal1', 'residual_bcsstk18']
for variant in VARIANTS:
    REPORTS += [f'{variant}_unit/unit']
    REPORTS += [f'{variant}/{variant}_{part}' for part in ('build', 'applications', 'physical')]
for profile in ('ecosystem', *COURSE_PROFILES):
    REPORTS += [profile+'/'+part for part in
                ('build', 'files', 'applications', 'package', 'residual_validation')]
for profile in COURSE_PROFILES:
    REPORTS += [profile+'/'+part for part in ('adaptive_target', 'adaptive_validation')]
for profile in ROUTED_COURSE_PROFILES:
    REPORTS += [profile+'/physical']
for profile in LARGE_COURSE_PROFILES:
    REPORTS += [profile+'/'+part for part in ('full_software', 'thermal_complete')]
REPORTS += ['clean_course/replay', 'rv32im_v10/replay', 'rv32im_v13/replay']


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def driver(path):
    # Numerical C/assembly and selected RTL must match the current tree.
    return (path.startswith('build/') or path == 'CMakeLists.txt' or
            path.startswith('cmake/') or
            (path.startswith(('tools/', 'tests/')) and path.endswith(('.py', '.sh'))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--partial', action='store_true', help='Prepare snapshots while long experiments run; not a completed audit')
    args = parser.parse_args()
    archives = sorted(set(OUT.glob('*/build_sources.zip')) |
                      {OUT/(name+'.zip') for name in REPORTS if (OUT/(name+'.zip')).exists()} |
                      {p for p in (OUT/'sources.zip', OUT/'relinked.zip', OUT/'native_inputs.zip') if p.exists()})
    snapshots = [zipfile.ZipFile(p) for p in archives]
    payload, included = {}, []

    def locate(path, expected):
        candidates = [ROOT/path]
        for p in candidates:
            if p.is_file() and sha(p.read_bytes()) == expected:
                return p.read_bytes()
        key = 'sources/' + expected + '/' + path
        for z in snapshots:
            for member in (key, path):
                if member in z.namelist() and sha(z.read(member)) == expected:
                    return z.read(member)
        raise ValueError('Missing measured source: ' + path + ' ' + expected)

    for name in REPORTS:
        p = OUT/(name+'.json')
        if args.partial and not p.exists():
            continue
        report = json.loads(p.read_text())
        if report.get('passed') is False and not report.get('completed'):
            if args.partial:
                continue
            raise ValueError('Incomplete experiment: '+name)
        included.append(name)
        for path, expected in report.get('sources', {}).items():
            raw = locate(path, expected)
            current = ROOT/path
            if not driver(path):
                assert current.is_file() and (sha(current.read_bytes()) == expected or
                    same_header_declarations(path, raw, current.read_bytes())), ('Numerical source changed', name, path)
            payload['sources/'+expected+'/'+path] = raw
            if path.startswith('build/'):
                payload[path] = raw
    for path in ('tests/test_exact_competitors.py', 'tests/test_acc.py',
                 'tools/check_review.py', 'tools/archive_review.py', 'tools/published_adapters.py',
                 'tools/source_identity.py',
                 'examples/start.S', 'examples/large_linker.ld', 'examples/sparse_target.c',
                 'examples/residual_bench.c', 'src/xc_sparse.c', 'include/target_io.h',
                 'include/xc_sparse.h', 'include/xc_math.h', 'include/xc_vector.h'):
        payload[path] = (ROOT/path).read_bytes()
    for z in snapshots:
        z.close()
    archive = OUT/'sources.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(payload.items()):
            z.writestr(name, raw)
    record = {'complete': not args.partial, 'reports': included,
              'archive_sha256': sha(archive.read_bytes()),
              'artifacts': {name: sha(raw) for name, raw in payload.items()},
              'boundary': 'Exact source snapshots. Numerical implementation and selected RTL remain current; versioned build/test drivers are explicitly identified.'}
    (OUT/'sources.json').write_text(json.dumps(record, indent=2)+'\n')
    print('REVIEW_SOURCES_ARCHIVED', len(payload), 'complete', not args.partial)


if __name__ == '__main__':
    main()
