#!/usr/bin/env python3
"""Build/run the external 1138_bus problem on the clocked RV32IM XACC core."""
import hashlib, json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def main():
    build = ROOT/'build/sparse'; build.mkdir(parents=True, exist_ok=True)
    out = ROOT/'results/sparse'; out.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(ROOT/'tools/prepare_sparse.py'),
                    str(ROOT/'build/datasets/1138_bus.tar.gz'), '--name', '1138_bus',
                    '--output', str(build/'1138_bus.xcsr'), '--header', str(build/'sparse_data.h')], check=True)
    cc = os.environ.get('RISCV_CC', 'riscv64-unknown-elf-gcc')
    math_archive = Path(os.environ.get('XCAL_RV_MATH', str(ROOT/'build/libxc_math_rv32.a'))).resolve()
    elf = build/'1138_bus_ic0_native.elf'
    sources = ['examples/start.S', 'examples/sparse_target.c', 'src/xc_sparse.c', 'src/xc_acc.c', 'src/xc_memory.c']
    command = [cc, '-std=c11', '-O3', '-march=rv32im', '-mabi=ilp32', '-ffreestanding', '-fno-builtin',
               '-fno-stack-protector', '-ffunction-sections', '-fdata-sections', '-ffp-contract=off',
               '-Iinclude', '-I'+str(build), '-nostdlib', '-Wl,--gc-sections', '-T', 'examples/linker.ld',
               '-DXCAL_DOT_NATIVE=1', *sources, str(math_archive), '-lgcc', '-o', str(elf)]
    provenance = sources + ['include/xc_sparse.h', 'include/xc_acc.h', 'include/xc_vector.h',
                           'include/target_io.h', 'rtl/xc_acc_unit.sv', 'rtl/rv32_xcal_core.sv',
                           'tools/run_sparse_target.py', 'tools/prepare_sparse.py']
    hashes = {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in provenance}
    subprocess.run(command, cwd=ROOT, check=True)
    receipt = {'command': command, 'sources': hashes,
               'compiler': subprocess.check_output([cc, '--version'], text=True).splitlines()[0],
               'elf_sha256': hashlib.sha256(elf.read_bytes()).hexdigest(),
               'math_archive_sha256': hashlib.sha256(math_archive.read_bytes()).hexdigest(),
               'input': json.loads((build/'1138_bus.json').read_text())}
    (out/'target_build.json').write_text(json.dumps(receipt, indent=2)+'\n')
    run = [sys.executable, str(ROOT/'tools/test_core.py'), str(elf), '--simulator', 'verilator',
           '--enable-xacc', '--max-cycles', '20000000000', '--timeout', '2400',
           '--json', str(out/'target_execution.json'), '--stdout-out', str(build/'target_solution.bin')]
    with (build/'target_run.log').open('w') as log:
        subprocess.run(run, cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT)
    assert hashes == {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in provenance}
    j = json.loads((out/'target_execution.json').read_text())
    print(json.dumps({k:j[k] for k in ['passed', 'cycles', 'retired_instructions', 'simulation_host_seconds', 'stdout_size_bytes']}))


if __name__ == '__main__':
    main()
