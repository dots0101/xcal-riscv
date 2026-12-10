#!/usr/bin/env python3
"""Matched ECP5 comparison without ABC's optional MFS resubstitution pass.

Both designs use the same mapping script. ABC's generated equivalence check,
Yosys structural checks and nextpnr resource checks remain enabled. Timing
failure is allowed to produce a diagnostic report, but never counted as a pass.
"""
import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['acc', 'polkadot'], required=True)
    args = parser.parse_args()
    build = ROOT / 'build/physical_nomfs' / args.mode
    out = ROOT / 'results/physical_nomfs'
    build.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    summary = out / f'{args.mode}_summary.json'
    summary.unlink(missing_ok=True)
    original = ROOT / 'rtl/rv32_xcal_core.sv'
    common = [ROOT / 'rtl' / n for n in ('xcal_unit.sv', 'xcal_umac_unit.sv', 'rv32_physical_top.sv')]
    if args.mode == 'acc':
        paths = common + [original, ROOT / 'rtl/xc_acc_unit.sv']
    else:
        core = build / 'rv32_xcal_core.sv'
        text = original.read_text()
        assert text.count('xc_acc_unit unit(') == 1
        core.write_text(text.replace('xc_acc_unit unit(', 'polkadot_acc_adapter unit('))
        paths = common + [core, ROOT / 'rtl/polkadot_acc_adapter.sv', ROOT / 'vendor/polkadot/polkadot.v']
    provenance = list(dict.fromkeys(paths + [original, Path(__file__)]))
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in provenance}
    mapping = '&scorr; &sweep; &dc2; &dch -f -r; &ps; &if -W 300 -v\n'
    abc_script = build / 'mapping.abc'
    abc_script.write_text(mapping)
    net = build / 'netlist.json'
    script = 'verilog_defaults -add -unroll-limit 10000; '
    script += 'read_slang --top rv32_physical_top -G ENABLE_XACC=1 ' + ' '.join(map(str, paths))
    # Yosys's stop label is exclusive: include flip-flop mapping before ABC.
    script += '; synth_ecp5 -top rv32_physical_top -run begin:map_luts'
    script += '; check -latchonly -assert; techmap -map +/lattice/latches_map.v'
    script += f'; abc9 -W 300 -script {abc_script}; clean'
    script += f'; synth_ecp5 -top rv32_physical_top -run map_cells: -json {net}; check; stat'
    yosys = os.environ.get('YOSYS', 'yosys')
    with (out / f'{args.mode}_synthesis.log').open('w') as log:
        subprocess.run([yosys, '-Q', '-T', '-p', script], cwd=ROOT, check=True,
                       stdout=log, stderr=subprocess.STDOUT)
    print('NOMFS_MAPPED', args.mode, flush=True)
    runs = []
    for seed in (1, 2, 3):
        report = out / f'{args.mode}_seed{seed}.json'
        report.unlink(missing_ok=True)
        command = ['nextpnr-ecp5', '--85k', '--package', 'CABGA756', '--speed', '6',
                   '--json', str(net), '--freq', '25', '--seed', str(seed),
                   '--lpf-allow-unconstrained', '--timing-allow-fail', '--report', str(report),
                   '--detailed-timing-report', '--textcfg', str(build / f'seed{seed}.config')]
        with (out / f'{args.mode}_seed{seed}.log').open('w') as log:
            run = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        row = {'seed': seed, 'exit_code': run.returncode, 'command': command, 'timing_passed': False}
        if report.exists():
            metrics = json.loads(report.read_text())
            row['metrics'] = metrics
            clocks = list(metrics.get('fmax', {}).values())
            row['timing_passed'] = run.returncode == 0 and bool(clocks) and all(c['achieved'] >= 25 for c in clocks)
        runs.append(row)
        print('NOMFS_ROUTE', args.mode, seed, run.returncode, row['timing_passed'], flush=True)
    assert hashes == {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in provenance}
    receipt = {'mode': args.mode, 'device': 'LFE5U-85F', 'package': 'CABGA756', 'speed_grade': 6,
               'target_mhz': 25, 'mapping_script': mapping, 'synthesis_script': script,
               'sources': hashes, 'netlist_sha256': hashlib.sha256(net.read_bytes()).hexdigest(),
               'yosys': subprocess.check_output([yosys, '-V'], text=True).strip(),
               'nextpnr': subprocess.run(['nextpnr-ecp5', '--version'], capture_output=True, text=True).stderr.strip(),
               'runs': runs, 'boundary': 'Matched no-MFS mapping; internal clock only; no board or external-memory timing. Timing-allow-fail preserves diagnostics and is not a timing pass.'}
    summary.write_text(json.dumps(receipt, indent=2) + '\n')


if __name__ == '__main__':
    main()
