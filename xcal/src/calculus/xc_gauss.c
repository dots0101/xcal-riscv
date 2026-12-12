/* SPDX-License-Identifier: MIT */
#include "xc_gauss_internal.h"
#include "xc_interval_internal.h"
#include "xc_gauss_tables.h"
#include <stdlib.h>
#include <string.h>

static int dyadic_bin(xi *value, const uint32_t *lower, unsigned source_bits, limb_t precision,
                      xc_mp_context *context) {
    unsigned bits = ((unsigned)precision + 63) / 32 * 32;
    if (bits > source_bits)
        bits = source_bits;
    lower += (source_bits - bits) / 32;
    bf_t unit;
    bf_init(&context->bf, &unit);
    /* Keep only the leading fractional limbs. The omitted suffix and the
     * certified table width are enclosed by one unit at this truncation. */
    int s = bf_resize(&value->lower, bits / 32) ? BF_ST_MEM_ERROR : 0;
    if (!s) {
        memcpy(value->lower.tab, lower, bits / 8);
        value->lower.sign = 0;
        value->lower.expn = 0;
        s = bf_normalize_and_round(&value->lower, BF_PREC_INF, BF_RNDN);
    }
    s |= bf_set_ui(&unit, 1);
    s |= bf_mul_2exp(&unit, -(slimb_t)bits, BF_PREC_INF, BF_RNDN);
    s |= bf_add(&value->upper, &value->lower, &unit, BF_PREC_INF, BF_RNDN);
    bf_delete(&unit);
    return s;
}
static void rule_free(xc_gauss_rule *rule) {
    for (unsigned i = 0; i < rule->points / 2; ++i) {
        bf_delete(&rule->node[i].midpoint);
        bf_delete(&rule->weight[i].midpoint);
    }
    xc_mp_interval_clear(&rule->error_factor);
    free(rule);
}
static int load_value(xc_ball *value, const uint32_t *limbs, unsigned source_bits, xi_precision p) {
    xi interval;
    xc_mp_interval_init(p.context, &interval);
    int status = dyadic_bin(&interval, limbs, source_bits, p.bits, p.context);
    if (!status)
        status = (bf_round(&interval.lower, p.bits, BF_RNDD) |
                  bf_round(&interval.upper, p.bits, BF_RNDU)) &
                 ~BF_ST_INEXACT;
    if (!status)
        status = xc_ball_import(value, &interval, p);
    xc_mp_interval_clear(&interval);
    return status;
}
const xc_gauss_rule *xc_gauss_get(xc_mp_context *context, unsigned points, limb_t bits) {
    for (xc_gauss_rule *r = context->gauss_cache; r; r = r->next)
        if (r->points == points && r->bits == bits)
            return r;
    const xc_gauss_table *table = NULL;
    for (unsigned i = 0; i < sizeof(xc_gauss_tables) / sizeof(*xc_gauss_tables); ++i)
        if (xc_gauss_tables[i].points == points)
            table = xc_gauss_tables + i;
    if (!table)
        return NULL;
    xc_gauss_rule *rule = malloc(sizeof(*rule) + points * sizeof(xc_ball));
    if (!rule)
        return NULL;
    rule->points = points;
    rule->bits = bits;
    rule->node = rule->values;
    rule->weight = rule->values + points / 2;
    xc_mp_interval_init(context, &rule->error_factor);
    for (unsigned i = 0; i < points / 2; ++i) {
        bf_init(&context->bf, &rule->node[i].midpoint);
        bf_init(&context->bf, &rule->weight[i].midpoint);
    }
    /* Nodes and weights are immutable at this precision. Cache the format
     * consumed by quadrature, eliminating conversion on every panel without
     * retaining a second copy of their high-precision endpoints. */
    xi_precision p = {context, bits};
    int s = 0;
    for (unsigned i = 0; i < points / 2 && !s; ++i) {
        s = load_value(rule->node + i, table->nodes[i], XC_GAUSS_NODE_BITS, p);
        if (!s)
            s = load_value(rule->weight + i, table->weights[i], XC_GAUSS_WEIGHT_BITS, p);
    }
    xi denominator, one;
    xc_mp_interval_init(context, &denominator);
    xc_mp_interval_init(context, &one);
    if (!s)
        s = xc_mp_interval_parse(&denominator, table->binomial, p.bits) | xi_integer(&one, 1);
    if (!s)
        s = xi_mul(&denominator, &denominator, &denominator, p);
    if (!s)
        s = xi_scale(&denominator, &denominator, 2 * points + 1, 1, p);
    if (!s)
        s = xi_div(&rule->error_factor, &one, &denominator, p);
    xc_mp_interval_clear(&denominator);
    xc_mp_interval_clear(&one);
    if (s) {
        rule_free(rule);
        return NULL;
    }
    rule->next = context->gauss_cache;
    context->gauss_cache = rule;
    return rule;
}
void xc_gauss_clear(xc_mp_context *context) {
    xc_gauss_rule *rule = context->gauss_cache;
    while (rule) {
        xc_gauss_rule *next = rule->next;
        rule_free(rule);
        rule = next;
    }
    context->gauss_cache = NULL;
}
