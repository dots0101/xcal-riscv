/* SPDX-License-Identifier: MIT */
#ifndef XC_GAUSS_INTERNAL_H
#define XC_GAUSS_INTERNAL_H
#include "xc_enclosure.h"
typedef struct xc_gauss_rule {
    struct xc_gauss_rule *next;
    unsigned points;
    limb_t bits;
    xc_mp_interval node[128], weight[128], error_factor;
} xc_gauss_rule;
const xc_gauss_rule *xc_gauss_get(xc_mp_context *context, unsigned points, limb_t bits);
void xc_gauss_clear(xc_mp_context *context);
#endif
