/* SPDX-License-Identifier: MIT */
#ifndef XC_INTERVAL_INTERNAL_H
#define XC_INTERVAL_INTERNAL_H
#include "xc_enclosure.h"
typedef xc_mp_interval xi;
typedef struct {
    xc_mp_context *context;
    limb_t bits;
} xi_precision;
int xc_interval_operation(xi *r, const xi *a, const xi *b, int operation, xi_precision p);
int xi_valid(const xi *a);
int xi_zero_in(const xi *a);
int xi_set(xi *r, const xi *a);
int xi_point(xi *r, const bf_t *a);
int xi_integer(xi *r, int64_t a);
int xi_neg(xi *r, const xi *a);
int xi_add(xi *r, const xi *a, const xi *b, xi_precision p);
int xi_sub(xi *r, const xi *a, const xi *b, xi_precision p);
int xi_mul(xi *r, const xi *a, const xi *b, xi_precision p);
int xi_pow_ui(xi *r, const xi *a, unsigned exponent, xi_precision p);
/* Private primitive endpoint operation; exact zero uses its right-hand limit. */
int xi_xlog_power(xi *r, const xi *a, const xi *power, xi_precision p);
int xi_div(xi *r, const xi *a, const xi *b, xi_precision p);
int xi_scale(xi *r, const xi *a, int64_t numerator, uint64_t denominator, xi_precision p);
int xi_sqrt(xi *r, const xi *a, xi_precision p);
int xi_exp(xi *r, const xi *a, xi_precision p);
int xi_log(xi *r, const xi *a, xi_precision p);
int xi_log_reduced(xi *r, const xi *a, xi_precision p, int *used);
int xi_exp_reduced(xi *r, const xi *a, xi_precision p, int *used);
void xi_elementary_clear(xc_mp_context *context);
int xi_atan(xi *r, const xi *a, xi_precision p);
int xi_atan_reduced(xi *r, const xi *a, xi_precision p, int *used);
int xi_atan_series(xi *r, const xi *a, xi_precision p);
int xi_exp_series(xi *r, const xi *a, xi_precision p);
int xi_asin(xi *r, const xi *a, xi_precision p);
int xi_acos(xi *r, const xi *a, xi_precision p);
int xi_asinh(xi *r, const xi *a, xi_precision p);
int xi_sin_cos(xi *r, const xi *a, int cosine, xi_precision p);
int xi_width(bf_t *r, const xi *a, xi_precision p);
int xi_midpoint(bf_t *r, const xi *a, xi_precision p);
int xi_magnitude(bf_t *r, const xi *a);
int xi_narrow_enough(const xi *value, limb_t requested, xi_precision p);
/* A nonzero endpoint minus a very small tail cutoff needs extra coordinate
 * bits. Keep this arithmetic precision separate from the requested accuracy. */
int xi_integrate_bounds(xc_mp_context *context, xi *result, xc_taylor_function function, void *data,
                        const xi *a, const xi *b, limb_t bits, size_t capacity, limb_t minimum_bits,
                        xc_enclosure_work *work);
int xi_gamma(xi *r, xi_precision p);
int xi_entire_coefficients(xc_mp_context *context, xi *r, const xi *x, unsigned order, limb_t bits,
                           void *sinc_mode);
int xi_li(xi *r, const xi *x, xi_precision p);
int xi_erf(xi *r, const xi *x, xi_precision p);
int xi_exp_moment(xi *r, const xi *x, const xi *power, xi_precision p);
struct xc_expression;
#define XI_ANALYTIC_UNSUPPORTED (1 << 26)
int xc_expression_gauss_remainder(xi *bound, unsigned *points, const xi *domain,
                                  unsigned taylor_order, limb_t target_bits, const bf_t *budget,
                                  size_t budget_parts, xi_precision p,
                                  struct xc_expression *expression);
#endif
