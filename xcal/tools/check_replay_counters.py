#!/usr/bin/env python3
"""Separate executable rebuild effects from guest filename/argument costs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', type=Path, required=True)
    args = parser.parse_args()
    replay = args.checkout.resolve() / 'xcal'
    original = json.loads((ROOT / 'results/ecosystem/files.json').read_text())
    second = json.loads((replay / 'results/ecosystem/files.json').read_text())
    row = next(r for r in original['runs'] if r['label'] == '1138_bus_mmio_verify')
    other = next(r for r in second['runs'] if r['label'] == row['label'])
    for index in (1, 3, 4):
        assert sha(Path(row['command'][index])) == sha(Path(other['command'][index]))
    build = ROOT / 'build/ecosystem/replay_counters'
    build.mkdir(parents=True, exist_ok=True)
    runs, artifacts = [], []
    for model in ('original', 'rebuilt'):
        for parameter in (None, 1, 3, 4, 'all'):
            command = row['command'].copy()
            if model == 'rebuilt':
                command[0] = other['command'][0]
            for index in ((1, 3, 4) if parameter == 'all' else (() if parameter is None else (parameter,))):
                command[index] = other['command'][index]
            env = os.environ.copy()
            env['XCAL_BUS_SEED'] = '2'
            result = subprocess.run(command, capture_output=True, env=env, check=True)
            label = model + '_' + str(parameter)
            stdout, stderr = build / (label + '.stdout'), build / (label + '.stderr')
            stdout.write_bytes(result.stdout)
            stderr.write_bytes(result.stderr)
            assert json.loads(result.stdout) == row['result']
            instructions = int(re.search(rb'instructions=(\d+)', result.stderr)[1])
            bus = tuple(map(int, re.search(rb'clocks=(\d+) reads=(\d+) writes=(\d+)', result.stderr).groups()))
            assert bus == (row['device_clocks'], row['reads'], row['writes'])
            runs.append({'model': model, 'changed_guest_argument': parameter,
                         'instructions': instructions, 'device_clocks': bus[0],
                         'reads': bus[1], 'writes': bus[2], 'command': command,
                         'runner_sha256': sha(Path(command[0]))})
            artifacts += [stdout, stderr]
    for first, rebuilt in zip(runs[:5], runs[5:]):
        assert first['instructions'] == rebuilt['instructions']
    assert runs[0]['instructions'] == row['instructions']
    assert runs[4]['instructions'] == other['instructions']
    out = ROOT / 'results/ecosystem'
    archive = out / 'replay_counters.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in artifacts:
            z.write(p, p.relative_to(ROOT).as_posix())
    report = {'passed': True, 'runs': runs, 'same_arguments_same_counters': True,
              'filename_changes_explain_difference': True,
              'sources': {'tools/check_replay_counters.py': sha(Path(__file__))},
              'archive_sha256': sha(archive),
              'artifacts': {p.relative_to(ROOT).as_posix(): sha(p) for p in artifacts}}
    (out / 'replay_counters.json').write_text(json.dumps(report, indent=2) + '\n')
    print('REPLAY_COUNTERS_PASS', [(r['changed_guest_argument'], r['instructions']) for r in runs[:5]])


if __name__ == '__main__':
    main()
