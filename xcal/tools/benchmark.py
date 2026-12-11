#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare real retired instruction counts; preserve defined model labels."""
import argparse,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from rv32emu import RV32
NAMES=['mac','scaled_difference','trapezoid','sqrt_restoring','sqrt_newton',
       'polynomial_and_derivative','sampled_integral','screenshot_ftc','unsigned_limb_mac']
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--no-qemu',action='store_true');args=ap.parse_args()
    records=[]
    for kind,name in enumerate(NAMES):
        pair={}
        for mode in ('baseline','custom'):
            path=ROOT/'build'/'bench'/f'{kind}_{mode}.elf'
            vm=RV32();vm.load_elf(path);vm.run(max_steps=20000000);r=vm.report()
            if r['exit_code']!=0:raise AssertionError(r)
            # Memory comparisons do not depend on syscall-output formatting.
            sym=vm.symbols['results']
            # Symbol representations are intentionally obtained from the loader.
            addr=sym['value'] if isinstance(sym,dict) else sym
            data=bytes(vm.memory[addr:addr+32])
            if mode=='baseline' and not args.no_qemu:
                q=subprocess.run(['qemu-riscv32',str(path)],capture_output=True,check=True)
                assert q.stdout==data,(name,'QEMU/model mismatch')
            pair[mode]={'report':r,'data_hex':data.hex(),'elf_bytes':path.stat().st_size}
        assert pair['baseline']['data_hex']==pair['custom']['data_hex'],name
        b=pair['baseline']['report']['retired_instructions'];c=pair['custom']['report']['retired_instructions']
        record={'name':name,'kind':kind,'bit_identical':True,'baseline_retired':b,'custom_retired':c,
                'retired_ratio':b/c,'instruction_reduction_percent':100*(1-c/b),'runs':pair}
        records.append(record);print(f'{name}: {b} -> {c} retired ({b/c:.3f}x ratio)')
    out={'metric':'actual RV32 interpreter retired instructions from assembled ELF',
         'model_cycles_are_not_physical_time':True,'benchmarks':records}
    (ROOT/'results'/'benchmarks.json').write_text(json.dumps(out,indent=2)+'\n')
if __name__=='__main__':main()
