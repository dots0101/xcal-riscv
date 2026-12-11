// SPDX-License-Identifier: MIT
// Two benchmark contracts: plain FMA reduction; guarded TwoProduct + xsum.
#include "xc_fma.h"
#include "xsum.h"
double xc_fma_dot(const double *x,ptrdiff_t sx,const double *y,ptrdiff_t sy,size_t n){
#if XCAL_BENCH_REDUCTION == 6
    const double *const original_x=x, *const original_y=y;
    if(n>UINT32_MAX)return xc_dot64_sw(x,sx,y,sy,n,0);
 // Full-range exact-dot fallback when the error-free transform could lose
 // residual bits to underflow or produce an intermediate overflow.
 const double *px=x,*py=y;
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
 xsum_small_accumulator sum;xsum_small_init(&sum);
 for(size_t i=0;i<n;++i){
   uint64_t a=xc_double_bits(*x),b=xc_double_bits(*y);
   xc_fma_set(0);xc_fma_product(a,b);uint64_t p=xc_fma_read();
   xc_fma_set(p^(UINT64_C(1)<<63));xc_fma_product(a,b);double residual=xc_bits_double(xc_fma_read());
   xsum_small_add1(&sum,xc_bits_double(p));xsum_small_add1(&sum,residual);
   if(i+1<n){x+=sx;y+=sy;}
 }
 double out=xsum_small_round(&sum);
 // xsum's zero convention differs; use the exact API for signed-zero cases.
 // Restart from the caller's vectors, not the final loop pointers.
    return out==0?xc_dot64_sw(original_x,sx,original_y,sy,n,0):out;
#else
 xc_fma_clear();
 for(size_t i=0;i<n;++i){xc_fma_product(xc_double_bits(*x),xc_double_bits(*y));if(i+1<n){x+=sx;y+=sy;}}
 return xc_bits_double(xc_fma_read());
#endif
}
