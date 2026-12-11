from pathlib import Path
import argparse,subprocess
p=argparse.ArgumentParser();p.add_argument('--cc',default='C:/msys64/ucrt64/bin/gcc.exe');a=p.parse_args()
b=Path(__file__).resolve().parent;root=b.parent.parent/'xcal';v=root/'vendor/libbf-2025-06-03';out=b.parent/'bin';out.mkdir(exist_ok=True)
flags=['-std=c11','-O2','-ffunction-sections','-fdata-sections','-fno-builtin','-ffp-contract=off','-include',str(b/'mingw_limb32.h'),'-I'+str(v),'-I'+str(root/'include')]
def run(cmd):subprocess.run(list(map(str,cmd)),check=True)
for name in ['libbf','cutils']:run([a.cc,*flags,'-c',v/(name+'.c'),'-o',b/(name+'.o')])
run([a.cc,*flags,'-c',root/'src/xc_mp.c','-o',b/'xc_mp.o'])
objects=[b/(name+'.o') for name in ['libbf','cutils','xc_mp']]
for bits in [128,256,512]:
 for kind,file in [('demo','examples/mp_demo.c'),('suite','tests/mp_suite.c')]:run([a.cc,*flags,f'-DXC_MP_BITS={bits}',root/file,*objects,'-o',out/f'{kind}_{bits}.exe'])
for name,file,extra in [('no_cache',root/'src/xc_mp.c',['-DXC_MP_CACHE_NODES=0']),('old_newton',b/'xc_mp_newton_baseline.c',[])]:
 run([a.cc,*flags,*extra,'-c',file,'-o',b/(name+'.o')])
 run([a.cc,*flags,'-DXC_MP_BITS=512',root/'examples/mp_demo.c',*objects[:2],b/(name+'.o'),'-o',out/(name+'.exe')])
print('Built eight Windows host programs; run demo.py --full to verify outputs.')
