#!/usr/bin/env python3
"""Attribute target instructions to symbols, with full RTL-output parity."""
import bisect,hashlib,json,os,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    build=ROOT/'build/sparse';out=ROOT/'results/sparse'
    original=ROOT/'tools/rv32fast.c';text=original.read_text()
    text=text.replace('static uint8_t memory[MEM_SIZE];','static uint8_t memory[MEM_SIZE];\nstatic uint64_t pc_hist[MEM_SIZE/4];')
    text=text.replace('insn=getmem(pc,4);','insn=getmem(pc,4);++pc_hist[pc/4];')
    needle='loadelf(argv[1]);int result=execute();'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'\nFILE *pf=fopen("profile_pc.csv","w");if(!pf)return 2;for(unsigned i=0;i<MEM_SIZE/4;++i)if(pc_hist[i])fprintf(pf,"%u,%llu\\n",4*i,(unsigned long long)pc_hist[i]);fclose(pf);')
    generated=build/'rv32_profile.c';generated.write_text(text)
    exe=build/('rv32_profile.exe' if os.name=='nt' else 'rv32_profile')
    command=[os.environ.get('CC','gcc'),'-O3','-std=c11','-DXCAL_ACC_EMULATE=1','-I'+str(ROOT/'include'),'-I'+str(ROOT/'tools'),str(generated),str(ROOT/'src/xc_acc.c'),str(ROOT/'src/xcal_ref.c'),'-o',str(exe)]
    subprocess.run(command,check=True)
    elf=build/'1138_bus_ic0_native.elf'
    with (build/'profile_solution.bin').open('wb') as f:
        subprocess.run([str(exe),str(elf),'--json',str(build/'profile_execution.json')],cwd=build,stdout=f,check=True)
    assert (build/'profile_solution.bin').read_bytes()==(build/'target_solution.bin').read_bytes()
    meta=json.loads((build/'profile_execution.json').read_text())
    rtl=json.loads((out/'target_execution.json').read_text())
    assert meta['retired_instructions']==rtl['retired_instructions']
    nm=os.environ.get('RISCV_NM','riscv64-unknown-elf-nm')
    symbols=[]
    for line in subprocess.check_output([nm,'-n','-S','--defined-only',str(elf)],text=True).splitlines():
        m=re.match(r'([0-9a-f]+)\s+([0-9a-f]+)\s+[Tt]\s+(\S+)',line)
        if m:symbols.append((int(m[1],16),int(m[2],16),m[3]))
    symbols.sort();addresses=[s[0] for s in symbols];counts={};total=0
    for line in (build/'profile_pc.csv').read_text().splitlines():
        pc,count=map(int,line.split(','));total+=count;i=bisect.bisect_right(addresses,pc)-1
        name=symbols[i][2] if i>=0 and pc<symbols[i][0]+symbols[i][1] else '<assembly/unknown>'
        counts[name]=counts.get(name,0)+count
    assert total==meta['executed_instructions_including_ecall']
    rows=[{'symbol':s,'instructions':c,'fraction':c/total} for s,c in sorted(counts.items(),key=lambda x:-x[1])]
    result={'passed':True,'elf_sha256':hashlib.sha256(elf.read_bytes()).hexdigest(),'full_solution_bit_match':True,
            'instructions_including_ecall':total,'retired_instructions':meta['retired_instructions'],'functions':rows,
            'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['tools/profile_sparse.py','tools/rv32fast.c','src/xc_acc.c']},
            'generated_source_sha256':hashlib.sha256(generated.read_bytes()).hexdigest(),'build_command':command,
            'boundary':'Instruction attribution, not cycle attribution. Emulator output and architectural instret are checked against the clocked RTL run.'}
    (out/'instruction_profile.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(rows[:15]))


if __name__=='__main__':main()
