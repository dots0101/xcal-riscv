#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Load a real ELF32 image into the clocked synthesizable RV32IM/Xcal CPU."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def elf_to_hex(elf,out):
    data=elf.read_bytes()
    if data[:7]!=b'\x7fELF\x01\x01\x01':raise ValueError('Require little-endian ELF32')
    h=struct.unpack_from('<16sHHIIIIIHHHHHH',data)
    if h[2]!=243:raise ValueError('Not a RISC-V ELF')
    if h[4]!=0x10000:raise ValueError(f'Entry {h[4]:#x} differs from reset PC 0x10000')
    words={}
    for i in range(h[10]):
        kind,offset,vaddr,paddr,filesz,memsz,flags,align=struct.unpack_from('<IIIIIIII',data,h[5]+i*h[9])
        if kind!=1:continue
        if filesz>memsz or vaddr+memsz>16*1024*1024 or offset+filesz>len(data):raise ValueError('Invalid/out-of-memory ELF segment')
        for j,b in enumerate(data[offset:offset+filesz]):
            address=vaddr+j;idx=address>>2
            shift=(address&3)*8
            words[idx]=(words.get(idx,0)&~(255<<shift))|(b<<shift)
    with out.open('w') as f:
        last=-2
        for address,value in sorted(words.items()):
            if address!=last+1:f.write(f'@{address:08x}\n')
            f.write(f'{value:08x}\n');last=address
    return {'elf_sha256':hashlib.sha256(data).hexdigest(),'loaded_words':len(words),'entry':h[4]}

def compile_core(enabled=True):
    executable=ROOT/'build'/('core.vvp' if enabled else 'core_disabled.vvp')
    executable.parent.mkdir(exist_ok=True)
    subprocess.run(['iverilog','-g2012','-s','tb_core','-P',f'tb_core.ENABLE_XCAL={int(enabled)}','-o',str(executable),str(ROOT/'rtl/xcal_unit.sv'),str(ROOT/'rtl/rv32_xcal_core.sv'),str(ROOT/'tests/tb_core.sv')],check=True,cwd=ROOT)
    return executable

def benchmark_suite():
    import sys
    from concurrent.futures import ThreadPoolExecutor, as_completed
    compile_core()
    files=sorted((ROOT/'build/bench').glob('*.elf'))
    if not files:raise RuntimeError('Build benchmark ELFs first: python3 tools/build_project.py')
    (ROOT/'results/core').mkdir(exist_ok=True);(ROOT/'build/core').mkdir(exist_ok=True)
    def run(elf):
        out=ROOT/'results/core'/(elf.stem+'.json')
        proc=subprocess.run([sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--json',str(out),'--stdout-out',str(ROOT/'build/core'/(elf.stem+'.bin')),'--max-cycles','20000000','--no-compile'],capture_output=True,text=True)
        if proc.returncode:raise RuntimeError(elf.name+' '+proc.stdout+proc.stderr)
        return json.loads(out.read_text())
    rows=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in as_completed([pool.submit(run,p) for p in files]):
            value=future.result();rows.append(value)
            print('PASS core benchmark',value['elf'],value['cycles'],value['retired_instructions'],flush=True)
    rows.sort(key=lambda x:x['elf'])
    (ROOT/'results/core_benchmarks_raw.json').write_text(json.dumps(rows,indent=2)+'\n')
    pairs=[]
    for kind in sorted({x['elf'].split('_')[0] for x in rows},key=int):
        b=next(x for x in rows if x['elf']==kind+'_baseline.elf')
        c=next(x for x in rows if x['elf']==kind+'_custom.elf')
        if b['stdout_hex']!=c['stdout_hex']:raise AssertionError('Different results for benchmark '+kind)
        pairs.append({'kind':int(kind),'baseline_cycles':b['cycles'],'custom_cycles':c['cycles'],'cycle_speedup':b['cycles']/c['cycles'],'baseline_instret':b['retired_instructions'],'custom_instret':c['retired_instructions'],'outputs_equal':True,'output_hex':b['stdout_hex']})
    result={'passed':True,'measurement':'Actual clocked synthesizable RV32IM/Xcal RTL',
            'memory_wait_cycles':0,'memory_model':'Single unified 32-bit port; each asserted request completes in its current FETCH or MEMORY cycle, zero inserted wait cycles',
            'ecall_accounting':'ECALL traps do not increment instret; two execution-environment calls per benchmark',
            'source_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'rtl/xcal_unit.sv',ROOT/'rtl/rv32_xcal_core.sv',ROOT/'tests/tb_core.sv')},
            'benchmarks':pairs}
    (ROOT/'results/core_benchmarks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('ALL CORE BENCHMARKS PASSED',len(rows),flush=True)

def synthesize_core():
    from collections import Counter
    result={}
    for enabled in (0,1):
        label='xcal' if enabled else 'base'
        command=f'read_verilog -sv rtl/xcal_unit.sv rtl/rv32_xcal_core.sv; chparam -set ENABLE_XCAL {enabled} rv32_xcal_core; hierarchy -check -top rv32_xcal_core; proc; opt; memory; opt; flatten; opt; check; write_json build/core_{label}_coarse.json; synth -top rv32_xcal_core; check; stat; write_json build/core_{label}_synth.json'
        with (ROOT/f'results/core_synthesis_{label}.log').open('w') as log:
            subprocess.run(['yosys','-Q','-T','-p',command],stdout=log,stderr=subprocess.STDOUT,check=True,cwd=ROOT)
        coarse=json.loads((ROOT/f'build/core_{label}_coarse.json').read_text())['modules']['rv32_xcal_core']
        multipliers=[];forbidden=[]
        for cell in coarse['cells'].values():
            if cell['type']=='$mul':multipliers.append({k:int(cell['parameters'][k],2) for k in ('A_WIDTH','B_WIDTH','Y_WIDTH')})
            if cell['type'] in ('$div','$mod','$divfloor','$modfloor','$pow'):forbidden.append(cell['type'])
        if forbidden:raise AssertionError('Behavioral arithmetic primitive in core: '+repr(forbidden))
        module=json.loads((ROOT/f'build/core_{label}_synth.json').read_text())['modules']['rv32_xcal_core']
        cells=Counter(c['type'] for c in module['cells'].values())
        metadata_cells=cells.get('$scopeinfo',0)
        result[label]={'generic_cells':sum(cells.values()),'raw_yosys_cells':sum(cells.values()),'metadata_cells':metadata_cells,'hardware_cells':sum(cells.values())-metadata_cells,'flip_flops':sum(n for t,n in cells.items() if 'DFF' in t),'cells_by_type':dict(cells),'multipliers':multipliers,'forbidden_arithmetic_primitives':forbidden}
        print('PASS core synthesis',label,result[label]['generic_cells'],multipliers,flush=True)
    result['added_generic_cells']=result['xcal']['generic_cells']-result['base']['generic_cells']
    result['added_hardware_cells']=result['xcal']['hardware_cells']-result['base']['hardware_cells']
    result['cell_count_note']='raw_yosys_cells / generic_cells include $scopeinfo metadata; hardware_cells exclude it'
    result['mapping']='Same Yosys/ABC generic cell mapping for both parameter settings; no physical timing or area library'
    result['yosys_version']=subprocess.check_output(['yosys','-V'],text=True).strip()
    (ROOT/'results/core_synthesis.json').write_text(json.dumps(result,indent=2)+'\n')

def selftest():
    import random, sys
    from test_rtl import reference
    directory=ROOT/'build/core_selftest';directory.mkdir(exist_ok=True)
    reports=ROOT/'results/core_selftest';reports.mkdir(exist_ok=True)
    mask=(1<<32)-1
    def signed(x):return x-(1<<32) if x&(1<<31) else x
    def asm32(x):return f'0x{x&mask:08x}'
    def build(name,body,size=0):
        source='.option norelax\n.section .text\n.globl _start\n_start:\n'+body
        if size:source+='\n.section .bss\n.balign 4\noutput: .space '+str(size)+'\n'
        source+='\n.section .data\n.balign 4\ntest_data: .word 0x80ff7f01\n'
        path=directory/(name+'.S');path.write_text(source)
        elf=directory/(name+'.elf')
        subprocess.run([os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc'),'-march=rv32im','-mabi=ilp32','-mno-relax','-nostdlib','-Wl,--no-relax','-Wl,-Ttext=0x10000','-Wl,-e,_start','-o',str(elf),str(path)],check=True)
        return elf
    def end_output(size):
        return f'li a0,1\nla a1,output\nli a2,{size}\nli a7,64\necall\nli a0,0\nli a7,93\necall\n'
    rows=[]
    def run(elf,name,wait=0,trap=None,disable=False,reset_state=-1):
        report=reports/(name+'.json');output=directory/(name+'.bin')
        cmd=[sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--json',str(report),'--stdout-out',str(output),'--memory-wait',str(wait),'--max-cycles','5000000']
        if trap is not None:cmd+=['--expect-trap',str(trap)]
        if disable:cmd+=['--disable-xcal']
        if reset_state>=0:cmd+=['--reset-state',str(reset_state)]
        proc=subprocess.run(cmd,capture_output=True,text=True)
        if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
        row=json.loads(report.read_text())
        if reset_state>=0 and not row['reset_performed']:raise AssertionError('Requested reset was never exercised')
        rows.append(row);print('PASS core',name,row['cycles'],flush=True)
        return output.read_bytes()
    # Standard integer ISA: full-width signed/unsigned M, overflow, zero
    # divisor, every ALU operation, all branch conditions, and subword memory.
    rng=random.Random(0x52563332)
    values=[0,1,2,0x7fffffff,0x80000000,0x80000001,0xfffffffe,0xffffffff]
    pairs=[(a,b) for a in values for b in values]+[(rng.getrandbits(32),rng.getrandbits(32)) for _ in range(32)]
    expected=[];code=['la s0,output']
    def emit(instruction,value,a=None,b=None):
        if a is not None:code.append('li t0,'+asm32(a))
        if b is not None:code.append('li t1,'+asm32(b))
        code.extend([instruction,'sw t2,0(s0)','addi s0,s0,4']);expected.append(value&mask)
    for a,b in pairs:
        aa,bb=signed(a),signed(b)
        q=(abs(aa)//abs(bb))*(-1 if (aa<0)!=(bb<0) else 1) if bb else -1
        rem=aa-q*bb if bb else aa
        results={'mul':a*b,'mulh':(aa*bb)>>32,'mulhsu':(aa*b)>>32,'mulhu':(a*b)>>32,
                 'div':q,'divu':a//b if b else mask,'rem':rem,'remu':a%b if b else a}
        for mnemonic,value in results.items():emit(mnemonic+' t2,t0,t1',value,a,b)
        for mnemonic,value in {'add':a+b,'sub':a-b,'sll':a<<(b&31),'slt':int(aa<bb),'sltu':int(a<b),
                               'xor':a^b,'srl':a>>(b&31),'sra':aa>>(b&31),'or':a|b,'and':a&b}.items():
            emit(mnemonic+' t2,t0,t1',value,a,b)
    for a in values:
        for imm in (-2048,-1,0,1,2047):
            for mnemonic,value in {'addi':a+imm,'slti':int(signed(a)<imm),'sltiu':int(a<(imm&mask)),
                'xori':a^(imm&mask),'ori':a|(imm&mask),'andi':a&(imm&mask)}.items():
                emit(f'{mnemonic} t2,t0,{imm}',value,a)
        for shift in (0,1,16,31):
            for mnemonic,value in {'slli':a<<shift,'srli':a>>shift,'srai':signed(a)>>shift}.items():
                emit(f'{mnemonic} t2,t0,{shift}',value,a)
    for index,(a,b) in enumerate(pairs):
        for mnemonic,taken in [('beq',a==b),('bne',a!=b),('blt',signed(a)<signed(b)),('bge',signed(a)>=signed(b)),('bltu',a<b),('bgeu',a>=b)]:
            label=f'branch_{index}_{mnemonic}'
            code.extend(['li t0,'+asm32(a),'li t1,'+asm32(b),'li t2,1',f'{mnemonic} t0,t1,{label}','li t2,0',label+':','sw t2,0(s0)','addi s0,s0,4']);expected.append(int(taken))
    code.append('la t0,test_data')
    for op,offset,value in [('lb',0,1),('lb',1,127),('lb',2,-1),('lb',3,-128),('lbu',2,255),('lbu',3,128),('lh',0,0x7f01),('lh',2,0xffff80ff),('lhu',2,0x80ff),('lw',0,0x80ff7f01)]:
        emit(f'{op} t2,{offset}(t0)',value)
    code+=['li t1,0xaa','sb t1,1(t0)'];emit('lw t2,0(t0)',0x80ffaa01)
    code+=['li t1,0xbbcc','sh t1,2(t0)'];emit('lw t2,0(t0)',0xbbccaa01)
    emit('addi x0,x0,123\naddi t2,x0,0',0)
    emit('li t0,7\nli t1,9\nadd t0,t0,t1\nmv t2,t0',16)
    emit('auipc t0,0\njal t1,jal_destination\nli t0,0\njal_destination:\nsub t2,t1,t0',8)
    emit('la t0,jalr_destination\nori t0,t0,1\nauipc t1,0\njalr t2,0(t0)\nli t1,0\njalr_destination:\nsub t2,t2,t1',8)
    # A misaligned conditional target is legal when the branch is not taken.
    code+=['li t0,1','li t1,2','.word 0x00628163','fence']
    code.append(end_output(len(expected)*4))
    elf=build('standard_isa','\n'.join(code),len(expected)*4)
    oracle=b''.join(struct.pack('<I',v) for v in expected)
    qemu_checked=bool(shutil.which('qemu-riscv32'))
    if qemu_checked:
        qemu=subprocess.run(['qemu-riscv32',str(elf)],capture_output=True,check=True).stdout
        if qemu!=oracle:raise AssertionError('Directed ISA oracle disagrees with QEMU')
    for wait in (0,2):
        actual=run(elf,f'standard_wait{wait}',wait)
        if actual!=oracle:raise AssertionError('Clocked core disagrees with independent ISA oracle')
    actual=run(elf,'standard_divider_reset',reset_state=6)
    if actual!=oracle:raise AssertionError('Core divider reset recovery mismatch')
    actual=run(elf,'standard_xcal_disabled',disable=True)
    if actual!=oracle:raise AssertionError('Base-only core disagrees with oracle')
    # Independently computed custom operations plus rd/source aliasing.
    expected=[];code=['la s0,output']
    for fmt in range(4):
        for op in range(6 if fmt==0 else 4):
            for i in range(24):
                a,b,c=[rng.getrandbits(32) for _ in range(3)]
                code+=['li t0,'+asm32(a),'li t1,'+asm32(b),'li t3,'+asm32(c)]
                sources='t0,x0,x0' if op==3 else 't0,t1,t3'
                # Destination alias exercises read-before-write.
                code += [f'.insn r4 0x0b,{op},{fmt},t0,{sources}','sw t0,0(s0)','addi s0,s0,4']
                expected.append(reference(op,fmt,a,b,c))
    code.append(end_output(len(expected)*4))
    elf=build('custom_alias','\n'.join(code),len(expected)*4)
    actual=run(elf,'custom_alias')
    if actual!=b''.join(struct.pack('<I',v) for v in expected):raise AssertionError('Custom alias oracle mismatch')
    actual=run(elf,'custom_inflight_reset',reset_state=7)
    if actual!=b''.join(struct.pack('<I',v) for v in expected):raise AssertionError('In-flight custom reset recovery mismatch')
    run(elf,'custom_disabled_trap',trap=2,disable=True)
    traps=[('illegal','.word 0xffffffff',2),('invalid_r','.word 0x40001033',2),
           ('custom_reserved','.word 0x0000600b',2),('umac_format','.word 0x0200400b',2),
           ('sqrt_sources','.word 0x0010300b',2),
           ('load_misaligned','li t0,0x10001\nlw t1,0(t0)',4),
           ('store_misaligned','li t0,0x10001\nsh t1,0(t0)',6),
           ('jal_misaligned','.word 0x0020006f',0),
           ('jalr_misaligned','li t0,0x10002\njalr x0,0(t0)',0),
           ('load_access','li t0,0x1000000\nlw t1,0(t0)',5),
           ('store_access','li t0,0x1000000\nsw t1,0(t0)',7),
           ('fetch_access','li t0,0x1000000\njalr x0,0(t0)',1),('ebreak','ebreak',3)]
    for name,body,cause in traps:
        elf=build(name,body+'\nli a0,99\nli a7,93\necall\n')
        run(elf,name,trap=cause)
    summary={'passed':True,'qemu_independent_check':qemu_checked,'standard_expected_words':len(oracle)//4,'custom_expected_words':len(expected),
             'independent_reference':'Python arbitrary integer arithmetic; QEMU is an additional check only when qemu_independent_check is true',
             'program_runs':len(rows),'tests':rows}
    (ROOT/'results/core_selftest.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('ALL CORE SELFTESTS PASSED',len(rows),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('elf',type=Path,nargs='?');p.add_argument('--json',type=Path)
    p.add_argument('--selftest',action='store_true')
    p.add_argument('--benchmarks',action='store_true')
    p.add_argument('--synth',action='store_true')
    p.add_argument('--max-cycles',type=int,default=50000000)
    p.add_argument('--timeout',type=float,default=300)
    p.add_argument('--stdout-out',type=Path);p.add_argument('--trace',type=Path)
    p.add_argument('--memory-wait',type=int,default=0)
    p.add_argument('--reset-state',type=int,default=-1)
    p.add_argument('--expected-exit',type=int,default=0)
    p.add_argument('--expect-trap',type=int)
    p.add_argument('--disable-xcal',action='store_true')
    p.add_argument('--enable-xacc',action='store_true')
    p.add_argument('--enable-fma',action='store_true')
    p.add_argument('--umac-only',action='store_true')
    p.add_argument('--simulator',choices=['icarus','verilator'],default='icarus')
    p.add_argument('--no-compile',action='store_true')
    a=p.parse_args()
    if a.selftest or a.benchmarks or a.synth:
        (ROOT/'build').mkdir(exist_ok=True);(ROOT/'results').mkdir(exist_ok=True)
        if a.selftest:selftest()
        if a.benchmarks:benchmark_suite()
        if a.synth:synthesize_core()
        return
    if a.elf is None:p.error('ELF file or --selftest required')
    elf=a.elf.resolve()
    build=ROOT/'build';build.mkdir(exist_ok=True)
    stem=elf.stem+('_no_xcal' if a.disable_xcal else '')
    image=build/f'{stem}_core.hex';output=(a.stdout_out or build/f'{stem}_rtl.bin').resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    meta=elf_to_hex(elf,image)
    executable=build/('core_umac.vvp' if a.umac_only else 'core_acc.vvp' if a.enable_xacc else 'core_disabled.vvp' if a.disable_xcal else 'core.vvp')
    sources=[ROOT/'rtl/xcal_unit.sv',ROOT/'rtl/xcal_umac_unit.sv',ROOT/'rtl/xc_acc_unit.sv',ROOT/'rtl/rv32_xcal_core.sv',ROOT/'tests/tb_core.sv']
    if a.enable_fma and a.simulator!='verilator':p.error('CVFPU requires Verilator')
    if a.simulator=='verilator':
        if a.reset_state!=-1 or a.trace or a.expect_trap is not None or a.disable_xcal or (a.umac_only and a.enable_xacc):
            p.error('Use Icarus for reset/trap/trace or non-default legacy-unit configurations')
        executable=build/'refine'/('vcore_'+('fma' if a.enable_fma else 'umac' if a.umac_only else str(int(a.enable_xacc)))+('.exe' if os.name=='nt' else ''))
        if not executable.exists():p.error('Run tools/build_verilator.py first')
    elif not a.no_compile or not executable.exists():
        subprocess.run(['iverilog','-g2012','-s','tb_core','-P',f'tb_core.ENABLE_XCAL={int(not a.disable_xcal)}',
                        '-P',f'tb_core.ENABLE_XACC={int(a.enable_xacc)}',
                        '-P',f'tb_core.XCAL_UMAC_ONLY={int(a.umac_only)}',
                        '-o',str(executable),*map(str,sources)],check=True,cwd=ROOT)
    cmd=([str(executable)] if a.simulator=='verilator' else ['vvp',str(executable)])+[f'+image={image}',f'+output={output}',f'+max_cycles={a.max_cycles}',f'+memory_wait={a.memory_wait}',f'+reset_state={a.reset_state}']
    if a.trace:
        a.trace.parent.mkdir(parents=True,exist_ok=True);cmd.append(f'+trace={a.trace.resolve()}')
    started=time.monotonic()
    proc=subprocess.run(cmd,capture_output=True,text=True,cwd=ROOT,timeout=a.timeout)
    seconds=time.monotonic()-started
    log=build/f'{stem}_core.log';log.write_text(proc.stdout+proc.stderr)
    m=re.search(r'CORE_RESULT exit=(\d+) cycles=(\d+) instret=(\d+) ecalls=(\d+)',proc.stdout)
    trap=re.search(r'CORE_TRAP cause=(\d+) value=([0-9a-f]+) pc=([0-9a-f]+) cycles=(\d+) instret=(\d+)',proc.stdout)
    result={'passed':False,'implementation':'Clocked synthesizable RV32IM multicycle core with actual Xcal RTL',
            'elf':elf.name,**meta,'memory_wait_cycles':a.memory_wait,'reset_state':a.reset_state,'reset_performed':('CORE_RESET ' in proc.stdout),'xcal_enabled':not a.disable_xcal,
            'fma_enabled':a.enable_fma,'xacc_enabled':a.enable_xacc,'umac_only':a.umac_only,'simulator':a.simulator,'simulation_host_seconds':seconds,'stdout_file':str(output),'log_file':str(log)}
    if m:
        result.update(dict(zip(('exit_code','cycles','retired_instructions','ecalls'),map(int,m.groups()))))
        result['passed']=proc.returncode==0 and a.expect_trap is None and result['exit_code']==a.expected_exit
    elif trap:
        cause,value,pc,cycles,instret=trap.groups()
        result.update(trap_cause=int(cause),trap_value=int(value,16),trap_pc=int(pc,16),cycles=int(cycles),retired_instructions=int(instret))
        result['passed']=proc.returncode==0 and a.expect_trap==int(cause)
    else:result['error']=f'Simulator exit {proc.returncode}: '+proc.stdout+proc.stderr
    if output.exists():
        content=output.read_bytes();result.update(stdout_size_bytes=len(content),stdout_sha256=hashlib.sha256(content).hexdigest(),stdout_hex=content.hex())
    if a.json:
        a.json.parent.mkdir(parents=True,exist_ok=True);a.json.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    if not result['passed']:raise SystemExit(1)
if __name__=='__main__':main()
