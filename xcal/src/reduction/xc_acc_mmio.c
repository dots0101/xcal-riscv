/* SPDX-License-Identifier: MIT */
#include "xc_acc.h"
#include "xc_acc_mmio.h"
#ifndef XCAL_MMIO_BASE
#define XCAL_MMIO_BASE UINT32_C(0x60000000)
#endif
double xc_dot64_mmio(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                     unsigned *flags) {
    if ((n && (!x || !y)) || n > UINT32_MAX) {
        if (flags)
            *flags = XC_NV;
        return xc_bits_double(UINT64_C(0x7ff8000000000000));
    }
    const xc_acc_mmio d = {(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE};
    xc_mmio_clear(d);
    for (size_t i = 0; i < n; ++i) {
        xc_mmio_product(d, xc_double_bits(*x), xc_double_bits(*y));
        if (i + 1 < n) {
            x += sx;
            y += sy;
        }
    }
    return xc_bits_double(xc_mmio_round(d, XC_RNE, flags));
}
