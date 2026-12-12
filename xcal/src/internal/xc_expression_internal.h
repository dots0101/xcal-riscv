/* SPDX-License-Identifier: MIT */
#ifndef XC_EXPRESSION_INTERNAL_H
#define XC_EXPRESSION_INTERNAL_H
#include "xc_expression.h"
enum { XC_EXPRESSION_MAX_NODES = 4096 };
enum {
    EX_NUMBER = 100,
    EX_X,
    EX_NEGATE,
    EX_PI,
    EX_E,
    EX_GAMMA,
    EX_LI,
    EX_ABS,
    EX_ROOTN,
    EX_CBRT,
    EX_SINC,
    EX_EXPREL
};
typedef struct {
    int operation, left, right, constant, degree;
    char *literal;
    bf_t value;
    limb_t cached_precision;
} expression_node;
struct xc_expression {
    xc_mp_context *owner;
    expression_node *nodes;
    size_t count, capacity;
    xc_mp_interval *point_values;
    limb_t point_precision;
    void *ball_values;
    limb_t ball_precision;
    void *analytic_values;
    int analytic_constants_valid;
};
int xc_expression_point(xc_mp_context *context, xc_mp_interval *result, const xc_mp_interval *x,
                        limb_t bits, xc_expression *expression);
void xc_expression_point_clear(xc_expression *expression);
void xc_expression_analytic_clear(xc_expression *expression);
xc_expression *xc_expression_symmetric_pair(const xc_expression *source);
/* 0 even, 1 odd, -1 unproved. Parity does not establish domain/convergence. */
int xc_expression_parity(const xc_expression *source);
xc_expression *xc_expression_weighted_piece(const xc_expression *source, int numerator,
                                            unsigned denominator, int other_numerator,
                                            unsigned other_denominator, int right, int split,
                                            int paired);
/* Factor x^(p/q)*(1-x)^(r/s) on (0,1). A null regular factor means that
 * no admissible fractional weight was proved. Never changes the source DAG. */
int xc_expression_endpoint_weights(const xc_expression *source, xc_expression **regular,
                                   int numerator[2], unsigned denominator[2]);
#endif
