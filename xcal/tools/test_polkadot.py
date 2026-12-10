#!/usr/bin/env python3
"""Characterize unmodified public binary64 exact-dot RTL against Fraction.

Keep numerical/flag disagreements in the report; do not modify the competitor.
This is an open implementation comparison, not a claim it defines global SOTA.
"""
import hashlib,json,os,random,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_acc import bits,oracle
def main():
 build=ROOT/'build/polkadot';build.mkdir(parents=True,exist_ok=True)
 reports=ROOT/'results/polkadot';reports.mkdir(exist_ok=True)
 vendor=ROOT/'vendor/polkadot/polkadot.v';data=vendor.read_bytes()
 assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()=='662f33e210fa6414cbf41271442bc5a14f7943d9','vendor differs from pinned upstream'
 tool=os.environ.get('VERILATOR','verilator_bin.exe' if os.name=='nt' else 'verilator')
 cmd=[tool,'--cc','-Wno-fatal','--top-module','polkadot','--prefix','Vpolka','--Mdir',str(build),
  '-GEXP=11','-GMAN=52','-GGUARD=32','-GFN=0',str(vendor)]
 with (build/'generate.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
 inc=Path(os.environ['VERILATOR_ROOT'])/'include';exe=build/('polkadot.exe' if os.name=='nt' else 'polkadot')
 cmd=[os.environ.get('CXX','g++'),'-std=c++17','-O3','-pthread','-I'+str(build),'-I'+str(inc),'-I'+str(inc/'vltstd'),
  str(ROOT/'tools/polkadot_driver.cpp'),*map(str,sorted(build.glob('*.cpp'))),str(inc/'verilated.cpp'),str(inc/'verilated_threads.cpp'),'-o',str(exe)]
 with (build/'build.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
 edge=[0,1,1<<63,0x8000000000000001,0xfffffffffffff,0x10000000000000,bits(1),bits(-1),
  bits(sys.float_info.max),bits(-sys.float_info.max),0x7ff0000000000000,0xfff0000000000000,0x7ff8000000000000,0x7ff0000000000001]
 cases=[[]]+[[(a,b)] for a in edge for b in edge]
 cases += [[(bits(1e300),bits(1e300)),(bits(1),bits(1)),(bits(-1e300),bits(1e300))],
  [(bits(1),bits(1)),(bits(2**-53),bits(1))],[(1,bits(.5))]]
 rng=random.Random(0xaced)
 for i in range(1000):
  pairs=[(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(rng.randrange(1,33))]
  if i%3==0:
   pairs=[(a,b) for a,b in pairs if (a>>52)&2047!=2047 and (b>>52)&2047!=2047]
   pairs += [(a^(1<<63),b) for a,b in pairs];rng.shuffle(pairs)
  cases.append(pairs)
 vectors=build/'vectors.txt';output=build/'actual.txt'
 vectors.write_text('\n'.join(str(len(p))+'\n'+'\n'.join(f'{a:x} {b:x}' for a,b in p) for p in cases)+'\n')
 subprocess.run([str(exe),str(vectors),str(output)],check=True,timeout=120)
 actual=[tuple(int(v,16) for v in line.split()) for line in output.read_text().splitlines()]
 assert len(actual)==len(cases)*5
 mismatches=[];value_count=flag_count=0
 for i,pairs in enumerate(cases):
  for mode in range(5):
   expected=oracle(pairs,mode);got=actual[i*5+mode]
   value_count+=got[0]!=expected[0];flag_count+=got[1]!=expected[1]
   if got!=expected:mismatches.append({'case':i,'mode':mode,'actual':[hex(x) for x in got],'expected':[hex(x) for x in expected],
    'pairs':[[hex(a),hex(b)] for a,b in pairs]})
 result={'characterization_completed':True,'upstream_commit':'bc1fe724b2130e1dadb89dc9f3bf921e083f235f',
  'parameters':{'EXP':11,'MAN':52,'GUARD':32,'FN':0,'sat':0},'vectors':len(cases),'rounding_checks':len(actual),
  'value_mismatches':value_count,'flag_mismatches':flag_count,'mismatches':mismatches,
  'sources':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [vendor,ROOT/'tools/polkadot_driver.cpp',Path(__file__)]}}
 (reports/'oracle.json').write_text(json.dumps(result,indent=2)+'\n')
 print('POLKADOT_CHARACTERIZED',len(cases),'value mismatches',value_count,'flag mismatches',flag_count,flush=True)
if __name__=='__main__':main()
