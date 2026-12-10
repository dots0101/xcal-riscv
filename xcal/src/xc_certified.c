/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"

enum xc_status xc_sparse_solve_certified(const xc_csr_matrix *a,const double *b,
    double *x,enum xc_preconditioner mode,double tolerance,size_t limit,
    size_t max_refinements,double *work,size_t count,xc_certified_result *out)
{
    if(!out)return XC_BAD_ARGUMENT;
    *out=(xc_certified_result){0};out->status=XC_BAD_ARGUMENT;
    if(!a||!a->n||!b||!x||!work||!limit||!xc_finite(tolerance)||!(tolerance>0)||
       a->n>(SIZE_MAX-a->nnz)/8||count<8*a->n+a->nnz)return out->status;
    size_t base_count=6*a->n+a->nnz;
    double *r=work+base_count,*delta=r+a->n;
    xc_solver_result inner;
    enum xc_status status=xc_sparse_pcg(a,b,x,mode,0,tolerance,limit,work,base_count,&inner);
    out->iterations=inner.iterations;out->status=status;
    if(status!=XC_OK)return status;
    for(size_t step=0;;++step) {
        status=xc_verify_solution(a,b,x,&out->certificate);
        if(status!=XC_OK)return out->status=status;
        if(out->certificate.componentwise_backward_error_upper<=tolerance)
            return out->status=XC_OK;
        if(step>=max_refinements||out->iterations>=limit)
            return out->status=XC_CAPACITY;
        status=xc_residual_exact(a,b,x,r);
        if(status!=XC_OK)return out->status=status;
        for(size_t i=0;i<a->n;++i)delta[i]=0;
        status=xc_sparse_pcg(a,r,delta,mode,0,.1,limit-out->iterations,work,base_count,&inner);
        out->iterations+=inner.iterations;
        if(status!=XC_OK)return out->status=status;
        int changed=0;
        for(size_t i=0;i<a->n;++i){double next=x[i]+delta[i];changed|=next!=x[i];x[i]=next;}
        ++out->refinement_steps;
        if(!changed)return out->status=XC_PRECISION;
    }
}
