/* SPDX-License-Identifier: MIT
 * Scalar, early-exit floating expansion + exact xsum tail comparator.
 * Algorithm references: Knuth/FastTwoSum; ExBLAS floating-expansion filtering
 * (riakymch/exblas, 856130ebcfe906f519a623d57d1359e744e29042,
 * src/cpu/blas1/ExSUM.FPE.hpp). This is an original scalar RV32 adaptation,
 * not the upstream AVX implementation. Upstream xsum remains unmodified.
 * Full-range products use the same guarded fallback as fma_adapter.c.
 */
#include "xc_fma.h"
#include "xsum.h"
#ifndef XCAL_FPE_LENGTH
#define XCAL_FPE_LENGTH 2
#endif
_Static_assert(XCAL_FPE_LENGTH>=1 && XCAL_FPE_LENGTH<=8,"expansion length");

static inline uint64_t magnitude(double x){return xc_double_bits(x)&UINT64_C(0x7fffffffffffffff);}
static void insert(double f[XCAL_FPE_LENGTH],double x,xsum_small_accumulator *tail){
    if(!magnitude(x))return;
    for(unsigned k=0;k<XCAL_FPE_LENGTH;++k){
        double a=f[k];
        if(magnitude(a)<magnitude(x)){double t=a;a=x;x=t;}
        double sum=a+x;
        x=x-(sum-a); /* FastTwoSum: |a| >= |x|, no intermediate overflow. */
        f[k]=sum;
        if(!magnitude(x))return;
    }
    xsum_small_add1(tail,x);
}

double xc_fma_dot(const double *x,ptrdiff_t sx,const double *y,ptrdiff_t sy,size_t n){
    const double *const original_x=x, *const original_y=y;
    const double *px=x,*py=y;
    if(n>UINT32_MAX)return xc_dot64_sw(x,sx,y,sy,n,0);
    for(size_t i=0;i<n;++i){
        uint64_t a=xc_double_bits(*px),b=xc_double_bits(*py);
        int ea=(int)((a>>52)&2047),eb=(int)((b>>52)&2047);
        int exponent=(ea?ea:1)+(eb?eb:1)-2046;
        // A finite zero product is exact at every exponent. It must not
        // force the whole vector into the long-accumulator fallback.
        if(ea==2047||eb==2047||
           ((exponent < -970||exponent > 970) && (a<<1)!=0 && (b<<1)!=0))
            return xc_dot64_sw(x,sx,y,sy,n,0);
        if(i+1<n){px+=sx;py+=sy;}
    }
    double f[XCAL_FPE_LENGTH]={0};
    xsum_small_accumulator tail;xsum_small_init(&tail);
    for(size_t i=0;i<n;++i){
        uint64_t a=xc_double_bits(*x),b=xc_double_bits(*y);
        xc_fma_set(0);xc_fma_product(a,b);uint64_t p=xc_fma_read();
        xc_fma_set(p^(UINT64_C(1)<<63));xc_fma_product(a,b);
        double residual=xc_bits_double(xc_fma_read());
        insert(f,xc_bits_double(p),&tail);insert(f,residual,&tail);
        if(i+1<n){x+=sx;y+=sy;}
    }
    for(unsigned k=0;k<XCAL_FPE_LENGTH;++k)xsum_small_add1(&tail,f[k]);
    double out=xsum_small_round(&tail);
    // Restart from the caller's vectors, not the final loop pointers.
    return out==0?xc_dot64_sw(original_x,sx,original_y,sy,n,0):out;
}
