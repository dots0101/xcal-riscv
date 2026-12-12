/* SPDX-License-Identifier: MIT */
#ifndef XC_ENCLOSURE_H
#define XC_ENCLOSURE_H
#include "xc_mp.h"

/* Directed-rounding endpoints. Successful certified operations enclose the
 * mathematical result, including arithmetic and truncation error. */
typedef struct {
    bf_t lower, upper;
} xc_mp_interval;
void xc_mp_interval_init(xc_mp_context *context, xc_mp_interval *value);
void xc_mp_interval_clear(xc_mp_interval *value);
int xc_mp_interval_parse(xc_mp_interval *value, const char *text, limb_t bits);
/* Decimal text rounded outward and checked by a directed parse-back. Release
 * the returned allocation with bf_free(value->ctx, text). NULL means failure. */
char *xc_enclosure_decimal(const bf_t *value, unsigned digits, int upper_bound);
/* Check the context's absolute/relative policy, including intervals parsed
 * back from a printed result. The full interval width is the error measure. */
int xc_enclosure_meets_accuracy(xc_mp_context *context, const xc_mp_interval *value, limb_t bits);

/* coefficients[k] must enclose f^(k)(x)/k! throughout x. Order zero is ordinary
 * interval evaluation. Return a nonzero error for an unproved domain. */
typedef int (*xc_taylor_function)(xc_mp_context *context, xc_mp_interval *coefficients,
                                  const xc_mp_interval *x, unsigned order, limb_t bits,
                                  void *user_data);

typedef struct {
    size_t panels, evaluations;
    unsigned order;
    limb_t working_bits;
    int unique_root;
} xc_enclosure_work;

/* Enclosed operations keep their input intervals for adaptive evaluation;
 * result storage must be distinct from inputs and endpoints.
 * Order zero evaluates f; order k evaluates its kth derivative. Accuracy is
 * checked after all arithmetic, with automatic working-precision increases. */
int xc_evaluate_enclosed(xc_mp_context *context, xc_mp_interval *result,
                         xc_taylor_function function, void *user_data, const xc_mp_interval *x,
                         unsigned derivative_order, limb_t bits, xc_enclosure_work *work);

int xc_integrate_enclosed(xc_mp_context *context, xc_mp_interval *result,
                          xc_taylor_function function, void *user_data, const bf_t *a,
                          const bf_t *b, limb_t bits, size_t maximum_panels,
                          xc_enclosure_work *work);
/* Decimal or otherwise uncertain endpoints must retain their enclosures. */
int xc_integrate_enclosed_bounds(xc_mp_context *context, xc_mp_interval *result,
                                 xc_taylor_function function, void *user_data,
                                 const xc_mp_interval *a, const xc_mp_interval *b, limb_t bits,
                                 size_t maximum_panels, xc_enclosure_work *work);
/* The callback must enclose a continuous function throughout [a,b]. Opposite
 * endpoint signs prove existence; an interval derivative excluding zero also
 * proves uniqueness. A failed derivative bound can still use bisection. */
int xc_root_enclosed(xc_mp_context *context, xc_mp_interval *result, xc_taylor_function function,
                     void *user_data, const bf_t *a, const bf_t *b, limb_t bits,
                     size_t maximum_iterations, xc_enclosure_work *work);
/* Cauchy principal value of numerator(x)/(x-pole), a < pole < b.
 * The numerator is differentiated through the same Taylor callback. No
 * user-supplied regularization formula or subtraction at the pole is needed. */
int xc_pv_enclosed(xc_mp_context *context, xc_mp_interval *result, xc_taylor_function numerator,
                   void *user_data, const xc_mp_interval *a, const xc_mp_interval *b,
                   const xc_mp_interval *pole, limb_t bits, size_t maximum_panels,
                   xc_enclosure_work *work);
#endif
