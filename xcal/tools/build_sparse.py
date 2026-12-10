#!/usr/bin/env python3
"""Build the standalone sparse tool and FFI library from current sources."""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser();p.add_argument('--rv32-math',action='store_true');a=p.parse_args()
    build=ROOT/'build/sparse';build.mkdir(parents=True,exist_ok=True)
    out=ROOT/'results/sparse';out.mkdir(parents=True,exist_ok=True)
    subprocess.run([sys.executable,str(ROOT/'tools/build_math.py'),'--target','host'],cwd=ROOT,check=True)
    math_archive=build/'libxc_math_host.a';shutil.copyfile(ROOT/'build/libxc_math.a',math_archive)
    cc=os.environ.get('CC','gcc');commands=[]
    flags=['-std=c11','-O3','-ffreestanding','-fno-builtin','-ffp-contract=off','-Wall','-Wextra','-Werror','-Iinclude']
    sources=['src/xc_sparse.c','src/xc_acc.c','src/xcalculus.c','src/xcal_ref.c']
    exe=build/('sparse_solve.exe' if os.name=='nt' else 'sparse_solve')
    library=build/('xc_sparse.dll' if os.name=='nt' else 'xc_sparse.so')
    for extra,output in [(['examples/sparse_solve.c'],exe),(['-shared','-fPIC'],library)]:
        cmd=[cc,*flags,*extra,*sources,str(math_archive),'-o',str(output)]
        subprocess.run(cmd,cwd=ROOT,check=True);commands.append(cmd)
    if a.rv32_math:
        subprocess.run([sys.executable,str(ROOT/'tools/build_math.py'),'--target','rv32'],cwd=ROOT,check=True)
        shutil.copyfile(ROOT/'build/libxc_math_rv32.a',build/'libxc_math_rv32.a')
    report={'commands':commands,'compiler':subprocess.check_output([cc,'--version'],text=True).splitlines()[0],
            'sources':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources+['examples/sparse_solve.c','include/xc_sparse.h','tools/build_sparse.py']},
            'math_build':json.loads((ROOT/'build/math-host/build.json').read_text()),
            'math_archive_sha256':hashlib.sha256(math_archive.read_bytes()).hexdigest(),
            'executable_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'library_sha256':hashlib.sha256(library.read_bytes()).hexdigest()}
    (out/'build.json').write_text(json.dumps(report,indent=2)+'\n');print('Built',exe,library)


if __name__=='__main__':main()
