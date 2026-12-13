/* SPDX-License-Identifier: MIT */
#ifndef XC_INTEGRATION_INTERNAL_H
#define XC_INTEGRATION_INTERNAL_H

#include "xc_expression_internal.h"
#include "xc_interval_internal.h"

/* Combine sequential work. Orders and precisions are peak values. */
static inline void xc_add_work(xc_enclosure_work *total, const xc_enclosure_work *part) {
    total->panels += part->panels;
    total->evaluations += part->evaluations;
    if (total->working_bits < part->working_bits)
        total->working_bits = part->working_bits;
    if (total->order < part->order)
        total->order = part->order;
}

/* XI_ANALYTIC_UNSUPPORTED leaves the ordinary integration path available. */
int xc_integrate_trig(xi *result, xc_expression *expression, const xi *a, const xi *b, limb_t bits,
                      size_t capacity, xi_precision p, xc_enclosure_work *work);

#endif
