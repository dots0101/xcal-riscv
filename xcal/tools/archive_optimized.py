#!/usr/bin/env python3
"""Archive measured ELFs, generated sources, complete outputs and test vectors."""
import json
import zipfile
from pathlib import Path
from optimized_evidence import ROOT, OUT, digest, sources, executions, output_path, elf_path


def main():
    files = set()
    for receipt in OUT.glob('*.json'):
        if receipt.name in ('artifacts.json', 'checked.json'):
            continue
        report = json.loads(receipt.read_text())
        files.update(p for p in sources(report) if p.startswith('build/'))
        for row in executions(report):
            files.update((output_path(row), elf_path(row)))
            log = Path(output_path(row)).with_suffix('.log').as_posix()
            if (ROOT / log).exists():
                files.add(log)
    for directory in ('protocol', 'signfill_test'):
        for pattern in ('*.sv', '*vectors.txt', '*rtl.log', 'run.log'):
            files.update(p.relative_to(ROOT).as_posix() for p in (ROOT / 'build/optimized' / directory).glob(pattern))
    files.update(('build/sparse/1138_bus.xcsr', 'build/sparse/sparse_data.h',
                  'build/sparse/xc_sparse_fma.c', 'build/optimized/applications/xc_sparse_plain_stream.c'))
    for directory in ('applications', 'scalar_test', 'fpe', 'fpe_lazy'):
        for pattern in ('*.c', '*.h'):
            files.update(p.relative_to(ROOT).as_posix() for p in (ROOT / 'build/optimized' / directory).glob(pattern))
    archive = OUT / 'artifacts.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            z.write(ROOT / name, name)
    report = {'file': archive.name, 'sha256': digest(archive.read_bytes()),
              'entries': {p: digest((ROOT / p).read_bytes()) for p in sorted(files)},
              'sources': {'tools/archive_optimized.py': digest(Path(__file__).read_bytes())}}
    (OUT / 'artifacts.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'Archived {len(files)} artifacts, {archive.stat().st_size} bytes')


if __name__ == '__main__':
    main()
