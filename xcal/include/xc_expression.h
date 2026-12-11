/* SPDX-License-Identifier: MIT */
#ifndef XC_EXPRESSION_H
#define XC_EXPRESSION_H
#include "xc_mp.h"
#include "xc_enclosure.h"

/* A reusable real expression in x. Decimal constants are parsed directly at
 * the requested precision, without a binary64 intermediate. The owner context
 * must outlive the expression. No expression text is executed as C or Python. */
typedef struct xc_expression xc_expression;
xc_expression *xc_expression_create(xc_mp_context *owner, const char *text, size_t *error_offset);
void xc_expression_destroy(xc_expression *expression);
int xc_expression_eval(xc_mp_context *context, bf_t *result, const bf_t *x, limb_t precision,
                       void *expression);
int xc_expression_taylor(xc_mp_context *context, xc_mp_interval *coefficients,
                         const xc_mp_interval *x, unsigned order, limb_t bits, void *expression);
/* Finite and improper integration with automatically proved endpoint/tail
 * majorants. Infinite endpoints use intervals whose two bounds are +/-Inf.
 * XC_MP_NO_TAIL_BOUND means this expression's tail has not been proved. */
int xc_expression_integrate_enclosed(xc_mp_context *context, xc_mp_interval *result,
                                     xc_expression *expression, const xc_mp_interval *a,
                                     const xc_mp_interval *b, limb_t bits, size_t maximum_panels,
                                     xc_enclosure_work *work);
/* Symmetric limit at infinity: lim_R integral[-R,R] f(x) dx. Interior poles
 * are not silently interpreted as principal values; use xc_pv_enclosed there. */
int xc_expression_infinity_pv_enclosed(xc_mp_context *context, xc_mp_interval *result,
                                       xc_expression *expression, limb_t bits,
                                       size_t maximum_panels, xc_enclosure_work *work);
#endif
