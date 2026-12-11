#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproduce the work saved by retaining rounded intermediate Newton iterates."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
V=ROOT/'vendor/libbf-2025-06-03'

def run(command):
    p=subprocess.run([str(x) for x in command],capture_output=True,text=True,check=True)
    return p.stdout

def main():
    directory=ROOT/'build/mp-newton-ablation';directory.mkdir(exist_ok=True)
    source=(ROOT/'src/xc_mp.c').read_text()
    before='if(bf_cmp(t+6,t)!=0&&(bf_cmp(t+6,t+1)<=0||bf_cmp(t+6,t+2)>=0))'
    after='if(bf_cmp(t+6,t+1)<=0||bf_cmp(t+6,t+2)>=0)'
    assert source.count(before)==1
    baseline=directory/'xc_mp_baseline.c';baseline.write_text(source.replace(before,after))
    flags=['-std=c11','-O2','-ffunction-sections','-fdata-sections','-fno-builtin','-ffp-contract=off','-U__SIZEOF_INT128__','-I'+str(ROOT/'include'),'-I'+str(V)]
    obj=directory/'xc_mp_baseline.o';exe=directory/'mp_demo_baseline'
    run(['cc',*flags,'-c',baseline,'-o',obj])
    run(['cc',*flags,'-DXC_MP_BITS=512',ROOT/'examples/mp_demo.c',obj,ROOT/'build/libxc_mp.a','-Wl,--gc-sections','-o',exe])
    old=json.loads(run([exe]));new=json.loads(run([ROOT/'build/mp-host/mp_demo_512']))
    fields=('precision_bits','li_root','li_residual','gaussian_integral','euler_gamma','status')
    identical=all(old[name]==new[name] for name in fields)
    report={
        'passed':identical and old['li_integrand_evaluations']>new['li_integrand_evaluations'],
        'method':'Same final generic solver, node cache, arithmetic, and precision schedule. Baseline bisects when a rounded intermediate Newton candidate equals the current bracket endpoint; optimized solver retains the iterate and advances precision.',
        'metric':'Algorithmic callback evaluations; this file does not infer physical hardware timing.',
        'source_sha256':hashlib.sha256((ROOT/'src/xc_mp.c').read_bytes()).hexdigest(),
        'baseline_generated_source_sha256':hashlib.sha256(baseline.read_bytes()).hexdigest(),
        'baseline':old,'optimized':new,'numerical_outputs_identical':identical,
        'li_callback_reduction_percent':100*(old['li_integrand_evaluations']-new['li_integrand_evaluations'])/old['li_integrand_evaluations'],
    }
    (ROOT/'results/mp_newton_ablation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'passed':report['passed'],'baseline_calls':old['li_integrand_evaluations'],'optimized_calls':new['li_integrand_evaluations'],'reduction_percent':report['li_callback_reduction_percent']}))
    if not report['passed']:raise SystemExit(1)

if __name__=='__main__':main()
