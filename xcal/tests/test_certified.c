/* SPDX-License-Identifier: MIT
 * Exercise public failure contracts that a successful solve alone cannot test.
 */
#include "xc_verify.h"
#include <assert.h>
#include <stdio.h>
int main(void)
{
    size_t row[]={0,1},column[]={0};double value[]={0x1.0000000000001p0};
    double b[]={1},x[]={0x1.ffffffffffffep-1},work[9];
    xc_csr_matrix a={1,1,row,column,value};xc_certified_result result;
    /* Ordinary b-round(A*x) is zero. No binary64 correction can represent
     * the much smaller error; a certificate must prevent false success. */
    assert(1-value[0]*x[0]==0);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-33,20,0,work,9,&result)==XC_CAPACITY);
    assert(result.certificate.residual_inf_upper==0x1p-104);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-33,20,4,work,9,&result)==XC_PRECISION);
    assert(result.refinement_steps==1);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-8,20,4,work,8,&result)==XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,0,20,4,work,9,&result)==XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-8,0,4,work,9,&result)==XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(0,b,x,XC_JACOBI,1e-8,20,4,work,9,&result)==XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-8,20,4,work,9,0)==XC_BAD_ARGUMENT);
    value[0]=-1;x[0]=0;
    assert(xc_sparse_solve_certified(&a,b,x,XC_JACOBI,1e-8,20,4,work,9,&result)==XC_DOMAIN);
    puts("CERTIFIED_SOLVER_FAILURE_CONTRACTS_PASS");return 0;
}
