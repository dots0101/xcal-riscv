#!/usr/bin/env python3
"""Replay independent full-range vectors against V5 and its two datapaths.

Generate vectors with the frozen reference harness first. This command never
derives expected values from V5; it also requires the corrupted-vector failure.
"""
import argparse,json,os,re,subprocess,zipfile
from pathlib import Path
from optimized_common import ROOT,sha

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--vectors',type=Path,default=ROOT/'build/optimized/signfill_test/acc_vectors.txt');a=parser.parse_args()
    build=ROOT/'build/v5/unit';build.mkdir(parents=True,exist_ok=True)
    out=ROOT/'results/v5';out.mkdir(parents=True,exist_ok=True)
    rtl=ROOT/'rtl/xc_acc_v5_unit.sv';bench=build/'tb_acc.sv'
    bench.write_text((ROOT/'tests/tb_acc.sv').read_text().replace('xc_acc_unit #','xc_acc_v5_unit #'))
    vectors=build/'vectors.txt';vectors.write_bytes(a.vectors.read_bytes())
    broken=vectors.read_text().splitlines()[0].split();broken[4]='00000001'
    bad=build/'bad.txt';bad.write_text(' '.join(broken)+'\n');runs=[];files=[rtl,bench,vectors,bad]
    for serial in (1,0):
        exe=build/f'unit{serial}.vvp';log=build/f'unit{serial}.log'
        cmd=['iverilog','-g2012','-s','tb_acc','-P',f'tb_acc.SERIAL_MUL={serial}','-o',str(exe),str(rtl),str(bench)]
        subprocess.run(cmd,check=True)
        result=subprocess.run(['vvp',str(exe),f'+vectors={vectors}'],capture_output=True,text=True,timeout=300)
        log.write_text(result.stdout+result.stderr)
        assert result.returncode==0 and 'ACC_PASS' in result.stdout,log.read_text()[-3000:]
        negative=subprocess.run(['vvp',str(exe),f'+vectors={bad}'],capture_output=True,text=True,timeout=30)
        assert negative.returncode!=0,'Corrupted expected result was accepted'
        negative_log=build/f'bad{serial}.log';negative_log.write_text(negative.stdout+negative.stderr)
        timings={}
        for operation,cycles in re.findall(r'ACC op=(\d+) cycles=(\d+)',result.stdout):timings.setdefault(operation,[]).append(int(cycles))
        runs.append({'serial_multiplier':bool(serial),'passed':True,'commands':len(vectors.read_text().splitlines()),
                     'negative_control_rejected':True,'cycles_by_op':{op:{'min':min(v),'max':max(v),'sum':sum(v),'count':len(v)} for op,v in timings.items()},
                     'command':cmd});files.extend([log,negative_log])
        print('V5_UNIT_PASS','serial' if serial else 'parallel',flush=True)
    archive=out/'unit.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    result={'passed':True,'runs':runs,'sources':{p:sha(ROOT/p) for p in ['rtl/xc_acc_v5_unit.sv','tests/tb_acc.sv','tools/test_acc_v5.py']},
            'archive_sha256':sha(archive),'artifacts':{p.relative_to(ROOT).as_posix():sha(p) for p in files}}
    (out/'unit.json').write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
