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
    EX_EXPREL,
    EX_ERF,        /* Private Gaussian primitive; evaluated at endpoints only. */
    EX_XLOG_POWER, /* Continuous endpoint value x*log(x)^n, n a positive integer. */
    EX_EXP_MOMENT  /* Primitive of x^n*exp(x), n a nonnegative integer. */
};
typedef struct {
    int operation, left, right, constant, degree;
    /* Possible signs on all real inputs. Zero means no domain proof. */
    unsigned real_signs;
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
    struct xc_expression *primitive;
    struct xc_expression *primitive_domain;
    int primitive_attempted;
};
int xc_expression_point(xc_mp_context *context, xc_mp_interval *result, const xc_mp_interval *x,
                        limb_t bits, xc_expression *expression);
void xc_expression_point_clear(xc_expression *expression);
void xc_expression_analytic_clear(xc_expression *expression);
/* A cached elementary primitive, or NULL when the rule set cannot prove one. */
xc_expression *xc_expression_primitive(xc_expression *expression);
/* If successful, the caller owns both the substituted kernel and the
 * optional affine weight. The return value is the original sin/cos factor. */
int xc_expression_trig_kernel(const xc_expression *source, xc_expression **kernel,
                              xc_expression **weight);
xc_expression *xc_expression_symmetric_pair(const xc_expression *source);
/* 0 even, 1 odd, -1 unproved. Parity does not establish domain/convergence. */
int xc_expression_parity(const xc_expression *source);
xc_expression *xc_expression_without_odd_terms(const xc_expression *source);
/* A log(x) or log(1-x) factor needing an improper endpoint after mapping. */
int xc_expression_endpoint_log(const xc_expression *source);
xc_expression *xc_expression_weighted_piece(const xc_expression *source, int numerator,
                                            unsigned denominator, int other_numerator,
                                            unsigned other_denominator, int right, int split,
                                            int paired);
/* Factor x^(p/q)*(1-x)^(r/s) on (0,1). A null regular factor means that
 * no admissible fractional weight was proved. Never changes the source DAG. */
int xc_expression_endpoint_weights(const xc_expression *source, xc_expression **regular,
                                   int numerator[2], unsigned denominator[2]);
#endif
