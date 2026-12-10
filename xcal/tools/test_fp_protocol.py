#!/usr/bin/env python3
"""Exercise scalar/FMA state, stalls, invalid encodings and cancellation."""
import json,os,random,subprocess
from pathlib import Path
from cvfpu_sources import sources,options
from optimized_common import ROOT,sha
from test_fp_runtime import expected,oracle,bits

def main():
    build=ROOT/'build/optimized/protocol';build.mkdir(parents=True,exist_ok=True)
    rng=random.Random(0xF134);rows=[];operand=acc=flags=0
    def command(op,a=0,b=0,kind=0,cancel=0,delay=0,illegal=False):
        nonlocal operand,acc,flags
        rs1=5 if op in (1,2,5) else 0;rs2=6 if op in (1,2,5) else 0
        instruction=0x5b|(op<<12)|(kind<<25)|(rs1<<15)|(rs2<<20)|(7<<7)
        value=(b<<32)|a;out=0
        if cancel:operand=acc=flags=0
        elif not illegal:
            if op==0:operand=acc=flags=0
            elif op==1:operand=value
            elif op==5:acc=value
            elif op==2:
                result,status=oracle([(operand,value),(acc,bits(1))],0) if kind==0 else expected(kind-1,operand,value)
                acc=result;flags|=status
            elif op==3:out=acc&0xffffffff
            elif op==4:out=acc>>32
            elif op==6:out=flags
        rows.append(f'{cancel} {instruction:08x} {a:08x} {b:08x} {out:08x} {int(illegal)} {rng.randrange(3)} {delay if cancel else rng.randrange(5)}')
    def load(op,v):command(op,v&0xffffffff,v>>32)
    def read():command(3);command(4);command(6)
    # Interleave scalar operations, FMA reductions and sticky flags without
    # clearing between them. Full bit patterns include nonfinite inputs.
    command(0)
    for i in range(600):
        if i%11==0:command(0)
        if i%7==0:load(5,rng.getrandbits(64))
        load(1,rng.getrandbits(64));v=rng.getrandbits(64)
        command(2,v&0xffffffff,v>>32,kind=i%6);read()
        if i%13==0:
            command(7,illegal=True);command(2,kind=6,illegal=True)
            command(0,kind=1,illegal=True);read()
    # Cancellation before arithmetic completion, at completion and while a
    # response is held. Afterwards no stale response is allowed for 80 clocks.
    for cancel in (1,2):
        for kind in range(6):
            for delay in (0,1,2,4,8,16,40):
                command(0);load(1,bits(2));load(5,bits(-1))
                command(2,bits(3)&0xffffffff,bits(3)>>32,kind=kind,cancel=cancel,delay=delay)
                read();load(1,bits(7));command(2,bits(3)&0xffffffff,bits(3)>>32,kind=kind);read()
    vector=build/'vectors.txt';vector.write_text('\n'.join(rows)+'\n')
    bench=build/'tb_acc.sv'
    text=(ROOT/'tests/tb_acc.sv').read_text().replace('    parameter SERIAL_MUL=1;\n','')
    text=text.replace('xc_acc_unit #(.SERIAL_MUL(SERIAL_MUL)) dut(.*);','xc_fp_unit dut(.*);')
    text=text.replace('repeat(3)begin @(negedge clk);if(resp_valid)','repeat(80)begin @(negedge clk);if(resp_valid)')
    bench.write_text(text)
    extra=ROOT/'vendor/cvfpu_extra'
    paths=sources(ROOT)[:-1]+sorted(extra.glob('vendor/opene906/**/*.v'))+sorted(extra.glob('vendor/openc910/**/*.v'))
    paths += [extra/'src/fpnew_divsqrt_th_64_multi.sv',ROOT/'rtl/xc_fp_unit.sv',bench]
    tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
    cmd=[tool,'--cc','--timing','--main','-Wno-fatal','--top-module','tb_acc','--prefix','Vfp','--Mdir',str(build),*options(ROOT),*map(str,paths)]
    with (build/'generate.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
    include=Path(os.environ['VERILATOR_ROOT'])/'include';exe=build/('protocol.exe' if os.name=='nt' else 'protocol')
    cmd=[os.environ.get('CXX','g++'),'-std=c++20','-O3','-pthread','-fcoroutines','-DVL_TIME_CONTEXT','-I'+str(build),'-I'+str(include),'-I'+str(include/'vltstd'),
       *map(str,sorted(build.glob('*.cpp'))),str(include/'verilated.cpp'),str(include/'verilated_timing.cpp'),str(include/'verilated_threads.cpp'),'-o',str(exe)]
    compiler_env=os.environ.copy()
    if Path(cmd[0]).is_absolute():compiler_env['PATH']=str(Path(cmd[0]).parent)+os.pathsep+compiler_env.get('PATH','')
    with (build/'build.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT,env=compiler_env)
    run=subprocess.run([str(exe),f'+vectors={vector}'],capture_output=True,text=True,timeout=120,env=compiler_env)
    (build/'run.log').write_text(run.stdout+run.stderr)
    assert run.returncode==0 and 'ACC_PASS' in run.stdout,(run.stdout+run.stderr)[-1500:]
    bad=rows[0].split();bad[4]='00000001';negative=build/'bad.txt';negative.write_text(' '.join(bad)+'\n')
    rejected=subprocess.run([str(exe),f'+vectors={negative}'],capture_output=True,text=True,timeout=20,env=compiler_env)
    assert rejected.returncode!=0,'Corrupted oracle result was accepted'
    result={'passed':True,'commands':len(rows),'cancelled_operations':84,'negative_control_rejected':True,
      'coverage':['mixed scalar/FMA operation state','sticky flags','invalid encodings','request gaps',
       'response backpressure','flush/reset at 7 delays for each operation','80-cycle stale-response check'],
      'sources':{p.relative_to(ROOT).as_posix():sha(p) for p in paths+[Path(__file__),ROOT/'tools/test_fp_runtime.py',ROOT/'tests/tb_acc.sv']},
      'vectors_sha256':sha(vector),'log_sha256':sha(build/'run.log')}
    (ROOT/'results/optimized/protocol_validation.json').write_text(json.dumps(result,indent=2)+'\n')
    print('FP_PROTOCOL_PASS',len(rows),'commands',flush=True)
if __name__=='__main__':main()
