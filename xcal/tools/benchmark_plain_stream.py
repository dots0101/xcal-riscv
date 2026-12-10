#!/usr/bin/env python3
"""Remove the gather adapter from the ordinary-FMA baseline, same solver."""
import json,os,subprocess
from pathlib import Path
from optimized_common import ROOT,run_core,sha

def main():
    build=ROOT/'build/optimized/applications';out=ROOT/'results/optimized'
    original=(ROOT/'src/xc_sparse.c').read_text()
    start=original.index('typedef struct { xc_acc software; } reduction;')
    end=original.index('static int finite(double v)')
    adapter='''#include "xc_fma.h"
typedef struct {unsigned unused;} reduction;
static void begin(reduction *r){(void)r;xc_fma_clear();}
static void product(reduction *r,double a,double b){(void)r;xc_fma_product(xc_double_bits(a),xc_double_bits(b));}
static double finish(reduction *r){(void)r;return xc_bits_double(xc_fma_read());}
'''
    generated=build/'xc_sparse_plain_stream.c';generated.write_text(original[:start]+adapter+original[end:])
    baseline=json.loads((out/'1138_bus_plain_fma.json').read_text());cmd=baseline['build_command'].copy()
    cmd[0]=os.environ.get('RISCV_CC',cmd[0]);elf=build/'1138_bus_plain_stream.elf';binary=elf.with_suffix('.bin')
    cmd[cmd.index('-o')+1]=str(elf)
    found=[i for i,p in enumerate(cmd) if str(p).replace('\\','/').endswith('/xc_sparse_fma.c')];assert len(found)==1
    cmd[found[0]]=str(generated)
    subprocess.run(cmd,cwd=ROOT,check=True)
    row=run_core('fpu',elf,binary)
    assert binary.read_bytes()==(build/'1138_bus_plain_fma.bin').read_bytes()
    row.update({k:baseline[k] for k in ['iterations','relative_true_residual_exact','complete_solution_values','numerical_contract']})
    row.update({'full_output_matches_gather_FMA':True,'build_command':cmd,
       'generated_source_sha256':sha(generated),'sources':{p:sha(ROOT/p) for p in
        ['src/xc_sparse.c','src/xc_acc.c','src/xc_fp_runtime.S','tools/fma_adapter.c','tools/benchmark_plain_stream.py']},
       'optimization':'Feed each sparse product directly to FMA, removing temporary gather arrays; unchanged solver, preconditioner, arithmetic order and complete output.'})
    (out/'1138_bus_plain_stream.json').write_text(json.dumps(row,indent=2)+'\n')
    print('STREAM_FMA_PASS',row['cycles'],row['iterations'],flush=True)
if __name__=='__main__':main()
