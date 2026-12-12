/* SPDX-License-Identifier: MIT */
#ifndef XC_BALL_INTERNAL_H
#define XC_BALL_INTERNAL_H
#include "xc_interval_internal.h"

typedef struct {
    uint32_t mantissa;
    int64_t exponent; /* value = mantissa * 2^exponent; mantissa 0 denotes zero */
} xc_magnitude;

typedef struct {
    bf_t midpoint;
    xc_magnitude radius;
} xc_ball;

/* Import into an initialized ball. The lower endpoint becomes the midpoint;
 * the outward radius encloses the full interval. */
int xc_ball_import(xc_ball *out, const xi *a, xi_precision p);
int xc_ball_export(xi *out, const xc_ball *a, xi_precision p);
#endif
