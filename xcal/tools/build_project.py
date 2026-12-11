#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build actual RV32IM ELF programs and the native numerical demonstration."""
import argparse,json,os,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run(args):
    p=subprocess.run(list(map(str,args)),cwd=ROOT,text=True,capture_output=True)
    if p.returncode: raise RuntimeError(' '.join(map(str,args))+'\n'+p.stdout+p.stderr)
    return p.stdout
def main():
    p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=128);args=p.parse_args()
    build=ROOT/'build';(build/'bench').mkdir(parents=True,exist_ok=True)
    cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
    if not shutil.which(cc):raise SystemExit('RISC-V cross compiler must be on PATH')
    base=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin',
          '-fno-stack-protector','-ffunction-sections','-fdata-sections','-ffp-contract=off',
          '-Iinclude','-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld','examples/start.S']
    info={'compiler':run([cc,'--version']).splitlines()[0],'bench_count':args.count,'targets':[]}
    for kind in range(9):
        for mode in ('baseline','custom'):
            path=build/'bench'/f'{kind}_{mode}.elf'
            run([*base,'-flto',f'-DBENCH_KIND={kind}',f'-DBENCH_COUNT={args.count}',
                 f'-DXCAL_NATIVE={int(mode=="custom")}','examples/kernel_bench.c','src/xcal_ref.c','-lgcc','-o',path])
            dump=run(['riscv64-unknown-elf-objdump','-dr',path])
            path.with_suffix('.dis').write_text(dump)
            info['targets'].append({'file':str(path.relative_to(ROOT)),'bytes':path.stat().st_size})
    run(['cc','-std=c11','-O3','-Wall','-Wextra','-Werror','-ffp-contract=off','-Iinclude',
         'examples/numeric_demo.c','src/xcalculus.c','src/xcal_ref.c','build/libxc_math.a','-o','build/numeric_demo'])
    run([*base,'-DXCAL_TARGET=1','examples/numeric_demo.c','src/xcalculus.c','src/xcal_ref.c',
         'build/libxc_math_rv32.a','-lgcc','-o','build/numeric_demo_rv32.elf'])
    (build/'build_project.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps(info))
if __name__=='__main__':main()
