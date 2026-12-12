/* SPDX-License-Identifier: MIT */
#ifndef XC_GAUSS_INTERNAL_H
#define XC_GAUSS_INTERNAL_H
#include "xc_ball_internal.h"
typedef struct xc_gauss_rule {
    struct xc_gauss_rule *next;
    unsigned points;
    limb_t bits;
    xc_ball *node, *weight;
    xc_mp_interval error_factor;
    xc_ball values[];
} xc_gauss_rule;
const xc_gauss_rule *xc_gauss_get(xc_mp_context *context, unsigned points, limb_t bits);
struct xc_expression;
int xc_expression_gauss_sum(xi *out, const xi *midpoint, const xi *half, const xc_gauss_rule *rule,
                            xi_precision p, struct xc_expression *expression, size_t *evaluations);
void xc_gauss_clear(xc_mp_context *context);
#endif
