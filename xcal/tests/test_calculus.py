#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import ctypes as C,json,math,random,struct,subprocess,sys
from pathlib import Path
import mpmath as mp
ROOT=Path(__file__).resolve().parents[1]
def main():
    mp.mp.dps=100
    host=subprocess.run([str(ROOT/'build/numeric_demo')],capture_output=True,text=True,check=True)
    out=json.loads(host.stdout);assert out['status']==[0]*20,out
    refs=[mp.sqrt(mp.pi)*mp.erf(1)/2,mp.quad(lambda x:mp.sin(x*x),[0,3]),mp.si(10),
          mp.mpf(6),mp.mpf(9),mp.mpf(-1),mp.mpf(2),-mp.sqrt(mp.pi)*mp.erf(3),mp.root(2,3),
          mp.findroot(mp.li,1.45),mp.mpf(0),mp.mpf(5),
          mp.exp(mp.sin(mp.mpf('.3')))*mp.log1p(mp.mpf('.3')**2)+mp.atan(mp.mpf('.3')),
          mp.diff(lambda x:mp.exp(mp.sin(x))*mp.log1p(x*x)+mp.atan(x),mp.mpf('.3')),
          mp.mpf(1),mp.sqrt(mp.pi),mp.log(2),-mp.log(3),mp.pi,mp.ei(1)-mp.ei(-1)]
    errors=[float(abs(mp.mpf(v)-r)) for v,r in zip(out['values'],refs)]
    assert max(errors)<5e-12,errors
    q=subprocess.run(['qemu-riscv32',str(ROOT/'build/numeric_demo_rv32.elf')],capture_output=True,check=True)
    vals=struct.unpack('<20d',q.stdout[:160]);status=struct.unpack('<20I',q.stdout[160:240])
    assert status==(0,)*20,status
    # Same operation order and the same binary64 source implementations.
    mismatches=[i for i,(a,b) in enumerate(zip(vals,out['values'])) if struct.pack('<d',a)!=struct.pack('<d',b)]
    assert not mismatches,mismatches
    subprocess.run(['cc','-std=c11','-O2','-shared','-fPIC','-Iinclude','src/xcal_ref.c','-o','build/libxcal_ref.so'],cwd=ROOT,check=True)
    lib=C.CDLL(str(ROOT/'build/libxcal_ref.so'));rng=random.Random(0x5b93)
    def s32(x):return x if x<2**31 else x-2**32
    def sat(v):return min(2**31-1,max(-2**31,v))
    def rnd(v,shift):
        sign=-1 if v<0 else 1;q,r=divmod(abs(v),1<<shift)
        if r*2>(1<<shift) or (r*2==(1<<shift) and q&1):q+=1
        return sat(sign*q)
    checks=0
    edge=[-2**31,-2**31+1,-1,0,1,2**31-2,2**31-1]
    for op in ('mac','diff','trap'):
        fn=getattr(lib,'xcal_ref_'+op);fn.argtypes=[C.c_int32]*3+[C.c_uint];fn.restype=C.c_int32
        for fmt,F in enumerate((8,16,24,30)):
            cases=[(a,b,c) for a in edge for b in edge for c in edge]
            cases += [tuple(s32(rng.getrandbits(32)) for _ in range(3)) for _ in range(10000)]
            for a,b,c in cases:
                v,sh=((a*b+c*(1<<F),F) if op=='mac' else (((a-b)*c,F) if op=='diff' else ((a+b)*c,F+1)))
                assert fn(a,b,c,fmt)==rnd(v,sh),(op,fmt,a,b,c);checks+=1
    sqrt_checks=0
    for name in ('xcal_ref_sqrt','xcal_newton_sqrt'):
        fn=getattr(lib,name);fn.argtypes=[C.c_uint32,C.c_uint];fn.restype=C.c_uint32
        for fmt,F in enumerate((8,16,24,30)):
            for a in [0,1,2,2**31,2**32-1]+[rng.getrandbits(32) for _ in range(5000)]:
                r=fn(a,fmt);assert r==math.isqrt(a<<F),(name,fmt,a,r);sqrt_checks+=1
    result={'calculus_values':out,'absolute_errors':errors,'qemu_bit_mismatches':mismatches,
            'fixed_point_arithmetic_checks':checks,'sqrt_checks':sqrt_checks,
            'reference_precision_decimal_digits':100,'all_passed':True}
    (ROOT/'results/calculus.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
if __name__=='__main__':main()
