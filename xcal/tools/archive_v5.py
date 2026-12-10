#!/usr/bin/env python3
"""Preserve versioned counter-design inputs before further cleanup or replay."""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/v5'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    archive = OUT / 'sources.zip'
    payload = {}
    if archive.exists():
        with zipfile.ZipFile(archive) as z:
            payload = {name: z.read(name) for name in z.namelist()}
    wanted = {}
    for report in OUT.glob('*.json'):
        if report.stem in ('sources', 'checked'):
            continue
        for path, sha in json.loads(report.read_text()).get('sources', {}).items():
            wanted.setdefault(path, set()).add(sha)
    # These two initial property tests predate their source-hash receipts.
    # Preserve their actual code before converting them to a shared harness.
    for path in ('tests/test_gamma_verifier.py', 'tests/test_interval_verifier.py',
                 'tools/gamma_verifier.c', 'tools/interval_verifier.c'):
        if (ROOT / path).exists():
            wanted.setdefault(path, set()).add(digest((ROOT / path).read_bytes()))
    for path, versions in wanted.items():
        for sha in versions:
            key = 'sources/' + sha + '/' + path
            raw = (ROOT / path).read_bytes() if (ROOT / path).exists() else b''
            if digest(raw) != sha:
                raw = payload.get(key, b'')
            assert digest(raw) == sha, ('Missing frozen source', path, sha)
            payload[key] = raw
    for report in OUT.glob('*_build.json'):
        data = json.loads(report.read_text())
        executable = ROOT / 'build/v5' / data['variant'] / 'core.exe'
        if not executable.exists():
            executable = executable.with_suffix('')
        assert digest(executable.read_bytes()) == data['executable_sha256']
        payload[executable.relative_to(ROOT).as_posix()] = executable.read_bytes()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, raw in sorted(payload.items()):
            z.writestr(path, raw)
    result = {'archive_sha256': digest(archive.read_bytes()),
              'artifacts': {p: digest(raw) for p, raw in payload.items()},
              'archiver_sha256': digest(Path(__file__).read_bytes())}
    (OUT / 'sources.json').write_text(json.dumps(result, indent=2) + '\n')
    print('V5_SOURCES_ARCHIVED', len(payload))


if __name__ == '__main__':
    main()
