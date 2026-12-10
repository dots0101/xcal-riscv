#!/usr/bin/env python3
"""All eight calculus/matrix applications on matched scalar-FPU cores."""
import json,os,subprocess
from pathlib import Path
from optimized_common import ROOT,run_core,sha

def main():
    builds=json.loads((ROOT/'results/refine/build.json').read_text())['builds']
    old=json.loads((ROOT/'results/refine/applications_core_verilator.json').read_text())['runs']
    reference={r['case']:r['output_sha256'] for r in old if r['mode']=='software'}
    directory=ROOT/'build/optimized/suite';directory.mkdir(parents=True,exist_ok=True)
    archive=Path(os.environ.get('XCAL_RV_MATH',str(ROOT/'build/refine/libxc_math_rv32_current.a'))).resolve()
    reports=[]
    paths=['examples/refine_bench.c','src/xc_vector.c','src/xc_acc.c','src/xcalculus.c','src/xcal_ref.c',
       'src/xc_memory.c','src/xc_fp_runtime.S','tools/fma_adapter.c','tools/benchmark_signfill_suite.py']
    hashes={p:sha(ROOT/p) for p in paths}
    for case in range(8):
        for mode,backend in [('signfill','native')]:
            recipe=next(r for r in builds if r['case']==case and r['mode']==backend)
            cmd=recipe['command'].copy();cmd[0]=os.environ.get('RISCV_CC',cmd[0])
            elf=directory/f'app{case}_{mode}.elf';binary=elf.with_suffix('.bin')
            cmd[cmd.index('-o')+1]=str(elf);cmd[cmd.index('build/libxc_math_rv32.a')]=str(archive)
            cmd.insert(cmd.index('-lgcc'),'src/xc_fp_runtime.S')
            subprocess.run(cmd,cwd=ROOT,check=True)
            row=run_core(mode,elf,binary,limit=500000000,timeout=600)
            assert row['stdout_sha256']==reference[case],(case,mode,'original software output differs')
            row.update({'case':case,'backend':backend,'full_output_bit_match':True,'build_command':cmd})
            reports.append(row);print('SUITE_PASS',case,mode,row['cycles'],flush=True)
    assert hashes=={p:sha(ROOT/p) for p in paths}
    result={'passed':True,'runs':reports,'sources':hashes,'math_archive_sha256':sha(archive),
      'boundary':'All output bytes match the existing independently checked software-exact application run. Small general-calculus cases complement the external sparse engineering application.'}
    (ROOT/'results/optimized/signfill_application_suite.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
