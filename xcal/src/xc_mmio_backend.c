/* SPDX-License-Identifier: MIT */
#include "xc_acc.h"
#include "xc_acc_mmio.h"
#ifndef XCAL_MMIO_BASE
#define XCAL_MMIO_BASE UINT32_C(0x60000000)
#endif
static xc_acc_mmio device(void) { return (xc_acc_mmio){(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE}; }
double xc_dot64(const double *x,ptrdiff_t sx,const double *y,ptrdiff_t sy,size_t n,unsigned *flags) {
    return xc_dot64_mmio(x,sx,y,sy,n,flags);
}
double xc_sum64(const double *x,ptrdiff_t stride,size_t n,unsigned *flags) {
    const double one=1;return xc_dot64_mmio(x,stride,&one,0,n,flags);
}
void xc_mmio_acc_clear(xc_acc *unused) { (void)unused;xc_mmio_clear(device()); }
int xc_mmio_acc_product_bits(xc_acc *unused,uint64_t a,uint64_t b) {
    (void)unused;xc_mmio_product(device(),a,b);return 0;
}
uint64_t xc_mmio_acc_round_bits(xc_acc *unused,enum xc_round mode) {
    (void)unused;return xc_mmio_round(device(),mode,0);
}
