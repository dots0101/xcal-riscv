/* SPDX-License-Identifier: MIT */
#include "xc_acc.h"
#include "xc_acc_mmio.h"
double xc_dot64(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                unsigned *flags) {
    return xc_dot64_mmio(x, sx, y, sy, n, flags);
}
double xc_sum64(const double *x, ptrdiff_t stride, size_t n, unsigned *flags) {
    const double one = 1;
    return xc_dot64_mmio(x, stride, &one, 0, n, flags);
}
