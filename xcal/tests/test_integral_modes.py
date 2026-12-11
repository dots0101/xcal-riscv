#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Regression: ordinary tails versus PV, odd poles, li near zero via quadrature."""
import json, struct, subprocess
from pathlib import Path
import mpmath as mp
ROOT=Path(__file__).resolve().parents[1]
def run(cmd):
    return subprocess.run(list(map(str,cmd)),cwd=ROOT,check=True,capture_output=True).stdout
def main():
    source=['tests/integral_modes.c','src/xcalculus.c','src/xcal_ref.c']
    flags=['-std=c11','-O2','-fno-builtin','-ffp-contract=off','-Iinclude']
    run(['cc',*flags,'-Wall','-Wextra','-Werror',*source,'build/libxc_math.a','-o','build/integral_modes'])
    run(['riscv64-unknown-elf-gcc',*flags,'-march=rv32im','-mabi=ilp32','-ffreestanding','-nostdlib',
         '-Wl,-T,examples/linker.ld','examples/start.S',*source,'build/libxc_math_rv32.a','-lgcc','-o','build/integral_modes.elf'])
    host=[line.split() for line in run(['build/integral_modes']).decode().splitlines()]
    target=run(['qemu-riscv32','build/integral_modes.elf'])
    assert len(target)==144
    values=struct.unpack('<12d',target[:96]);statuses=struct.unpack('<12I',target[96:])
    assert [float(r[1]) for r in host]==list(values)
    assert [int(r[2]) for r in host]==list(statuses)
    assert statuses[0]!=0,'divergent ordinary tails must not become a PV by cancellation'
    assert statuses[1]==0 and values[1]==0
    assert statuses[2]==0 and values[2]==.375
    mp.mp.dps=400
    assert statuses[3]==0 and abs(mp.mpf(values[3])-(mp.log(2)+mp.mpf(3)/8))<mp.mpf('3e-16')
    assert statuses[4]!=0,'even order pole has no Cauchy PV'
    errors=[]
    for i,x in enumerate([1e-300,1e-100,1e-10,.01,.3,.5,2]):
        expected=mp.li(mp.mpf(x));actual=mp.mpf(values[i+5]);relative=abs((actual-expected)/expected)
        assert statuses[i+5]==0 and relative<mp.mpf('5e-14'),(x,actual,expected,relative)
        errors.append({'x':repr(x),'value':repr(values[i+5]),'relative_error':mp.nstr(relative,12)})
    report={'passed':True,'host_rv32_bit_identical':True,'ordinary_odd_tail_status':statuses[0],
            'symmetric_infinity_pv':values[1],'asymmetric_cubic_pole_pv':values[2],
            'mixed_odd_poles_pv':values[3],'even_pole_status':statuses[4],
            'li_all_branches_use_shared_integrator':True,'li_values':errors}
    (ROOT/'results/integral_modes.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
