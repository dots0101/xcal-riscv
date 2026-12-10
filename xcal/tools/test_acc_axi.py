#!/usr/bin/env python3
"""Exercise the real AXI slave with an independent rational numeric oracle."""
import argparse,hashlib,json,os,random,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_acc import oracle,bits
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--chisel',action='store_true');args=parser.parse_args()
 suffix='_chisel' if args.chisel else ''
 out=ROOT/('build/axi'+suffix);out.mkdir(parents=True,exist_ok=True)
 report_dir=ROOT/'results/axi';report_dir.mkdir(exist_ok=True)
 rng=random.Random(0xa41);commands=[]
 def w(offset,value,strobe=15,response=0):commands.append(f'W {0x60000000+offset:x} {value&0xffffffff:x} {strobe:x} {response:x}')
 def r(offset,value,response=0):commands.append(f'R {0x60000000+offset:x} {value&0xffffffff:x} 0 {response:x}')
 # Partial byte updates, strobe-zero no-op, address/decode protection.
 w(8,0x12345678);w(8,0xaabbccdd,5);r(8,0x12bb56dd);w(8,0,0);r(8,0x12bb56dd)
 w(1,0,response=2);w(0x40,0,response=2);w(0,0,1,2);w(0,7,response=2);w(0,0x52,response=2)
 r(0,0,2);r(3,0,2);r(0x40,0,2);w(0x18,0,response=2)
 commands.append('A 60000008 0 0 0');r(8,0);r(4,0)
 edge=[0,1,1<<63,bits(1),bits(-1),bits(1e300),bits(-1e300),0x7ff0000000000000,0xfff0000000000000,0x7ff0000000000001]
 cases=[[(a,b)] for a in edge for b in edge]
 for i in range(100):
  pairs=[(rng.getrandbits(64),rng.getrandbits(64)) for j in range(rng.randrange(1,12))]
  if i%3==0:pairs += [(a^(1<<63),b) for a,b in pairs]
  cases.append(pairs)
 cases.append([(bits(1e300),bits(1e300)),(bits(1),bits(1)),(bits(-1e300),bits(1e300))])
 for pairs in cases:
  w(0,0)
  for a,b in pairs:w(8,a);w(12,a>>32);w(16,b);w(20,b>>32);w(0,1)
  for mode in range(5):
   value,flags=oracle(pairs,mode);w(0,2|(mode<<4));r(24,value);r(28,value>>32);r(32,flags)
 # Context access and invalid index; reset clears a partial request and state.
 w(0,0);w(36,0);w(40,0x12345678);w(0,4);w(40,0);w(0,3);r(40,0x12345678)
 w(36,139);w(0,3,response=2);r(4,2);w(0,0);r(4,0)
 commands.append('Z 0 0 0 0');w(0,2);r(24,0);r(28,0);r(32,0)
 vector=out/'commands.txt';vector.write_text('\n'.join(commands)+'\n')
 vroot=Path(os.environ['VERILATOR_ROOT']);include=vroot/'include';tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
 sources=[ROOT/'rtl/xc_acc_unit.sv',ROOT/'rtl/xc_acc_axi.sv']
 top='xc_acc_axi'
 if args.chisel:
  top='xc_acc_chisel_test'
  generated=ROOT/'integrations/mycpu/build/generated'
  sources=[generated/name for name in ['xc_acc_unit.sv','xc_acc_axi.sv','XaccPeripheral.sv']]+[ROOT/'tests/xc_acc_chisel_test.sv']
 # firtool 1.160 appends a source-location comment without an EOF newline
 # to embedded blackboxes. Suppress only that generated formatting warning.
 warnings=['-Wno-EOFNEWLINE'] if args.chisel else []
 with (out/'generate.log').open('w') as log:subprocess.run([tool,'--cc','-Wall',*warnings,'--top-module',top,'--prefix','Vaxi','--Mdir',str(out),*map(str,sources)],check=True,stdout=log,stderr=subprocess.STDOUT)
 exe=out/('axi_test.exe' if os.name=='nt' else 'axi_test')
 cmd=[os.environ.get('CXX','g++'),'-std=c++17','-O3','-pthread','-I'+str(out),'-I'+str(include),'-I'+str(include/'vltstd'),
  str(ROOT/'tools/test_axi_driver.cpp'),*map(str,sorted(out.glob('*.cpp'))),str(include/'verilated.cpp'),str(include/'verilated_threads.cpp'),'-o',str(exe)]
 with (out/'build.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
 run=subprocess.run([str(exe),str(vector)],capture_output=True,text=True,timeout=120)
 (report_dir/('test'+suffix+'.log')).write_text(run.stdout+run.stderr)
 if run.returncode:raise RuntimeError(run.stderr)
 match=re.search(r'AXI_PASS commands=(\d+) cycles=(\d+)',run.stdout)
 assert match and int(match[1])==len(commands),'Incomplete command stream'
 # Verify that the harness actually catches wrong numerical expectations.
 bad=out/'negative.txt';bad.write_text('R 60000008 1 0 0\n')
 negative=subprocess.run([str(exe),str(bad)],capture_output=True,text=True);assert negative.returncode!=0
 result={'passed':True,'numeric_vectors':len(cases),'rounding_checks':len(cases)*5,'commands':int(match[1]),'cycles':int(match[2]),
  'coverage':['independent AW/W arrival','B/R response stalls','concurrent status reads','byte strobes','zero-strobe writes',
   'invalid addresses/commands','all five rounding modes','IEEE special values','full exponent range','context access','partial-request reset'],
   'negative_control_rejected':True,'chisel_generated_rtl':args.chisel,
   'sources':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sources+[ROOT/'tools/test_axi_driver.cpp']}}
 (report_dir/('validation'+suffix+'.json')).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
