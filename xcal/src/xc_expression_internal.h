/* SPDX-License-Identifier: MIT */
#ifndef XC_EXPRESSION_INTERNAL_H
#define XC_EXPRESSION_INTERNAL_H
#include "xc_expression.h"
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
};
xc_expression *xc_expression_symmetric_pair(const xc_expression *source);
#endif
