#!/usr/bin/env python3
"""Map and route the same RV32IM CPU with and without XACC."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from build_cpu import verify_core_receipt

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, log):
    with log.open('w') as stream:
        subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/unified/physical')
    parser.add_argument('--seeds', default='1,2,3')
    parser.add_argument('--models', type=Path, default=ROOT / 'build/mycpu')
    parser.add_argument('--configurations', default='software,xacc')
    args = parser.parse_args()
    wrapper = ROOT / 'rtl/mycpu_physical_top.sv'
    report = dict(wrapper_sha256=sha(wrapper),
                  device='LFE5U-85F', package='CABGA756', speed_grade=6, target_mhz=25,
                  boundary='Complete CPU; external RAM excluded; automatic pins; no board or power measurement.',
                  variants=[])
    builds = {}
    configurations = args.configurations.split(',')
    if not configurations or any(c not in ('software', 'xacc') for c in configurations):
        raise ValueError('Configurations must be software and/or xacc')
    for configuration in configurations:
        model = args.models.resolve() / configuration
        receipt = verify_core_receipt(json.loads((model / 'build.json').read_text()))
        source = model / 'XcalCore.sv'
        if sha(source) != receipt['rtl_sha256']:
            raise ValueError('Emitted RTL differs from its build receipt')
        builds[configuration] = (receipt, source)
    for configuration, (receipt, source) in builds.items():
        directory = args.output.resolve() / configuration
        directory.mkdir(parents=True, exist_ok=True)
        netlist = directory / 'netlist.json'
        script = ('read_slang --top mycpu_physical_top ' +
                  ' '.join(p.as_posix() for p in (source, wrapper)) +
                  '; synth_ecp5 -top mycpu_physical_top -json ' + netlist.as_posix() + '; check; stat')
        synthesis = [os.environ.get('YOSYS', 'yosys'), '-Q', '-T', '-p', script]
        run(synthesis, directory / 'synthesis.log')
        row = dict(configuration=configuration, build=receipt,
                   netlist_sha256=sha(netlist), synthesis=synthesis, runs=[])
        report['variants'].append(row)
        print('CPU_MAPPED', configuration, flush=True)
        for seed in map(int, args.seeds.split(',')):
            raw = directory / f'seed{seed}.json'
            command = ['nextpnr-ecp5', '--85k', '--package', 'CABGA756', '--speed', '6',
                       '--json', str(netlist), '--freq', '25', '--seed', str(seed),
                       '--lpf-allow-unconstrained', '--report', str(raw), '--detailed-timing-report']
            run(command, directory / f'seed{seed}.log')
            metrics = json.loads(raw.read_text())
            passed = bool(metrics.get('fmax')) and all(v['achieved'] >= 25 for v in metrics['fmax'].values())
            row['runs'].append(dict(seed=seed, command=command, passed=passed,
                                    fmax=metrics['fmax'], utilization=metrics['utilization'],
                                    report_sha256=sha(raw)))
            (args.output / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
            if not passed:
                raise RuntimeError('CPU failed the 25 MHz routing requirement')
            print('CPU_ROUTED', configuration, seed, metrics['fmax'], flush=True)


if __name__ == '__main__':
    main()
