/* SPDX-License-Identifier: MIT
 * Table reduction for logarithms. The table is made with directed libbf calls;
 * the residual uses 2*atanh(q), with an explicit positive geometric tail.
 * No table entry or convergence estimate is assumed exact.
 */
#include "xc_interval_internal.h"
#include <stdlib.h>

typedef struct {
    xi logarithm[33];
    limb_t precision[33];
} elementary_cache;

static elementary_cache *get_cache(xc_mp_context *context) {
    elementary_cache *cache = context->elementary_cache;
    if (!cache) {
        cache = calloc(1, sizeof(*cache));
        if (!cache)
            return NULL;
        for (unsigned i = 0; i < 33; ++i)
            xc_mp_interval_init(context, cache->logarithm + i);
        context->elementary_cache = cache;
    }
    return cache;
}
void xi_elementary_clear(xc_mp_context *context) {
    elementary_cache *cache = context->elementary_cache;
    if (!cache)
        return;
    for (unsigned i = 0; i < 33; ++i)
        xc_mp_interval_clear(cache->logarithm + i);
    free(cache);
    context->elementary_cache = NULL;
}
static int log_constant(xi *result, unsigned numerator, xi_precision p) {
    elementary_cache *cache = get_cache(p.context);
    if (!cache)
        return BF_ST_MEM_ERROR;
    unsigned index = numerator - 32;
    if (cache->precision[index] < p.bits) {
        cache->precision[index] = 0;
        bf_t input;
        bf_init(&p.context->bf, &input);
        int s = bf_set_ui(&input, numerator);
        s |= bf_mul_2exp(&input, -5, BF_PREC_INF, BF_RNDN);
        s |= bf_log(&cache->logarithm[index].lower, &input, p.bits, BF_RNDD);
        s |= bf_log(&cache->logarithm[index].upper, &input, p.bits, BF_RNDU);
        bf_delete(&input);
        if (s & ~BF_ST_INEXACT)
            return s & ~BF_ST_INEXACT;
        cache->precision[index] = p.bits;
    }
    int s = xi_set(result, cache->logarithm + index);
    s |= (bf_round(&result->lower, p.bits, BF_RNDD) | bf_round(&result->upper, p.bits, BF_RNDU)) &
         ~BF_ST_INEXACT;
    return s;
}

static int log_residual(xi *result, const xi *q, xi_precision p) {
    if (bf_is_zero(&q->upper))
        return xi_integer(result, 0);
    unsigned terms = (unsigned)((p.bits + 8) / (2 * (limb_t)-q->upper.expn) + 1);
    bf_t square, power, term, sum, denominator, error, tail, width;
    bf_t *v[] = {&square, &power, &term, &sum, &denominator, &error, &tail, &width};
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        bf_init(&p.context->bf, v[i]);
    int s = bf_mul(&square, &q->lower, &q->lower, p.bits, BF_RNDN) | bf_set(&power, &q->lower) |
            bf_set(&sum, &q->lower);
    for (unsigned k = 1; k < terms && !(s & ~BF_ST_INEXACT); ++k) {
        s |= bf_mul(&power, &power, &square, p.bits, BF_RNDN);
        s |= bf_set_ui(&denominator, 2 * k + 1);
        s |= bf_div(&term, &power, &denominator, p.bits, BF_RNDN);
        s |= bf_add(&sum, &sum, &term, p.bits, BF_RNDN);
    }
    s |= bf_mul_2exp(&sum, 1, BF_PREC_INF, BF_RNDN);
    /* Positive terms have no cancellation. Each term passes through at most
     * 3N roundings; with u=2^-p and 3Nu<1/2, its relative error is <=6Nu.
     * The sum is <=2q, so 64N*u*q bounds the error after multiplying by two.
     * The input interval adds <=3*width(q), since 2/(1-q^2)<3.
     * Finally 4*q^(2N+1) <= q*2^(2+2N*exp(q)) bounds the omitted tail. */
    s |= bf_mul_ui(&error, &q->upper, 64 * terms, p.bits, BF_RNDU);
    s |= bf_mul_2exp(&error, -(slimb_t)p.bits, p.bits, BF_RNDU);
    s |= bf_sub(&width, &q->upper, &q->lower, p.bits, BF_RNDU);
    s |= bf_mul_ui(&width, &width, 3, p.bits, BF_RNDU);
    s |= bf_add(&error, &error, &width, p.bits, BF_RNDU);
    s |= bf_set(&tail, &q->upper);
    s |= bf_mul_2exp(&tail, 2 + 2 * (slimb_t)terms * q->upper.expn, p.bits, BF_RNDU);
    s |= bf_add(&error, &error, &tail, p.bits, BF_RNDU);
    s |= bf_sub(&result->lower, &sum, &error, p.bits, BF_RNDD);
    s |= bf_add(&result->upper, &sum, &error, p.bits, BF_RNDU);
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        bf_delete(v[i]);
    return s & ~BF_ST_INEXACT;
}

int xi_log_reduced(xi *result, const xi *input, xi_precision p, int *used) {
    *used = 0;
    if (p.bits < 32 || p.bits > 1536 || !xi_valid(input) || input->lower.sign ||
        bf_is_zero(&input->lower))
        return 0;
    xi normalized, constant, q, term, sum, log2;
    xi *v[] = {&normalized, &constant, &q, &term, &sum, &log2};
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_init(p.context, v[i]);
    slimb_t exponent = input->lower.expn - 1;
    int s = xi_set(&normalized, input);
    if (!s)
        s = (bf_mul_2exp(&normalized.lower, -exponent, p.bits, BF_RNDD) |
             bf_mul_2exp(&normalized.upper, -exponent, p.bits, BF_RNDU)) &
            ~BF_ST_INEXACT;
    int index = 0;
    if (!s)
        s = bf_set(&term.lower, &normalized.lower);
    if (!s)
        s = bf_mul_2exp(&term.lower, 5, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_get_int32(&index, &term.lower, 0);
    if (!s && index >= 32 && index < 64) {
        s = xi_integer(&constant, index);
        if (!s)
            s = xi_scale(&constant, &constant, 1, 32, p);
        if (!s)
            s = xi_sub(&q, &normalized, &constant, p) | xi_add(&term, &normalized, &constant, p);
        if (!s)
            s = xi_div(&q, &q, &term, p);
        /* Wide intervals use the ordinary monotone evaluator. */
        if (!s && !q.lower.sign && (bf_is_zero(&q.upper) || q.upper.expn <= -5)) {
            *used = 1;
            s = log_residual(&sum, &q, p);
            if (!s)
                s = log_constant(&constant, (unsigned)index, p);
            if (!s)
                s = xi_add(&sum, &sum, &constant, p);
            if (!s && exponent) {
                s = log_constant(&log2, 64, p);
                if (!s)
                    s = xi_scale(&log2, &log2, exponent, 1, p);
                if (!s)
                    s = xi_add(&sum, &sum, &log2, p);
            }
            if (!s)
                s = xi_set(result, &sum);
        }
    }
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

/* Rectangular splitting evaluates N Taylor terms with about sqrt(N) full
 * products. Factorial ratios within each block fit in a 64-bit integer. */
static int exp_residual(xi *result, const xi *q, xi_precision p) {
    if (bf_is_zero(&q->upper) || q->upper.expn < -(slimb_t)p.bits - 2) {
        /* 1 <= exp(q) <= 1+2q; avoid forming irrelevant tiny powers. */
        int s = bf_set_ui(&result->lower, 1) | bf_set(&result->upper, &q->upper);
        s |= bf_mul_2exp(&result->upper, 1, p.bits, BF_RNDU);
        s |= bf_add_si(&result->upper, &result->upper, 1, p.bits, BF_RNDU);
        return s & ~BF_ST_INEXACT;
    }
    unsigned block = p.bits < 320 ? 4 : 6, terms = 0, tail_bits = 0;
    do {
        ++terms;
        unsigned k = terms, log = 0;
        while (k >>= 1)
            ++log;
        tail_bits += 4 + log;
    } while (tail_bits < p.bits + 16 || terms % block);
    bf_t powers[7], sum, polynomial, term, integer, error, width, tail;
    bf_t *v[] = {&sum, &polynomial, &term, &integer, &error, &width, &tail};
    for (unsigned i = 0; i <= block; ++i)
        bf_init(&p.context->bf, powers + i);
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        bf_init(&p.context->bf, v[i]);
    int s = bf_set_ui(powers, 1);
    for (unsigned i = 1; i <= block; ++i)
        s |= bf_mul(powers + i, powers + i - 1, &q->lower, p.bits, BF_RNDN);
    for (unsigned b = terms / block; b-- > 0 && !(s & ~BF_ST_INEXACT);) {
        uint64_t weight = 1;
        bf_set_zero(&polynomial, 0);
        for (unsigned j = block; j-- > 0;) {
            s |= bf_mul_ui(&term, powers + j, weight, p.bits, BF_RNDN);
            s |= bf_add(&polynomial, &polynomial, &term, p.bits, BF_RNDN);
            if (j)
                weight *= b * block + j;
        }
        if (b + 1 < terms / block) {
            uint64_t divisor = 1;
            for (unsigned j = 0; j < block; ++j)
                divisor *= (b + 1) * block + j;
            s |= bf_set_ui(&integer, divisor);
            s |= bf_div(&sum, &sum, &integer, p.bits, BF_RNDN);
            s |= bf_mul(&sum, &sum, powers + block, p.bits, BF_RNDN);
            s |= bf_add(&sum, &sum, &polynomial, p.bits, BF_RNDN);
        } else
            s |= bf_set(&sum, &polynomial);
    }
    unsigned factorial = 1;
    for (unsigned j = 2; j < block; ++j)
        factorial *= j;
    s |= bf_set_ui(&integer, factorial);
    s |= bf_div(&sum, &sum, &integer, p.bits, BF_RNDN);
    /* For 0<=q<=1/16, the positive polynomial is <2. Every term has at
     * most 4N rounded operations on its path. With u=2^-p, gamma_(4N)
     * <8Nu, hence 64Nu bounds the absolute rounding error generously.
     * Input uncertainty contributes <2*width(q). The omitted tail is
     * <2/(16^N*N!) <= 2^(1-tail_bits). */
    s |= bf_set_ui(&error, 64 * terms);
    s |= bf_mul_2exp(&error, -(slimb_t)p.bits, BF_PREC_INF, BF_RNDN);
    s |= bf_sub(&width, &q->upper, &q->lower, p.bits, BF_RNDU);
    s |= bf_mul_2exp(&width, 1, p.bits, BF_RNDU);
    s |= bf_add(&error, &error, &width, p.bits, BF_RNDU);
    s |= bf_set_ui(&tail, 1);
    s |= bf_mul_2exp(&tail, 1 - (slimb_t)tail_bits, BF_PREC_INF, BF_RNDN);
    s |= bf_add(&error, &error, &tail, p.bits, BF_RNDU);
    s |= bf_sub(&result->lower, &sum, &error, p.bits, BF_RNDD);
    s |= bf_add(&result->upper, &sum, &error, p.bits, BF_RNDU);
    for (unsigned i = 0; i <= block; ++i)
        bf_delete(powers + i);
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        bf_delete(v[i]);
    return s & ~BF_ST_INEXACT;
}

static int exp_exponent_hint(const bf_t *x) {
    if (bf_is_zero(x) || x->expn < 0)
        return 0;
    /* |x| < 2^20 here. Thirty leading input bits and a fixed-point 1/log(2)
     * give the small integer quotient without a full-precision division.
     * The interval subtraction below, rather than this hint, proves the
     * reduced argument lies in [0,1]. */
    uint64_t leading = x->tab[x->len - 1] >> 2;
    uint64_t product = leading * UINT64_C(3098164009);
    int exponent = (int)(product >> (61 - x->expn));
    return x->sign ? -exponent : exponent;
}
int xi_exp_reduced(xi *result, const xi *input, xi_precision p, int *used) {
    *used = 0;
    if (p.bits < 192 || p.bits > 1536 || !xi_valid(input) ||
        (!bf_is_zero(&input->lower) && input->lower.expn > 20) ||
        (!bf_is_zero(&input->upper) && input->upper.expn > 20))
        return 0;
    limb_t output_bits = p.bits;
    p.bits += 32;
    xi log2, q, multiple, one, value;
    xi *v[] = {&log2, &q, &multiple, &one, &value};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int exponent = exp_exponent_hint(&input->lower);
    int s = log_constant(&log2, 64, p) | xi_integer(&one, 1);
    if (!s)
        s = xi_scale(&multiple, &log2, exponent, 1, p);
    if (!s)
        s = xi_sub(&q, input, &multiple, p);
    for (unsigned correction = 0; correction < 2 && !s && q.lower.sign && !bf_is_zero(&q.lower);
         ++correction) {
        --exponent;
        s = xi_add(&q, &q, &log2, p);
    }
    if (!s && !q.lower.sign && bf_cmp(&q.upper, &one.lower) > 0) {
        ++exponent;
        s = xi_sub(&q, &q, &log2, p);
    }
    if (!s && !q.lower.sign && bf_cmp(&q.upper, &one.lower) <= 0) {
        *used = 1;
        s = xi_scale(&q, &q, 1, 16, p);
        if (!s)
            s = exp_residual(&value, &q, p);
        for (unsigned i = 0; i < 4 && !s; ++i)
            s = xi_mul(&value, &value, &value, p);
        if (!s)
            s = (bf_mul_2exp(&value.lower, exponent, output_bits, BF_RNDD) |
                 bf_mul_2exp(&value.upper, exponent, output_bits, BF_RNDU)) &
                ~BF_ST_INEXACT;
        if (!s)
            s = xi_set(result, &value);
    }
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
