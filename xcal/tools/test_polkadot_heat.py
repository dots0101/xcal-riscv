#!/usr/bin/env python3
"""Run the existing heat-scaling ELFs on the public exact-dot comparator."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from test_core import elf_to_hex

ROOT = Path(__file__).resolve().parents[1]


def main():
    build = ROOT / 'build/polkadot_core'
    exe = build / ('polka_core.exe' if os.name == 'nt' else 'polka_core')
    baseline = json.loads((ROOT / 'results/refine/heat_scaling.json').read_text())
    application = json.loads((ROOT / 'results/polkadot/applications.json').read_text())
    sources = {**baseline['sources'], **application['sources']}
    for name, expected in sources.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name
    sources[Path(__file__).relative_to(ROOT).as_posix()] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    rows = []
    for reference in baseline['runs']:
        if reference['mode'] != 'native':
            continue
        n = reference['n']
        elf = ROOT / 'build/refine' / reference['elf']
        image, binary = build / f'heat{n}.hex', build / f'heat{n}.bin'
        meta = elf_to_hex(elf, image)
        assert meta['elf_sha256'] == reference['elf_sha256'], ('changed ELF', n)
        run = subprocess.run([str(exe), f'+image={image}', f'+output={binary}',
                              '+max_cycles=1000000000'], capture_output=True,
                             text=True, timeout=900)
        (ROOT / f'results/polkadot/heat{n}.log').write_text(run.stdout + run.stderr)
        assert run.returncode == 0, run.stderr
        match = re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+)', run.stdout)
        assert match and int(match[1]) == 0, run.stdout
        output = binary.read_bytes()
        assert output.hex() == reference['stdout_hex'], ('different solution', n)
        assert int(match[3]) == reference['retired_instructions'], ('instruction mismatch', n)
        rows.append({'n': n, 'cycles': int(match[2]), 'instret': int(match[3]),
                     'xacc_cycles': reference['cycles'], 'output_bit_match': True,
                     'output_sha256': hashlib.sha256(output).hexdigest(), **meta})
        print('POLKADOT_HEAT_PASS', n, match[2], flush=True)
    assert [r['n'] for r in rows] == [31, 63, 127]
    receipt = {'passed': True, 'sources': sources, 'runs': rows,
               'contract': 'Same native ELFs, zero-wait clocked CPU and output bytes as the independent heat-scaling baseline'}
    (ROOT / 'results/polkadot/heat_scaling.json').write_text(json.dumps(receipt, indent=2) + '\n')


if __name__ == '__main__':
    main()
