#!/usr/bin/env python3
"""Route the exact Chisel/AXI peripheral used by the official-rv32emu replay.

Run reproduce_ecosystem.py with --rv32emu first. This measures the peripheral
boundary only, not a CPU, external RAM, a board or power consumption.
"""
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


def run(command, log):
    with log.open('w') as output:
        return subprocess.run(list(map(str,command)), cwd=ROOT,
                              stdout=output, stderr=subprocess.STDOUT).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path,
                        default=Path(os.environ.get('XCAL_ECOSYSTEM_RESULTS',
                                                    ROOT/'results/replay/rv32im')))
    args = parser.parse_args()
    record = json.loads((args.records/'build.json').read_text())
    generated = [ROOT/name for name in record['sources']
                 if name.startswith('build/ecosystem/mycpu/build/generated/')
                 and name.endswith('.sv')]
    assert len(generated) == 3
    paths = generated + [ROOT/name for name in record['sources']
                         if name.startswith(('rtl/','integrations/mycpu/'))]
    for path in paths:
        name = path.relative_to(ROOT).as_posix()
        assert sha(path) == record['sources'][name], name
    paths.append(Path(__file__))
    sources = {p.relative_to(ROOT).as_posix():sha(p) for p in paths}
    build = ROOT/'build/ecosystem/physical'
    build.mkdir(parents=True, exist_ok=True)
    netlist = build/'netlist.json'
    script = 'read_slang --top XaccPeripheral '+' '.join(str(p) for p in generated)
    script += '; synth_ecp5 -top XaccPeripheral -json '+str(netlist)+'; check; stat'
    synthesis = [os.environ.get('YOSYS','yosys'), '-Q', '-T', '-p', script]
    assert run(synthesis, build/'synthesis.log') == 0, 'See synthesis.log'
    rows = []
    for seed in (1,2,3):
        metrics = build/f'seed{seed}.json'
        log = build/f'seed{seed}.log'
        command = ['nextpnr-ecp5','--85k','--package','CABGA756','--speed','6',
                   '--json',netlist,'--freq','25','--seed',str(seed),
                   '--lpf-allow-unconstrained','--report',metrics,
                   '--detailed-timing-report','--textcfg',build/f'seed{seed}.config']
        code = run(command,log)
        value = json.loads(metrics.read_text())
        fmax = value['fmax']
        passed = code == 0 and bool(fmax) and all(v['achieved'] >= 25 for v in fmax.values())
        rows.append({'seed':seed,'exit_code':code,'passed':passed,'fmax':fmax,
                     'utilization':value['utilization'],
                     'errors':re.findall(r'^ERROR:.*$',log.read_text(),re.M),
                     'command':list(map(str,command))})
        print('COURSE_PERIPHERAL_ROUTED',seed,passed,fmax,flush=True)
    files = paths + [build/'synthesis.log',*build.glob('seed*.json'),*build.glob('seed*.log')]
    archive = args.records/'physical.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.write(path,path.relative_to(ROOT).as_posix())
    result = {'completed':True,'passed':all(row['passed'] for row in rows),
              'accumulator':record['accumulator'],'runs':rows,'sources':sources,
              'synthesis_command':synthesis,'netlist_sha256':sha(netlist),
              'archive_sha256':sha(archive),
              'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
              'device':'LFE5U-85F','package':'CABGA756','speed_grade':6,'target_mhz':25,
              'boundary':'The generated Chisel course AXI peripheral, including its accumulator and bus control. CPU, scalar FPU and external RAM are excluded. Automatic pins; no board or power measurement.'}
    (args.records/'physical.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__ == '__main__':
    main()
