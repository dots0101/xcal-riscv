#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import json,os,subprocess,sys,tempfile
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'tools'))
from rv32emu import RV32
def main():
    subprocess.run(['cc','-std=c11','-O3','-Wall','-Wextra','-Werror','-Iinclude','tools/rv32fast.c','src/xcal_ref.c','-o','build/rv32fast.new'],cwd=R,check=True)
    os.replace(R/'build/rv32fast.new',R/'build/rv32fast')
    reports=[]
    for elf in sorted((R/'build/bench').glob('*.elf')):
        vm=RV32();vm.load_elf(elf);vm.run();reference=vm.report()
        addr=vm.symbols['results'];addr=addr['value'] if isinstance(addr,dict) else addr
        expected=bytes(vm.memory[addr:addr+32]);out=R/'build/fast-report.json'
        p=subprocess.run([str(R/'build/rv32fast'),str(elf),'--json',str(out)],check=True,capture_output=True)
        r=json.loads(out.read_text());assert p.stdout==expected,elf
        assert r['retired_instructions']==reference['retired_instructions'],(elf,r,reference)
        assert r['custom_count']==reference['custom_count'],elf
        reports.append({'elf':elf.name,'retired':r['retired_instructions'],'custom':r['custom_count']})
    demo=R/'build/numeric_demo_rv32.elf'
    p=subprocess.run([str(R/'build/rv32fast'),str(demo),'--json',str(R/'build/fast-numeric.json')],check=True,capture_output=True)
    q=subprocess.run(['qemu-riscv32',str(demo)],check=True,capture_output=True)
    assert p.stdout==q.stdout
    # A read-only CSR cannot be written even when a non-x0 source holds zero.
    source=R/'build/fast_csr.S';elf=R/'build/fast_csr.elf'
    word=(0xc02<<20)|(5<<15)|(2<<12)|(10<<7)|0x73
    source.write_text('.section .text\n.globl _start\n_start:\nli t0,0\n.word '+hex(word)+'\nli a7,93\necall\n')
    subprocess.run(['riscv64-unknown-elf-gcc','-march=rv32im','-mabi=ilp32','-nostdlib',
        '-Wl,-Ttext=0x10000','-Wl,-e,_start',str(source),'-o',str(elf)],check=True,capture_output=True)
    rejected=subprocess.run([str(R/'build/rv32fast'),str(elf)],capture_output=True)
    assert rejected.returncode==2 and b'unsupported CSR write' in rejected.stderr
    result={'kernel_elfs':reports,'full_numeric_qemu_bit_identical':True,
            'readonly_csr_nonzero_register_encoding_rejected':True,'all_passed':True}
    (R/'results/fast_interpreter.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
