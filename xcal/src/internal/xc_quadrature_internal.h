/* SPDX-License-Identifier: MIT */
#ifndef XC_QUADRATURE_INTERNAL_H
#define XC_QUADRATURE_INTERNAL_H
#include "xcalculus.h"
#include "xc_acc.h"
#include <float.h>

/* QUADPACK's 7/15 Gauss-Kronrod pair, in callback order. Scalar and vector
 * quadrature use the same nodes, exact weighted reductions and error model. */
static inline double xc_gk15_node(unsigned k, double midpoint, double half) {
    static const double nodes[7] = {
        .99145537112081263921, .94910791234275852453, .86486442335976907279, .74153118559939443986,
        .58608723546769113029, .40584515137739716691, .20778495500789846760};
    return k ? midpoint + ((k & 1) ? -half : half) * nodes[(k - 1) / 2] : midpoint;
}
static inline enum xc_status xc_gk15_reduce(const double *samples, ptrdiff_t stride, double half,
                                            double *value, double *error) {
    static const double wk[15] = {
        .20948214108472782801,  .022935322010529224964, .022935322010529224964,
        .063092092629978553291, .063092092629978553291, .10479001032225018384,
        .10479001032225018384,  .14065325971552591875,  .14065325971552591875,
        .16900472663926790283,  .16900472663926790283,  .19035057806478540991,
        .19035057806478540991,  .20443294007529889241,  .20443294007529889241};
    static const double wg[15] = {.41795918367346938776, 0, 0, .12948496616886969327,
                                  .12948496616886969327, 0, 0, .27970539148927666790,
                                  .27970539148927666790, 0, 0, .38183005050511894495,
                                  .38183005050511894495, 0, 0};
    double kronrod = xc_dot64(samples, stride, wk, 1, 15, NULL);
    double gauss = xc_dot64(samples, stride, wg, 1, 15, NULL), absolute = 0, deviation = 0;
    for (unsigned k = 0; k < 15; ++k) {
        double y = samples[(ptrdiff_t)k * stride];
        absolute += wk[k] * xc_fabs(y);
        deviation += wk[k] * xc_fabs(y - .5 * kronrod);
    }
    absolute *= xc_fabs(half);
    deviation *= xc_fabs(half);
    double estimate = xc_fabs((kronrod - gauss) * half);
    if (deviation && estimate) {
        double q = 200 * estimate / deviation;
        estimate = deviation * (q < 1 ? q * xc_sqrt(q) : 1);
    }
    if (absolute > DBL_MIN / (50 * DBL_EPSILON)) {
        double floor = 50 * DBL_EPSILON * absolute;
        if (estimate < floor)
            estimate = floor;
    }
    *value = kronrod * half;
    *error = estimate;
    return xc_finite(*value) && xc_finite(*error) ? XC_OK : XC_DOMAIN;
}
#endif
