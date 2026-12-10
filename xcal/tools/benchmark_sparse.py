#!/usr/bin/env python3
"""External engineering data, complete solutions, and independent exact residuals."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import argparse, ctypes as C, hashlib, io, json, math, platform, statistics, subprocess, sys, tarfile, time, zipfile
from fractions import Fraction
from pathlib import Path
import numpy as np
import scipy
from scipy.io import mmread, mmwrite
from scipy.sparse import csr_matrix, diags
from scipy.sparse.linalg import LinearOperator, cg, spsolve, spsolve_triangular
from prepare_sparse import convert
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_sparse import CSR, Result, P


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser();p.add_argument('--executable',type=Path,required=True);p.add_argument('--library',type=Path,required=True)
    p.add_argument('--repeats',type=int,default=3);a=p.parse_args()
    if a.repeats<1:p.error('repeats must be positive')
    build=ROOT/'build/sparse';out=ROOT/'results/sparse';out.mkdir(parents=True,exist_ok=True)
    lib=C.CDLL(str(a.library.resolve()));lib.xc_sparse_pcg.argtypes=[C.POINTER(CSR),P,P,C.c_int,C.c_double,C.c_double,C.c_size_t,P,C.c_size_t,C.POINTER(Result)]
    rows=[];solutions=[]
    for group,name in [('HB','1138_bus'),('Schmid','thermal1'),('HB','bcsstk18')]:
        archive=ROOT/f'build/datasets/{name}.tar.gz'
        with tarfile.open(archive) as t:
            original=t.extractfile(f'{name}/{name}.mtx').read();rhs_name=f'{name}/{name}_b.mtx'
            rhs=t.extractfile(rhs_name).read() if rhs_name in t.getnames() else None
        raw,(ptr,col,val,bv)=convert(original,rhs);data=build/f'{name}.xcsr';data.write_bytes(raw)
        matrix=csr_matrix((val,col,ptr));b=np.array(bv);n=len(b);normb=np.linalg.norm(b)
        # Verify the stdlib converter against the independent SciPy parser.
        parsed=mmread(io.BytesIO(original)).tocsr();parsed.sum_duplicates();parsed.sort_indices()
        assert np.array_equal(matrix.indptr,parsed.indptr) and np.array_equal(matrix.indices,parsed.indices) and np.array_equal(matrix.data,parsed.data)
        case={'name':name,'n':n,'nnz':len(val),'source':f'https://sparse.tamu.edu/{group}/{name}',
              'archive_sha256':sha(archive),'matrix_sha256':hashlib.sha256(original).hexdigest(),'data_sha256':sha(data),
              'rhs':'original dataset RHS' if rhs else 'benchmark b=ones; no physical load supplied',
              'rhs_sha256':hashlib.sha256(rhs).hexdigest() if rhs else None,'runs':[]}
        fr=[Fraction(v) for v in val];fb=[Fraction(v) for v in bv]
        reference=spsolve(matrix,b)
        def assess(x):
            fx=[Fraction(float(v)) for v in x]
            residual=[float(fb[i]-sum((fr[k]*fx[col[k]] for k in range(ptr[i],ptr[i+1])),Fraction())) for i in range(n)]
            rel=math.hypot(*residual)/normb
            return {'relative_true_residual_exact':rel,'meets_rtol':bool(rel<=1e-8),
                    'relative_solution_difference_superlu':float(np.linalg.norm(x-reference)/np.linalg.norm(reference))}
        for mode in ('jacobi','ic0'):
            timings=[];solution=build/f'{name}_xcal_{mode}.mtx';previous=None
            for _ in range(a.repeats):
                run=subprocess.run([str(a.executable.resolve()),str(data),str(solution),mode],capture_output=True,text=True)
                assert run.returncode in (0,4),(name,mode,run.stderr)
                metrics=json.loads(run.stdout);timings.append(metrics['solve_cpu_seconds'])
                digest=sha(solution)
                if previous is not None:assert digest==previous
                previous=digest
            x=np.asarray(mmread(solution)).ravel();row={'method':'Xcal '+mode,**metrics,**assess(x),
                 'solve_cpu_seconds_samples':timings,'solve_cpu_seconds_median':statistics.median(timings),
                 'solution_file':solution.name,'solution_sha256':sha(solution)}
            case['runs'].append(row);solutions.append(solution)
            print(name,row['method'],'status',row['status'],'iters',row['iterations'],'exact_relres',row['relative_true_residual_exact'],flush=True)
        # Expose the same IC(0) factors to SciPy's triangular solves. This
        # comparator shares factor setup, but uses SciPy's ordinary CG/dots.
        pr=np.array(ptr,dtype=np.uintp);co=np.array(col,dtype=np.uintp);va=np.array(val)
        cm=CSR(n,len(val),pr.ctypes.data_as(C.POINTER(C.c_size_t)),co.ctypes.data_as(C.POINTER(C.c_size_t)),va.ctypes.data_as(P))
        work=np.zeros(6*n+len(val));xx=np.zeros(n);result=Result()
        setup_start=time.process_time()
        setup_status=lib.xc_sparse_pcg(C.byref(cm),b.ctypes.data_as(P),xx.ctypes.data_as(P),1,0,1e-8,1,work.ctypes.data_as(P),len(work),C.byref(result))
        setup_seconds=time.process_time()-setup_start
        lower=None
        if setup_status!=1:
            factor=csr_matrix((work[6*n:].copy(),matrix.indices.copy(),matrix.indptr.copy()))
            from scipy.sparse import tril
            lower=(tril(factor,-1)+diags(work[4*n:5*n])).tocsr();upper=lower.T.tocsr()
        diag=matrix.diagonal()
        for method in ('SciPy Jacobi CG','SciPy CG with same Xcal IC0 factors','SciPy SuperLU direct'):
            if 'IC0' in method and lower is None:continue
            timings=[];count=0
            for _ in range(a.repeats):
                count=0
                def callback(x):
                    nonlocal count
                    count+=1
                if 'Jacobi' in method:pre=LinearOperator(matrix.shape,matvec=lambda v:v/diag)
                elif 'IC0' in method:pre=LinearOperator(matrix.shape,matvec=lambda v:spsolve_triangular(upper,spsolve_triangular(lower,v,lower=True),lower=False))
                start=time.process_time()
                if 'direct' in method:x=spsolve(matrix,b);info=0
                else:x,info=cg(matrix,b,M=pre,rtol=1e-8,atol=0,maxiter=20000,callback=callback)
                timings.append(time.process_time()-start)
            stem='superlu' if 'direct' in method else 'scipy_ic0' if 'IC0' in method else 'scipy_jacobi'
            solution=build/f'{name}_{stem}.mtx';mmwrite(solution,x[:,None],precision=17)
            row={'method':method,'status':int(info),'iterations':count,**assess(x),
                 'solve_cpu_seconds_samples':timings,'solve_cpu_seconds_median':statistics.median(timings),
                 'solution_file':solution.name,'solution_sha256':sha(solution)}
            if 'IC0' in method:row['shared_factor_setup_plus_one_iteration_seconds']=setup_seconds
            case['runs'].append(row);solutions.append(solution)
            print(name,method,'iters',count,'exact_relres',row['relative_true_residual_exact'],flush=True)
        rows.append(case)
        (out/'engineering.json').write_text(json.dumps({'evaluation_completed':False,'cases':rows},indent=2)+'\n')
    archive=out/'solutions.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for solution in solutions:z.write(solution,solution.name)
    report={'evaluation_completed':True,'rtol':1e-8,'repeats':a.repeats,'cases':rows,
            'environment':{'python':sys.version,'numpy':np.__version__,'scipy':scipy.__version__,'platform':platform.platform(),'processor':platform.processor(),'blas_threads':1},
            'timing_boundary':'Host process CPU seconds; includes C preconditioner setup, excludes input conversion and output writing. SciPy same-IC0 solve excludes shared Xcal factor setup (separately recorded). Concurrent RTL/CAD jobs existed; not a controlled machine-speed ranking.',
            'oracle':'Every full-solution residual uses Python Fraction exact binary64 products/sums, then norms in binary64. SuperLU is a comparator, not assumed exact ground truth.',
            'archive':{'file':archive.name,'sha256':sha(archive),'entries':{p.name:sha(p) for p in solutions}},
            'sources':{p:sha(ROOT/p) for p in ['src/xc_sparse.c','src/xc_acc.c','include/xc_sparse.h','examples/sparse_solve.c','tools/prepare_sparse.py','tools/benchmark_sparse.py']},
            'executable_sha256':sha(a.executable),'library_sha256':sha(a.library)}
    (out/'engineering.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
