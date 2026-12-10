/* SPDX-License-Identifier: MIT */
/* Adapter for the unmodified, independently authored xsum implementation.
 * It exactly sums BINARY64-ROUNDED products, not full 106-bit products.
 * This weaker contract is kept explicit in all comparison reports. */
#include "xc_acc.h"
#include "xsum.h"
double xc_xsum_dot(const double *x,ptrdiff_t sx,const double *y,ptrdiff_t sy,size_t n){
#if XCAL_BENCH_REDUCTION == 4
    xsum_large_accumulator state;xsum_large_init(&state);
#define ADD xsum_large_add_dot
#define ROUND xsum_large_round
#else
    xsum_small_accumulator state;xsum_small_init(&state);
#define ADD xsum_small_add_dot
#define ROUND xsum_small_round
#endif
    if(sx==1&&sy==1)ADD(&state,x,y,(xsum_length)n);
    else{
        double a[64],b[64];size_t used=0;
        for(size_t i=0;i<n;++i){a[used]=*x;b[used++]=*y;
            if(used==64||i+1==n){ADD(&state,a,b,(xsum_length)used);used=0;}
            if(i+1<n){x+=sx;y+=sy;}
        }
    }return ROUND(&state);
}
