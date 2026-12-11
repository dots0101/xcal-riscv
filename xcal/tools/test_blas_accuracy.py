#!/usr/bin/env python3
"""Run unmodified 2026 BLAS input families through the public Xcal GEMM API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

from check_blas_accuracy import audit_data, BACKENDS
from ecosystem_isa import check_isa

ROOT = Path(__file__).resolve().parents[1]
PIN = '92cc7c553e4b67f695b013e074feb5b19749ae14'
BUILD = ROOT/'build/review/blas'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(command, log, cwd=ROOT):
    result = subprocess.run(list(map(str,command)),cwd=cwd,capture_output=True)
    log.write_bytes(result.stdout+result.stderr)
    if result.returncode:
        raise RuntimeError(str(command)+'\n'+log.read_text(errors='replace')[-3000:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream',type=Path,required=True,help='Clean pinned grading-the-BLAS checkout')
    parser.add_argument('--runner',type=Path,required=True,help='Previously built official rv32emu/RTL runner')
    parser.add_argument('--course-records',type=Path,required=True,help='Matching directory containing build.json')
    parser.add_argument('--records',type=Path,default=ROOT/'results/replay/blas_accuracy')
    args = parser.parse_args()
    BUILD.mkdir(parents=True,exist_ok=True)
    args.records.mkdir(parents=True,exist_ok=True)
    upstream = args.upstream.resolve()
    runner = args.runner.resolve()
    course = json.loads((args.course_records/'build.json').read_text())
    assert course['isa']=='rv32im' and course['executable_sha256']==sha(runner)
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=upstream,text=True).strip()==PIN
    assert not subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=upstream,text=True).strip()
    suffix = '.exe' if os.name=='nt' else ''
    compiler = os.environ.get('CXX','g++')
    generator = BUILD/('inputs'+suffix)
    generator_command = [compiler,'-std=c++17','-O2','-I'+str(upstream/'include'),
               ROOT/'tools/blas_accuracy_inputs.cpp','-o',generator]
    run(generator_command,BUILD/'generator-build.log')
    corpus = BUILD/'inputs.bin'
    run([generator,corpus],BUILD/'generator.log')
    print('PUBLISHED_BLAS_INPUTS_READY',corpus.stat().st_size,flush=True)
    cc = os.environ.get('CC','gcc')
    riscv = os.environ.get('RISCV_CC','riscv-none-elf-gcc')
    programs, libraries = {}, []
    for backend in ('host','software','mmio'):
        library = BUILD/('library-'+backend)
        config = ['cmake','-S',ROOT,'-B',library,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release']
        if backend=='host':
            config += ['-DCMAKE_C_COMPILER='+cc]
        else:
            config += ['-DCMAKE_TOOLCHAIN_FILE='+str(ROOT/'cmake/rv32.cmake'),
                       '-DXCAL_BACKEND='+backend,'-DXCAL_RISCV_ARCH=rv32im']
        run(config,BUILD/(backend+'-configure.log'))
        run(['cmake','--build',library,'--parallel','4'],BUILD/(backend+'-library.log'))
        libraries.append(library/'libxcal.a')
        executable = BUILD/(backend+(suffix if backend=='host' else '.elf'))
        flags = ['-std=c11','-O3','-ffp-contract=off','-fno-fast-math','-Wall','-Wextra','-Werror','-Iinclude']
        if backend=='host':
            build = [cc,*flags,'tests/blas_accuracy_client.c',library/'libxcal.a','-lm','-o',executable]
        else:
            build = [riscv,*flags,'-march=rv32im','-mabi=ilp32','-nostartfiles','-Wl,--gc-sections',
                     '-T','integrations/rv32emu/linker.ld','integrations/rv32emu/start.S',
                     'integrations/rv32emu/syscalls.c','tests/blas_accuracy_client.c',
                     library/'libxcal.a','-lm','-o',executable]
        run(build,BUILD/(backend+'-build.log'))
        if backend!='host':check_isa(executable,'rv32im',riscv)
        programs[backend] = {'path':executable,'command':list(map(str,build))}
    plain = BUILD/('plain_host'+suffix)
    plain_command = [cc,'-std=c11','-O3','-ffp-contract=off','-fno-fast-math','-Iinclude',
                     '-DXCAL_ACCURACY_PLAIN','tests/blas_accuracy_client.c','-lm','-o',plain]
    run(plain_command,BUILD/'plain_host-build.log')
    programs['plain_host'] = {'path':plain,'command':list(map(str,plain_command))}
    executions = []
    for backend in BACKENDS:
        executable = programs[backend]['path']
        output = BUILD/(backend+'.bin')
        command = ([runner] if backend in ('software','mmio') else [])+[executable,corpus,output]
        start = time.monotonic()
        run(command,BUILD/(backend+'.log'))
        row = {'backend':backend,'command':list(map(str,command)),
               'build_command':programs[backend]['command'],'elf_or_executable_sha256':sha(executable),
               'output_sha256':sha(output),'host_seconds':time.monotonic()-start}
        if backend in ('software','mmio'):
            log=(BUILD/(backend+'.log')).read_bytes()
            bus=re.search(rb'XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)',log)
            inst=re.search(rb'XCAL_RV32 exit=0 instructions=(\d+)',log)
            assert bus and inst
            clocks,reads,writes=map(int,bus.groups())
            assert (reads>0 and writes>0) if backend=='mmio' else reads==writes==0
            row.update(instructions=int(inst[1]),device_clocks=clocks,reads=reads,writes=writes)
        executions.append(row)
        print('BLAS_API_EXECUTED',backend,round(row['host_seconds'],2),flush=True)
    accuracy=audit_data(corpus.read_bytes(),{name:(BUILD/(name+'.bin')).read_bytes() for name in BACKENDS})
    # The externally supplied generator has no redistribution license in its
    # pinned checkout. Preserve its hash and build recipe, not its binary.
    paths=[corpus,*libraries,*[v['path'] for v in programs.values()]]
    paths += list(BUILD.glob('*.bin'))+list(BUILD.glob('*.log'))
    source_files=[ROOT/p for p in ('tools/test_blas_accuracy.py','tools/check_blas_accuracy.py',
        'tools/blas_accuracy_inputs.cpp','tests/blas_accuracy_client.c','tools/ecosystem_isa.py',
        'CMakeLists.txt','cmake/rv32.cmake','integrations/rv32emu/start.S',
        'integrations/rv32emu/syscalls.c','integrations/rv32emu/linker.ld')]
    source_files += list((ROOT/'include').glob('*.h'))
    source_files += [p for p in (ROOT/'src').iterdir() if p.suffix in ('.c','.S')]
    source_files += [p for p in (ROOT/'vendor/musl-1.2.5').rglob('*') if p.is_file()]
    paths = sorted(set(paths+source_files))
    archive=args.records/'blas_accuracy.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for p in paths:z.write(p,p.relative_to(ROOT).as_posix())
    result={'passed':True,'accuracy':accuracy,'executions':executions,
        'isa':'rv32im','accumulator':course['accumulator'],'runner_sha256':sha(runner),
        'upstream':{'repository':'https://github.com/Reference-LAPACK/grading-the-BLAS','commit':PIN,
                    'files':{name:sha(upstream/name) for name in
                             ('include/init_matrices.hpp','include/utils.hpp','src/test4.cpp','config_files/common.mk')}},
        'generator_command':list(map(str,generator_command)), 'generator_executable_sha256':sha(generator),
        'generator_compiler':subprocess.check_output([compiler,'--version'],text=True),
        'sources':{p.relative_to(ROOT).as_posix():sha(p) for p in source_files},
        'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},'archive_sha256':sha(archive),
        'scope':'Accuracy of public xc_gemm on all four published input families, dimensions 32 and 64, all six original scales 0..500, and ten inner permutations. Not the full upstream size grid or a vendor-wide grade. Ordinary FMA is a host accuracy control, not a RISC-V speed comparison. Upstream generators are unchanged; no upstream generator source or binary is redistributed. Every target matrix product executes on RISC-V or actual RTL.'}
    (args.records/'blas_accuracy.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PUBLISHED_BLAS_ACCURACY_PASS',accuracy['cases'],accuracy['values_per_backend'],
          accuracy['plain_different_values'],accuracy['plain_changed_permutations'],flush=True)


if __name__=='__main__':main()
