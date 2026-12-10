#!/usr/bin/env python3
"""Same sparse algorithm with guarded CVFPU TwoProduct+xsum reductions.

The generated benchmark copy replaces only the private reduction adapter.
The fixed data's maximum row length proves the gather capacity. No solver,
preconditioner, tolerance, stopping rule or input data changes are permitted.
"""
import hashlib,json,os,struct,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    build=ROOT/'build/sparse';out=ROOT/'results/sparse'
    data=(build/'1138_bus.xcsr').read_bytes();n,nnz=struct.unpack_from('<II',data,8)
    ptr=struct.unpack_from(f'<{n+1}I',data,16)
    capacity=max(b-a for a,b in zip(ptr,ptr[1:]))+1
    original=(ROOT/'src/xc_sparse.c').read_text()
    start=original.index('typedef struct { xc_acc software; } reduction;')
    end=original.index('static int finite(double v)')
    adapter=f'''#include "xc_fma.h"
extern double xc_fma_dot(const double *,ptrdiff_t,const double *,ptrdiff_t,size_t);
typedef struct {{double a[{capacity}],b[{capacity}];size_t n;}} reduction;
static void begin(reduction *r){{r->n=0;}}
static void product(reduction *r,double a,double b){{
    if(r->n>={capacity})__builtin_trap();
    r->a[r->n]=a;r->b[r->n]=b;++r->n;
}}
static double finish(reduction *r){{return xc_fma_dot(r->a,1,r->b,1,r->n);}}
'''
    generated=build/'xc_sparse_fma.c';generated.write_text(original[:start]+adapter+original[end:])
    cc=os.environ.get('RISCV_CC','riscv64-unknown-elf-gcc')
    math_archive=Path(os.environ.get('XCAL_RV_MATH',str(ROOT/'build/libxc_math_rv32.a'))).resolve()
    elf=build/'1138_bus_ic0_fma_xsum.elf'
    command=[cc,'-std=c11','-O3','-march=rv32im','-mabi=ilp32','-ffreestanding','-fno-builtin',
             '-fno-stack-protector','-ffunction-sections','-fdata-sections','-ffp-contract=off','-Iinclude','-Ivendor/xsum','-I'+str(build),
             '-nostdlib','-Wl,--gc-sections','-T','examples/linker.ld','-DXCAL_BENCH_REDUCTION=6',
             'examples/start.S','examples/sparse_target.c',str(generated),'src/xc_acc.c','src/xc_memory.c',
             'tools/fma_adapter.c','build/refine/xsum.o',str(math_archive),'-lgcc','-o',str(elf)]
    paths=['src/xc_sparse.c','src/xc_acc.c','examples/sparse_target.c','tools/fma_adapter.c','include/xc_fma.h',
           'tools/compare_sparse_fma.py','vendor/xsum/xsum.c','vendor/xsum/xsum.h','rtl/xc_fma_unit.sv']
    hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    subprocess.run(command,cwd=ROOT,check=True)
    receipt={'command':command,'sources':hashes,'generated_source_sha256':hashlib.sha256(generated.read_bytes()).hexdigest(),
             'gather_capacity':capacity,'max_sparse_row_entries':capacity-1,'input_sha256':hashlib.sha256(data).hexdigest(),
             'elf_sha256':hashlib.sha256(elf.read_bytes()).hexdigest(),'math_archive_sha256':hashlib.sha256(math_archive.read_bytes()).hexdigest()}
    (out/'fma_build.json').write_text(json.dumps(receipt,indent=2)+'\n')
    cmd=[sys.executable,str(ROOT/'tools/test_core.py'),str(elf),'--simulator','verilator','--enable-fma',
         '--max-cycles','20000000000','--timeout','2400','--json',str(out/'fma_execution.json'),
         '--stdout-out',str(build/'fma_solution.bin')]
    with (build/'fma_run.log').open('w') as log:subprocess.run(cmd,cwd=ROOT,check=True,stdout=log,stderr=subprocess.STDOUT)
    assert hashes=={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    assert (build/'fma_solution.bin').read_bytes()==(build/'target_solution.bin').read_bytes()
    j=json.loads((out/'fma_execution.json').read_text())
    print(json.dumps({k:j[k] for k in ['passed','cycles','simulation_host_seconds','stdout_sha256']}))


if __name__=='__main__':main()
