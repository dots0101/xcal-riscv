/* SPDX-License-Identifier: MIT
 * Structural absolute-integrability certificates. Bounds hold over an entire
 * unbounded interval; sampled decay is never treated as a tail proof.
 */
#include "xc_expression_internal.h"
#include "xc_interval_internal.h"
#include <stdlib.h>
#include <stdarg.h>
#include <stdio.h>

enum { POLY_DEGREE = 32, POLY_SIZE = 2 * POLY_DEGREE + 1 };
typedef struct {
    xi coefficient[POLY_SIZE];
} polynomial;
typedef struct {
    xc_expression *expression;
    xi_precision precision;
    const xi *shift;
    int direction, reciprocal;
} tail_context;
typedef struct {
    xi amplitude, rate;
    bf_t power;
    unsigned degree;
} envelope;

static int zero(const xi *x) { return bf_is_zero(&x->lower) && bf_is_zero(&x->upper); }
static int positive(const xi *x) { return !x->lower.sign && !bf_is_zero(&x->lower); }
static int negative(const xi *x) { return x->upper.sign && !bf_is_zero(&x->upper); }
static polynomial *poly_new(xc_mp_context *context) {
    polynomial *p = malloc(sizeof(*p));
    if (p)
        for (unsigned i = 0; i < POLY_SIZE; ++i)
            xc_mp_interval_init(context, p->coefficient + i);
    return p;
}
static void poly_free(polynomial *p) {
    if (!p)
        return;
    for (unsigned i = 0; i < POLY_SIZE; ++i)
        xc_mp_interval_clear(p->coefficient + i);
    free(p);
}
static int poly_degree(const polynomial *p) {
    for (int i = POLY_SIZE - 1; i >= 0; --i)
        if (!zero(p->coefficient + i))
            return i - POLY_DEGREE;
    return 0;
}
static int poly_constant(const polynomial *p) {
    for (unsigned i = 0; i < POLY_SIZE; ++i)
        if (i != POLY_DEGREE && !zero(p->coefficient + i))
            return 0;
    return 1;
}
static int poly_copy(polynomial *r, const polynomial *a) {
    int s = 0;
    for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
        s = xi_set(r->coefficient + i, a->coefficient + i);
    return s;
}
static int poly_multiply(polynomial *r, const polynomial *a, const polynomial *b, xi_precision p) {
    polynomial *t = poly_new(p.context);
    if (!t)
        return BF_ST_MEM_ERROR;
    xi term;
    xc_mp_interval_init(p.context, &term);
    int s = 0;
    for (int i = 0; i < POLY_SIZE && !s; ++i)
        if (!zero(a->coefficient + i))
            for (int j = 0; j < POLY_SIZE && !s; ++j)
                if (!zero(b->coefficient + j)) {
                    int k = i + j - POLY_DEGREE;
                    if (k < 0 || k >= POLY_SIZE) {
                        s = XC_MP_NO_TAIL_BOUND;
                        break;
                    }
                    s = xi_mul(&term, a->coefficient + i, b->coefficient + j, p);
                    if (!s)
                        s = xi_add(t->coefficient + k, t->coefficient + k, &term, p);
                }
    if (!s)
        s = poly_copy(r, t);
    xc_mp_interval_clear(&term);
    poly_free(t);
    return s;
}
static int constant_integer(const xi *x, int *n, xi_precision p) {
    if (bf_cmp(&x->lower, &x->upper))
        return XC_MP_NO_TAIL_BOUND;
    bf_t integer;
    bf_init(&p.context->bf, &integer);
    int s = bf_get_int32(n, &x->lower, 0);
    bf_set_si(&integer, *n);
    if (s || bf_cmp(&integer, &x->lower))
        s = XC_MP_NO_TAIL_BOUND;
    bf_delete(&integer);
    return s;
}
static int poly_power(polynomial *r, polynomial *a, int n, xi_precision p) {
    if (n < 0) {
        int index = -1;
        for (int i = 0; i < POLY_SIZE; ++i)
            if (!zero(a->coefficient + i)) {
                if (index >= 0)
                    return XC_MP_NO_TAIL_BOUND;
                index = i;
            }
        if (index < 0)
            return XC_MP_NO_TAIL_BOUND;
        xi inverse, one;
        xc_mp_interval_init(p.context, &inverse);
        xc_mp_interval_init(p.context, &one);
        int s = xi_integer(&one, 1);
        if (!s)
            s = xi_div(&inverse, &one, a->coefficient + index, p);
        if (!s)
            s = xi_integer(a->coefficient + index, 0);
        if (!s)
            s = xi_set(a->coefficient + 2 * POLY_DEGREE - index, &inverse);
        xc_mp_interval_clear(&inverse);
        xc_mp_interval_clear(&one);
        if (s)
            return s;
        n = -n;
    }
    if (n > 2 * POLY_DEGREE)
        return XC_MP_NO_TAIL_BOUND;
    int s = xi_integer(r->coefficient + POLY_DEGREE, 1);
    while (n && !s) {
        if (n & 1)
            s = poly_multiply(r, r, a, p);
        n >>= 1;
        if (n && !s)
            s = poly_multiply(a, a, a, p);
    }
    return s;
}
static int poly_extract(polynomial *r, int index, tail_context c) {
    expression_node *node = c.expression->nodes + index;
    xi *constant = r->coefficient + POLY_DEGREE;
    if (node->operation == EX_X) {
        int s = c.shift ? xi_set(constant, c.shift) : xi_integer(constant, 0);
        return s | xi_integer(r->coefficient + POLY_DEGREE + (c.reciprocal ? -1 : 1), c.direction);
    }
    if (node->operation == EX_NUMBER)
        return xc_mp_interval_parse(constant, node->literal, c.precision.bits);
    if (node->operation == EX_PI)
        return (bf_const_pi(&constant->lower, c.precision.bits, BF_RNDD) |
                bf_const_pi(&constant->upper, c.precision.bits, BF_RNDU)) &
               ~BF_ST_INEXACT;
    if (node->operation == EX_GAMMA)
        return xi_gamma(constant, c.precision);
    if (node->operation == EX_E) {
        int s = xi_integer(constant, 1);
        return s ? s : xi_exp(constant, constant, c.precision);
    }
    if (node->operation != EX_NEGATE && node->operation != XCMP_ADD &&
        node->operation != XCMP_SUB && node->operation != XCMP_MUL && node->operation != XCMP_DIV &&
        node->operation != XCMP_POW)
        return XC_MP_NO_TAIL_BOUND;
    polynomial *a = poly_new(c.precision.context), *b = poly_new(c.precision.context);
    int s = (!a || !b) ? BF_ST_MEM_ERROR : poly_extract(a, node->left, c);
    if (!s && node->right >= 0)
        s = poly_extract(b, node->right, c);
    if (!s)
        switch (node->operation) {
        case EX_NEGATE:
            for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
                s = xi_neg(r->coefficient + i, a->coefficient + i);
            break;
        case XCMP_ADD:
        case XCMP_SUB:
            for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
                s = node->operation == XCMP_ADD ? xi_add(r->coefficient + i, a->coefficient + i,
                                                         b->coefficient + i, c.precision)
                                                : xi_sub(r->coefficient + i, a->coefficient + i,
                                                         b->coefficient + i, c.precision);
            break;
        case XCMP_MUL:
            s = poly_multiply(r, a, b, c.precision);
            break;
        case XCMP_DIV: {
            polynomial *inverse = poly_new(c.precision.context);
            s = inverse ? poly_power(inverse, b, -1, c.precision) : BF_ST_MEM_ERROR;
            if (!s)
                s = poly_multiply(r, a, inverse, c.precision);
            poly_free(inverse);
            break;
        }
        case XCMP_POW: {
            int n = 0;
            s = poly_constant(b) ? constant_integer(b->coefficient + POLY_DEGREE, &n, c.precision)
                                 : (int)XC_MP_NO_TAIL_BOUND;
            if (!s && (n < -2 * POLY_DEGREE || n > 2 * POLY_DEGREE))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = poly_power(r, a, n, c.precision);
            break;
        }
        default:
            s = XC_MP_NO_TAIL_BOUND;
            break;
        }
    poly_free(a);
    poly_free(b);
    return s;
}
static int power_real(xi *r, const xi *a, const bf_t *exponent, xi_precision p) {
    xi power;
    xc_mp_interval_init(p.context, &power);
    int s = xi_point(&power, exponent);
    if (!s)
        s = xi_log(r, a, p);
    if (!s)
        s = xi_mul(r, r, &power, p);
    if (!s)
        s = xi_exp(r, r, p);
    xc_mp_interval_clear(&power);
    return s;
}
/* Range of a Laurent polynomial with no positive powers on [R,infinity).
 * Negative powers lie in [0,R^k]; coefficient signs are retained. */
static int bounded_polynomial(xi *r, int index, const xi *radius, tail_context c) {
    xi_precision p = c.precision;
    polynomial *poly = poly_new(p.context);
    if (!poly)
        return BF_ST_MEM_ERROR;
    xi factor, term, one;
    xi *v[] = {&factor, &term, &one};
    for (unsigned i = 0; i < 3; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = poly_extract(poly, index, c);
    if (!s && poly_degree(poly) > 0)
        s = XC_MP_NO_TAIL_BOUND;
    if (!s)
        s = xi_set(r, poly->coefficient + POLY_DEGREE) | xi_integer(&one, 1);
    for (int k = -POLY_DEGREE; k < 0 && !s; ++k)
        if (!zero(poly->coefficient + POLY_DEGREE + k)) {
            s = xi_pow_ui(&factor, radius, (unsigned)-k, p);
            if (!s)
                s = xi_div(&factor, &one, &factor, p);
            if (!s)
                bf_set_zero(&factor.lower, 0);
            if (!s)
                s = xi_mul(&term, poly->coefficient + POLY_DEGREE + k, &factor, p);
            if (!s)
                s = xi_add(r, r, &term, p);
        }
    poly_free(poly);
    for (unsigned i = 0; i < 3; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
/* C*y^m bounds |P(y)| above. D*y^m bounds it below only when D>0.
 * All smaller powers use y^(i-m)<=R^(i-m), for every y>=R>=1. */
static int poly_bounds(const polynomial *poly, const xi *radius, xi *upper, xi *lower, int *degree,
                       int *sign, xi_precision p) {
    int m = poly_degree(poly);
    const xi *lead = poly->coefficient + POLY_DEGREE + m;
    *degree = m;
    *sign = positive(lead) ? 1 : negative(lead) ? -1 : 0;
    xi absolute, denominator, term, remainder, one;
    xi *v[] = {&absolute, &denominator, &term, &remainder, &one};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_integer(&remainder, 0) | xi_integer(&one, 1);
    for (int i = -POLY_DEGREE; i < m && !s; ++i) {
        const xi *coefficient = poly->coefficient + POLY_DEGREE + i;
        if (zero(coefficient))
            continue;
        s = xi_magnitude(&absolute.upper, coefficient);
        if (!s)
            s = bf_set(&absolute.lower, &absolute.upper);
        if (!s)
            s = xi_pow_ui(&denominator, radius, (unsigned)(m - i), p);
        if (!s)
            s = xi_div(&term, &absolute, &denominator, p);
        if (!s)
            s = xi_add(&remainder, &remainder, &term, p);
    }
    if (!s)
        s = xi_magnitude(&absolute.upper, lead);
    if (!s)
        s = bf_set(&absolute.lower, &absolute.upper);
    if (!s)
        s = xi_add(upper, &absolute, &remainder, p);
    if (!s) {
        if (*sign > 0)
            s = xi_point(&absolute, &lead->lower);
        else if (*sign < 0) {
            s = xi_point(&absolute, &lead->upper);
            if (!s)
                s = xi_neg(&absolute, &absolute);
        } else
            s = xi_integer(&absolute, 0);
    }
    if (!s)
        s = xi_sub(lower, &absolute, &remainder, p);
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

static void envelope_init(envelope *e, xc_mp_context *context) {
    xc_mp_interval_init(context, &e->amplitude);
    xc_mp_interval_init(context, &e->rate);
    bf_init(&context->bf, &e->power);
    e->degree = 0;
}
/* Preserve common denominators before taking absolute values. Every original
 * divisor is separately proved nonzero on the whole tail. */
static int rational_extract(polynomial *numerator, polynomial *denominator, int index,
                            const xi *radius, tail_context c) {
    xi_precision p = c.precision;
    int s = poly_extract(numerator, index, c);
    if (!s)
        return xi_integer(denominator->coefficient + POLY_DEGREE, 1);
    if (s & BF_ST_MEM_ERROR)
        return s;
    for (unsigned i = 0; i < POLY_SIZE; ++i)
        xi_integer(numerator->coefficient + i, 0);
    expression_node *node = c.expression->nodes + index;
    if (node->operation != EX_NEGATE && node->operation != XCMP_ADD &&
        node->operation != XCMP_SUB && node->operation != XCMP_MUL && node->operation != XCMP_DIV &&
        node->operation != XCMP_POW)
        return XC_MP_NO_TAIL_BOUND;
    polynomial *an = poly_new(p.context), *ad = poly_new(p.context), *bn = poly_new(p.context),
               *bd = poly_new(p.context);
    polynomial *first = poly_new(p.context), *second = poly_new(p.context);
    xi upper, lower;
    xc_mp_interval_init(p.context, &upper);
    xc_mp_interval_init(p.context, &lower);
    s = (!an || !ad || !bn || !bd || !first || !second)
            ? BF_ST_MEM_ERROR
            : rational_extract(an, ad, node->left, radius, c);
    if (!s && node->right >= 0)
        s = rational_extract(bn, bd, node->right, radius, c);
    if (!s)
        switch (node->operation) {
        case EX_NEGATE:
            for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
                s = xi_neg(numerator->coefficient + i, an->coefficient + i);
            if (!s)
                s = poly_copy(denominator, ad);
            break;
        case XCMP_ADD:
        case XCMP_SUB:
            s = poly_multiply(first, an, bd, p) | poly_multiply(second, bn, ad, p);
            for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
                s = node->operation == XCMP_ADD
                        ? xi_add(numerator->coefficient + i, first->coefficient + i,
                                 second->coefficient + i, p)
                        : xi_sub(numerator->coefficient + i, first->coefficient + i,
                                 second->coefficient + i, p);
            if (!s)
                s = poly_multiply(denominator, ad, bd, p);
            break;
        case XCMP_MUL:
            s = poly_multiply(numerator, an, bn, p) | poly_multiply(denominator, ad, bd, p);
            break;
        case XCMP_DIV: {
            int degree, sign;
            if (radius)
                s = poly_bounds(bn, radius, &upper, &lower, &degree, &sign, p);
            else if (poly_constant(bn) && zero(bn->coefficient + POLY_DEGREE))
                s = BF_ST_DIVIDE_ZERO;
            if (!s && radius && !positive(&lower))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = poly_multiply(numerator, an, bd, p) | poly_multiply(denominator, ad, bn, p);
            break;
        }
        case XCMP_POW: {
            int n = 0;
            if (!poly_constant(bn) || !poly_constant(bd))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = xi_div(&upper, bn->coefficient + POLY_DEGREE, bd->coefficient + POLY_DEGREE, p);
            if (!s)
                s = constant_integer(&upper, &n, p);
            if (!s && (n < -POLY_DEGREE || n > POLY_DEGREE))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s && n < 0 && radius) {
                int degree, sign;
                s = poly_bounds(an, radius, &upper, &lower, &degree, &sign, p);
                if (!s && !positive(&lower))
                    s = XC_MP_NO_TAIL_BOUND;
            }
            if (!s && n < 0 && !radius && poly_constant(an) && zero(an->coefficient + POLY_DEGREE))
                s = BF_ST_DIVIDE_ZERO;
            if (!s)
                s = poly_power(numerator, n < 0 ? ad : an, n < 0 ? -n : n, p) |
                    poly_power(denominator, n < 0 ? an : ad, n < 0 ? -n : n, p);
            break;
        }
        default:
            s = XC_MP_NO_TAIL_BOUND;
            break;
        }
    poly_free(an);
    poly_free(ad);
    poly_free(bn);
    poly_free(bd);
    poly_free(first);
    poly_free(second);
    xc_mp_interval_clear(&upper);
    xc_mp_interval_clear(&lower);
    return s;
}
static int rational_envelope(envelope *r, int index, const xi *radius, tail_context c) {
    xi_precision p = c.precision;
    polynomial *num = poly_new(p.context), *den = poly_new(p.context);
    xi upper, lower, unused;
    xi *v[] = {&upper, &lower, &unused};
    for (unsigned i = 0; i < 3; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = (!num || !den) ? BF_ST_MEM_ERROR : rational_extract(num, den, index, radius, c);
    int n = 0, d = 0, sign;
    if (!s)
        s = poly_bounds(den, radius, &unused, &lower, &d, &sign, p);
    if (!s && !positive(&lower))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s)
        s = poly_bounds(num, radius, &upper, &unused, &n, &sign, p);
    if (!s)
        s = xi_div(&r->amplitude, &upper, &lower, p) | bf_set_si(&r->power, n - d) |
            xi_integer(&r->rate, 0);
    r->degree = 0;
    poly_free(num);
    poly_free(den);
    for (unsigned i = 0; i < 3; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

typedef struct {
    char *data;
    size_t used, capacity;
} expression_text;
static int append_text(expression_text *text, const char *format, ...) {
    va_list args;
    va_start(args, format);
    int n = vsnprintf(text->data + text->used, text->capacity - text->used, format, args);
    va_end(args);
    if (n < 0 || (size_t)n >= text->capacity - text->used)
        return XC_MP_NO_TAIL_BOUND;
    text->used += (size_t)n;
    return 0;
}
static int polynomial_lowest(const polynomial *poly) {
    for (int i = 0; i < POLY_SIZE; ++i)
        if (!zero(poly->coefficient + i))
            return i - POLY_DEGREE;
    return 0;
}
static int polynomial_text(expression_text *text, const polynomial *poly, int offset,
                           xi_precision p) {
    int s = append_text(text, "(0");
    bf_t integer;
    bf_init(&p.context->bf, &integer);
    for (int i = 0; i < POLY_SIZE && !s; ++i) {
        const xi *coefficient = poly->coefficient + i;
        if (zero(coefficient))
            continue;
        if (bf_cmp(&coefficient->lower, &coefficient->upper)) {
            s = XC_MP_NO_TAIL_BOUND;
            break;
        }
        const bf_t *value = &coefficient->lower;
        slimb_t shift = value->expn - (slimb_t)(value->len * LIMB_BITS);
        if (shift < -1000000 || shift > 1000000 || value->len > 1024) {
            s = XC_MP_NO_TAIL_BOUND;
            break;
        }
        s = bf_set(&integer, value);
        if (!s)
            s = bf_mul_2exp(&integer, -shift, BF_PREC_INF, BF_RNDN);
        size_t length = 0;
        unsigned digits = (unsigned)((uint64_t)value->len * LIMB_BITS * 30103 / 100000) + 4;
        char *mantissa =
            s ? NULL : bf_ftoa(&length, &integer, 10, digits, BF_RNDN | BF_FTOA_FORMAT_FIXED);
        if (!s && !mantissa)
            s = BF_ST_MEM_ERROR;
        if (!s)
            s = append_text(text, "+(%s*2^(%ld)*x^(%d))", mantissa, (long)shift,
                            i - POLY_DEGREE + offset);
        bf_free(&p.context->bf, mantissa);
    }
    if (!s)
        s = append_text(text, ")");
    bf_delete(&integer);
    return s;
}
/* Transform a rational tail to a finite interval by x=+/-1/t, including its
 * Jacobian. Cancel common powers of t exactly before evaluation. Only point
 * coefficients are serialized; uncertain coefficients use the general tail
 * prover instead. Integer mantissas times powers of two preserve every bit. */
static int reciprocal_rational(xc_expression **result, xc_expression *source, int direction,
                               xi_precision p) {
    *result = NULL;
    polynomial *num = poly_new(p.context), *den = poly_new(p.context);
    tail_context c = {source, p, NULL, direction, 1};
    int s = (!num || !den) ? BF_ST_MEM_ERROR
                           : rational_extract(num, den, (int)source->count - 1, NULL, c);
    if (!s && poly_constant(den) && zero(den->coefficient + POLY_DEGREE))
        s = BF_ST_DIVIDE_ZERO;
    int n = 0, d = 0, common = 0;
    if (!s) {
        n = polynomial_lowest(num);
        d = polynomial_lowest(den) + 2;
        common = n < d ? n : d;
    }
    expression_text text = {NULL, 0, 65536};
    if (!s) {
        text.data = malloc(text.capacity);
        if (!text.data)
            s = BF_ST_MEM_ERROR;
    }
    if (!s)
        s = polynomial_text(&text, num, -common, p);
    if (!s)
        s = append_text(&text, "/");
    if (!s)
        s = polynomial_text(&text, den, 2 - common, p);
    if (!s) {
        *result = xc_expression_create(p.context, text.data, NULL);
        if (!*result)
            s = XC_MP_NO_TAIL_BOUND;
    }
    free(text.data);
    poly_free(num);
    poly_free(den);
    return s;
}
static void envelope_clear(envelope *e) {
    xc_mp_interval_clear(&e->amplitude);
    xc_mp_interval_clear(&e->rate);
    bf_delete(&e->power);
}
static int envelope_polynomial(envelope *r, const polynomial *poly, const xi *radius,
                               xi_precision p) {
    xi lower;
    xc_mp_interval_init(p.context, &lower);
    int degree, sign;
    int s = poly_bounds(poly, radius, &r->amplitude, &lower, &degree, &sign, p);
    if (!s)
        s = bf_set_si(&r->power, degree) | xi_integer(&r->rate, 0);
    r->degree = 0;
    xc_mp_interval_clear(&lower);
    return s;
}
static int envelope_exponential(envelope *r, const polynomial *poly, const xi *radius,
                                xi_precision p) {
    xi upper, lower, factor;
    xc_mp_interval_init(p.context, &upper);
    xc_mp_interval_init(p.context, &lower);
    xc_mp_interval_init(p.context, &factor);
    int degree, sign, s = poly_bounds(poly, radius, &upper, &lower, &degree, &sign, p);
    if (!s)
        s = bf_set_ui(&r->power, 0);
    if (!s && degree > 0) {
        if (sign >= 0 || !positive(&lower))
            s = XC_MP_NO_TAIL_BOUND;
        else {
            s = xi_integer(&r->amplitude, 1) | xi_set(&r->rate, &lower);
            r->degree = (unsigned)degree;
        }
    } else if (!s) {
        s = xi_pow_ui(&factor, radius, (unsigned)-degree, p);
        if (!s)
            s = xi_div(&upper, &upper, &factor, p);
        if (!s)
            s = xi_exp(&r->amplitude, &upper, p);
        if (!s)
            s = xi_integer(&r->rate, 0);
        r->degree = 0;
    }
    xc_mp_interval_clear(&upper);
    xc_mp_interval_clear(&lower);
    xc_mp_interval_clear(&factor);
    return s;
}
static int tail_domain(int index, const xi *radius, tail_context c) {
    polynomial *poly = poly_new(c.precision.context);
    if (!poly)
        return BF_ST_MEM_ERROR;
    int s = poly_extract(poly, index, c);
    poly_free(poly);
    if (!s || (s & BF_ST_MEM_ERROR))
        return s;
    expression_node *node = c.expression->nodes + index;
    switch (node->operation) {
    case XCMP_ADD:
    case XCMP_SUB:
    case XCMP_MUL:
        s = tail_domain(node->left, radius, c);
        return s ? s : tail_domain(node->right, radius, c);
    case EX_NEGATE:
    case EX_ABS:
    case XCMP_EXP:
    case XCMP_SIN:
    case XCMP_COS:
    case XCMP_ATAN:
        return tail_domain(node->left, radius, c);
    case XCMP_DIV:
    case XCMP_LOG:
    case XCMP_SQRT: {
        int denominator = node->operation == XCMP_DIV ? node->right : node->left;
        poly = poly_new(c.precision.context);
        if (!poly)
            return BF_ST_MEM_ERROR;
        xi upper, lower;
        xc_mp_interval_init(c.precision.context, &upper);
        xc_mp_interval_init(c.precision.context, &lower);
        int degree, sign;
        s = poly_extract(poly, denominator, c);
        if (!s)
            s = poly_bounds(poly, radius, &upper, &lower, &degree, &sign, c.precision);
        if (!s && (!positive(&lower) || (node->operation != XCMP_DIV && sign <= 0)))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s && node->operation == XCMP_DIV)
            s = tail_domain(node->left, radius, c);
        xc_mp_interval_clear(&upper);
        xc_mp_interval_clear(&lower);
        poly_free(poly);
        return s;
    }
    default:
        return XC_MP_NO_TAIL_BOUND;
    }
}
static int envelope_extract(envelope *r, int index, const xi *radius, tail_context c);
static int envelope_combine(envelope *r, const envelope *a, const envelope *b, int add,
                            const xi *radius, xi_precision p);
static int envelope_inverse(envelope *r, int index, const xi *radius, tail_context c) {
    xi_precision p = c.precision;
    expression_node *node = c.expression->nodes + index;
    if (node->operation == EX_NEGATE || node->operation == EX_ABS)
        return envelope_inverse(r, node->left, radius, c);
    if (node->operation == XCMP_MUL) {
        envelope a, b;
        envelope_init(&a, p.context);
        envelope_init(&b, p.context);
        int s = envelope_inverse(&a, node->left, radius, c);
        if (!s)
            s = envelope_inverse(&b, node->right, radius, c);
        if (!s)
            s = envelope_combine(r, &a, &b, 0, radius, p);
        envelope_clear(&a);
        envelope_clear(&b);
        return s;
    }
    polynomial *poly = poly_new(p.context);
    if (!poly)
        return BF_ST_MEM_ERROR;
    xi upper, lower, exponent, factor, one;
    xi *v[] = {&upper, &lower, &exponent, &factor, &one};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_integer(&one, 1), root_degree = 0, degree = 0, sign = 0;
    if (node->operation == XCMP_EXP) {
        s = poly_extract(poly, node->left, c);
        for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
            s = xi_neg(poly->coefficient + i, poly->coefficient + i);
        if (!s)
            s = envelope_exponential(r, poly, radius, p);
        goto done;
    }
    if (node->operation == XCMP_SQRT)
        root_degree = 2;
    else if (node->operation == EX_CBRT)
        root_degree = 3;
    else if (node->operation == EX_ROOTN) {
        polynomial *n = poly_new(p.context);
        if (!n) {
            s = BF_ST_MEM_ERROR;
            goto done;
        }
        s = poly_extract(n, node->right, c);
        if (!s && !poly_constant(n))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = constant_integer(n->coefficient + POLY_DEGREE, &root_degree, p);
        poly_free(n);
        if (!s && !root_degree)
            s = XC_MP_NO_TAIL_BOUND;
    }
    if (!s && node->operation == XCMP_POW) {
        polynomial *n = poly_new(p.context);
        if (!n) {
            s = BF_ST_MEM_ERROR;
            goto done;
        }
        s = poly_extract(n, node->right, c);
        if (!s && !poly_constant(n))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_neg(&exponent, n->coefficient + POLY_DEGREE);
        poly_free(n);
    } else if (!s && root_degree)
        s = xi_scale(&exponent, &one, root_degree < 0 ? 1 : -1,
                     root_degree < 0 ? -(uint64_t)(int64_t)root_degree : (uint64_t)root_degree, p);
    else if (!s)
        s = xi_integer(&exponent, -1);
    if (!s)
        s = poly_extract(poly, (root_degree || node->operation == XCMP_POW) ? node->left : index,
                         c);
    if (!s)
        s = poly_bounds(poly, radius, &upper, &lower, &degree, &sign, p);
    if (!s && !positive(&lower))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s && sign < 0 && ((root_degree && !(root_degree & 1)) || node->operation == XCMP_POW))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s && xi_zero_in(&exponent) && !zero(&exponent))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s)
        s = xi_log(&factor, negative(&exponent) ? &lower : &upper, p);
    if (!s)
        s = xi_mul(&factor, &factor, &exponent, p);
    if (!s)
        s = xi_exp(&r->amplitude, &factor, p);
    if (!s)
        s = xi_scale(&factor, &exponent, degree, 1, p);
    if (!s)
        s = bf_set(&r->power, &factor.upper) | xi_integer(&r->rate, 0);
    r->degree = 0;
done:
    poly_free(poly);
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int envelope_combine(envelope *r, const envelope *a, const envelope *b, int add,
                            const xi *radius, xi_precision p) {
    xi ca, cb, ra, rb, factor;
    xi *v[] = {&ca, &cb, &ra, &rb, &factor};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    bf_t difference;
    bf_init(&p.context->bf, &difference);
    int s = 0;
    if (add) {
        s = bf_set(&r->power, bf_cmp(&a->power, &b->power) > 0 ? &a->power : &b->power);
        if (!s)
            s = bf_sub(&difference, &a->power, &r->power, BF_PREC_INF, BF_RNDN);
        if (!s)
            s = power_real(&factor, radius, &difference, p);
        if (!s)
            s = xi_mul(&ca, &a->amplitude, &factor, p);
        if (!s)
            s = bf_sub(&difference, &b->power, &r->power, BF_PREC_INF, BF_RNDN);
        if (!s)
            s = power_real(&factor, radius, &difference, p);
        if (!s)
            s = xi_mul(&cb, &b->amplitude, &factor, p);
        if (!s)
            s = xi_add(&r->amplitude, &ca, &cb, p);
    } else {
        s = bf_add(&r->power, &a->power, &b->power, BF_PREC_INF, BF_RNDN);
        if (!s)
            s = xi_mul(&r->amplitude, &a->amplitude, &b->amplitude, p);
    }
    unsigned d = 0;
    if (a->degree && b->degree)
        d = a->degree < b->degree ? a->degree : b->degree;
    else if (!add)
        d = a->degree ? a->degree : b->degree;
    if (!s && d) {
        const envelope *terms[] = {a, b};
        xi *rates[] = {&ra, &rb};
        for (unsigned i = 0; i < 2 && !s; ++i) {
            if (!terms[i]->degree)
                s = xi_integer(rates[i], 0);
            else {
                s = xi_pow_ui(&factor, radius, terms[i]->degree - d, p);
                if (!s)
                    s = xi_mul(rates[i], &terms[i]->rate, &factor, p);
            }
        }
        if (!s)
            s = add ? xi_point(&r->rate, bf_cmp(&ra.lower, &rb.lower) < 0 ? &ra.lower : &rb.lower)
                    : xi_add(&r->rate, &ra, &rb, p);
    } else if (!s)
        s = xi_integer(&r->rate, 0);
    r->degree = d;
    bf_delete(&difference);
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int envelope_extract(envelope *r, int index, const xi *radius, tail_context c) {
    xi_precision p = c.precision;
    polynomial *poly = poly_new(p.context);
    if (!poly)
        return BF_ST_MEM_ERROR;
    int s = poly_extract(poly, index, c);
    if (!s) {
        s = envelope_polynomial(r, poly, radius, p);
        poly_free(poly);
        return s;
    }
    if (s & BF_ST_MEM_ERROR) {
        poly_free(poly);
        return s;
    }
    poly_free(poly);
    s = rational_envelope(r, index, radius, c);
    if (!s || (s & BF_ST_MEM_ERROR))
        return s;
    expression_node *node = c.expression->nodes + index;
    envelope a, b;
    envelope_init(&a, p.context);
    envelope_init(&b, p.context);
    xi upper, lower, factor, exponent, one;
    xi *v[] = {&upper, &lower, &factor, &exponent, &one};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    s = xi_integer(&one, 1);
    int degree = 0, sign = 0;
    switch (node->operation) {
    case EX_NEGATE:
    case EX_ABS:
        s = envelope_extract(r, node->left, radius, c);
        break;
    case XCMP_ADD:
    case XCMP_SUB:
    case XCMP_MUL:
        s = envelope_extract(&a, node->left, radius, c);
        if (!s)
            s = envelope_extract(&b, node->right, radius, c);
        if (!s)
            s = envelope_combine(r, &a, &b, node->operation != XCMP_MUL, radius, p);
        break;
    case XCMP_DIV:
        s = envelope_extract(&a, node->left, radius, c);
        if (!s)
            s = envelope_inverse(&b, node->right, radius, c);
        if (!s)
            s = envelope_combine(r, &a, &b, 0, radius, p);
        break;
    case XCMP_EXP:
        poly = poly_new(p.context);
        if (!poly) {
            s = BF_ST_MEM_ERROR;
            break;
        }
        s = poly_extract(poly, node->left, c);
        if (!s)
            s = envelope_exponential(r, poly, radius, p);
        poly_free(poly);
        break;
    case XCMP_ASIN:
    case XCMP_ACOS:
        s = bounded_polynomial(&factor, node->left, radius, c);
        if (!s)
            s = xi_integer(&lower, -1) | xi_integer(&upper, 1);
        if (!s &&
            (bf_cmp(&factor.lower, &lower.lower) < 0 || bf_cmp(&factor.upper, &upper.upper) > 0))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_integer(&r->amplitude, 4) | bf_set_ui(&r->power, 0) | xi_integer(&r->rate, 0);
        r->degree = 0;
        break;
    case XCMP_SIN:
    case XCMP_COS:
    case XCMP_ATAN:
        s = tail_domain(node->left, radius, c);
        if (!s && node->operation == XCMP_SIN) {
            /* |sin(u)| <= min(1,|u|) also certifies removable endpoint
             * quotients such as sin(x)/x without silently redefining them. */
            int inner = envelope_extract(&a, node->left, radius, c);
            if (inner & BF_ST_MEM_ERROR) {
                s = inner;
                break;
            }
            if (!inner && a.power.sign) {
                s = xi_set(&r->amplitude, &a.amplitude) | xi_set(&r->rate, &a.rate) |
                    bf_set(&r->power, &a.power);
                r->degree = a.degree;
                break;
            }
        }
        if (!s)
            s = xi_integer(&r->amplitude, node->operation == XCMP_ATAN ? 2 : 1) |
                bf_set_ui(&r->power, 0) | xi_integer(&r->rate, 0);
        r->degree = 0;
        break;
    case XCMP_SQRT:
    case EX_ROOTN:
    case EX_CBRT:
    case XCMP_POW:
    case XCMP_LOG: {
        /* If |f(t)| <= A*t^p*exp(-r*t^d), then for integer n>=0,
         * |f(t)^n| <= A^n*t^(n*p)*exp(-n*r*t^d). This composes bounds
         * for logarithms and other nonpolynomial factors, without requiring
         * f itself to be a Laurent polynomial or to have a fixed sign. */
        if (node->operation == XCMP_POW) {
            poly = poly_new(p.context);
            if (!poly) {
                s = BF_ST_MEM_ERROR;
                break;
            }
            int n = -1;
            int candidate = poly_extract(poly, node->right, c);
            if (!candidate) {
                if (poly_constant(poly))
                    candidate = constant_integer(poly->coefficient + POLY_DEGREE, &n, p);
                else
                    candidate = XC_MP_NO_TAIL_BOUND;
            }
            poly_free(poly);
            if (candidate & BF_ST_MEM_ERROR) {
                s = candidate;
                break;
            }
            if (!candidate && n >= 0) {
                s = envelope_extract(&a, node->left, radius, c);
                if (!s)
                    s = xi_pow_ui(&r->amplitude, &a.amplitude, (unsigned)n, p) |
                        bf_mul_ui(&r->power, &a.power, (unsigned)n, BF_PREC_INF, BF_RNDN) |
                        xi_scale(&r->rate, &a.rate, n, 1, p);
                r->degree = n ? a.degree : 0;
                break;
            }
        }
        poly = poly_new(p.context);
        if (!poly) {
            s = BF_ST_MEM_ERROR;
            break;
        }
        s = poly_extract(poly, node->left, c);
        if (!s)
            s = poly_bounds(poly, radius, &upper, &lower, &degree, &sign, p);
        poly_free(poly);
        if (!s && !positive(&lower))
            s = XC_MP_NO_TAIL_BOUND;
        int root_degree = 0;
        if (!s && (node->operation == XCMP_SQRT || node->operation == EX_CBRT))
            root_degree = node->operation == EX_CBRT ? 3 : 2;
        if (!s && (node->operation == EX_ROOTN || node->operation == XCMP_POW)) {
            poly = poly_new(p.context);
            if (!poly) {
                s = BF_ST_MEM_ERROR;
                break;
            }
            s = poly_extract(poly, node->right, c);
            if (!s && !poly_constant(poly))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s && node->operation == EX_ROOTN)
                s = constant_integer(poly->coefficient + POLY_DEGREE, &root_degree, p);
            else if (!s)
                s = xi_set(&exponent, poly->coefficient + POLY_DEGREE);
            poly_free(poly);
        }
        if (!s && root_degree)
            s = xi_scale(&exponent, &one, root_degree < 0 ? -1 : 1,
                         root_degree < 0 ? -(uint64_t)(int64_t)root_degree : (uint64_t)root_degree,
                         p);
        if (!s && node->operation != XCMP_LOG && node->operation != XCMP_POW && !root_degree)
            s = XC_MP_NO_TAIL_BOUND;
        if (!s && sign < 0 && (!root_degree || !(root_degree & 1)))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s && node->operation == XCMP_LOG) {
            s = xi_log(&upper, &upper, p) | xi_log(&lower, &lower, p);
            if (!s) {
                const bf_t *largest =
                    bf_cmpu(&upper.upper, &upper.lower) > 0 ? &upper.upper : &upper.lower;
                const bf_t *other =
                    bf_cmpu(&lower.upper, &lower.lower) > 0 ? &lower.upper : &lower.lower;
                if (bf_cmpu(other, largest) > 0)
                    largest = other;
                s = xi_point(&r->amplitude, largest);
                r->amplitude.lower.sign = r->amplitude.upper.sign = 0;
            }
            if (!s)
                s = xi_integer(&factor, 64 * (int64_t)(degree < 0 ? -degree : degree));
            if (!s)
                s = xi_add(&r->amplitude, &r->amplitude, &factor, p);
            if (!s)
                s = bf_set_ui(&r->power, 1);
            if (!s)
                s = bf_mul_2exp(&r->power, -6, BF_PREC_INF, BF_RNDN);
        } else if (!s) {
            if (xi_zero_in(&exponent) && !zero(&exponent))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = xi_log(&factor, negative(&exponent) ? &lower : &upper, p);
            if (!s)
                s = xi_mul(&factor, &factor, &exponent, p);
            if (!s)
                s = xi_exp(&r->amplitude, &factor, p);
            if (!s)
                s = xi_scale(&factor, &exponent, degree, 1, p);
            if (!s)
                s = bf_set(&r->power, &factor.upper);
        }
        if (!s)
            s = xi_integer(&r->rate, 0);
        r->degree = 0;
        break;
    }
    default:
        s = XC_MP_NO_TAIL_BOUND;
        break;
    }
    envelope_clear(&a);
    envelope_clear(&b);
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

static int envelope_integral(xi *bound, const envelope *e, const xi *radius, xi_precision p) {
    xi factor, exponent, denominator, numerator, one;
    xi *v[] = {&factor, &exponent, &denominator, &numerator, &one};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_integer(&one, 1);
    if (zero(&e->amplitude)) {
        s = xi_integer(bound, 0);
        goto done;
    }
    if (!e->degree) {
        s = xi_point(&exponent, &e->power);
        if (!s)
            s = xi_add(&exponent, &exponent, &one, p);
        if (!s && !negative(&exponent))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = power_real(&numerator, radius, &exponent.upper, p);
        if (!s)
            s = xi_mul(&numerator, &numerator, &e->amplitude, p);
        if (!s)
            s = xi_neg(&denominator, &exponent);
    } else {
        /* x^d >= R^d+dR^(d-1)(x-R); log(x/R) <= (x-R)/R.
         * These give a geometric exponential envelope for the whole tail. */
        s = xi_pow_ui(&factor, radius, e->degree - 1, p);
        if (!s)
            s = xi_mul(&denominator, &factor, &e->rate, p);
        if (!s)
            s = xi_scale(&denominator, &denominator, e->degree, 1, p);
        if (!s && !e->power.sign && !bf_is_zero(&e->power)) {
            s = xi_point(&exponent, &e->power);
            if (!s)
                s = xi_div(&exponent, &exponent, radius, p);
            if (!s)
                s = xi_sub(&denominator, &denominator, &exponent, p);
        }
        if (!s && !positive(&denominator))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_mul(&factor, &factor, radius, p);
        if (!s)
            s = xi_mul(&factor, &factor, &e->rate, p);
        if (!s)
            s = xi_neg(&factor, &factor);
        if (!s)
            s = xi_exp(&numerator, &factor, p);
        if (!s)
            s = power_real(&factor, radius, &e->power, p);
        if (!s)
            s = xi_mul(&numerator, &numerator, &factor, p);
        if (!s)
            s = xi_mul(&numerator, &numerator, &e->amplitude, p);
    }
    if (!s)
        s = xi_div(bound, &numerator, &denominator, p);
done:
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

static int symmetric_tail(xi *tail, xi_precision p) {
    (void)p;
    int s = bf_set(&tail->lower, &tail->upper);
    bf_neg(&tail->lower);
    return s ? s : xi_valid(tail) ? 0 : BF_ST_INVALID_OP;
}

typedef struct {
    xi amplitude, frequency, phase, power;
    int degree, cosine;
} oscillation;
static int monomial(xi *coefficient, xi *power, int index, tail_context c) {
    polynomial *poly = poly_new(c.precision.context);
    if (!poly)
        return BF_ST_MEM_ERROR;
    int s = poly_extract(poly, index, c), found = -1;
    for (int i = 0; i < POLY_SIZE && !s; ++i)
        if (!zero(poly->coefficient + i)) {
            if (found >= 0)
                s = XC_MP_NO_TAIL_BOUND;
            else
                found = i;
        }
    if (!s) {
        s = xi_integer(power, found < 0 ? 0 : found - POLY_DEGREE);
        if (!s)
            s = found < 0 ? xi_integer(coefficient, 0)
                          : xi_set(coefficient, poly->coefficient + found);
    }
    poly_free(poly);
    if (!s || (s & BF_ST_MEM_ERROR))
        return s;
    const expression_node *node = c.expression->nodes + index;
    xi_precision p = c.precision;
    xi right, exponent;
    xc_mp_interval_init(p.context, &right);
    xc_mp_interval_init(p.context, &exponent);
    if (node->operation == XCMP_MUL || node->operation == XCMP_DIV) {
        s = monomial(coefficient, power, node->left, c);
        if (!s)
            s = monomial(&right, &exponent, node->right, c);
        if (!s && node->operation == XCMP_MUL)
            s = xi_mul(coefficient, coefficient, &right, p) | xi_add(power, power, &exponent, p);
        else if (!s)
            s = xi_div(coefficient, coefficient, &right, p) | xi_sub(power, power, &exponent, p);
    } else if (node->operation == XCMP_SQRT || node->operation == XCMP_POW) {
        s = monomial(coefficient, power, node->left, c);
        if (!s && node->operation == XCMP_SQRT) {
            s = xi_integer(&exponent, 1);
            if (!s)
                s = xi_scale(&exponent, &exponent, 1, 2, p);
        } else if (!s) {
            polynomial *constant = poly_new(p.context);
            s = constant ? poly_extract(constant, node->right, c) : BF_ST_MEM_ERROR;
            if (!s && !poly_constant(constant))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = xi_set(&exponent, constant->coefficient + POLY_DEGREE);
            poly_free(constant);
        }
        if (!s)
            s = xc_interval_operation(coefficient, coefficient, &exponent, XCMP_POW, p);
        if (!s)
            s = xi_mul(power, power, &exponent, p);
    }
    xc_mp_interval_clear(&right);
    xc_mp_interval_clear(&exponent);
    return s;
}
typedef struct {
    xi amplitude, power, pole[POLY_DEGREE];
    unsigned count, logarithm;
} rational_mellin;

/* Retain factored affine denominators instead of expanding and root-finding.
 * Every accepted pole is negative, so the integrand is defined for x>0. */
static int mellin_extract(rational_mellin *r, int index, int inverse, tail_context c) {
    const expression_node *node = c.expression->nodes + index;
    xi_precision p = c.precision;
    if (node->operation == XCMP_MUL || node->operation == XCMP_DIV) {
        int s = mellin_extract(r, node->left, inverse, c);
        return s ? s : mellin_extract(r, node->right, inverse ^ (node->operation == XCMP_DIV), c);
    }
    if (node->operation == EX_NEGATE) {
        int s = xi_neg(&r->amplitude, &r->amplitude);
        return s ? s : mellin_extract(r, node->left, inverse, c);
    }
    if (node->operation == XCMP_LOG && !inverse && !r->logarithm &&
        c.expression->nodes[node->left].operation == EX_X) {
        r->logarithm = 1;
        return 0;
    }
    xi coefficient, power;
    xc_mp_interval_init(p.context, &coefficient);
    xc_mp_interval_init(p.context, &power);
    int s = monomial(&coefficient, &power, index, c);
    if (!s) {
        s = inverse ? xi_div(&r->amplitude, &r->amplitude, &coefficient, p)
                    : xi_mul(&r->amplitude, &r->amplitude, &coefficient, p);
        if (!s)
            s = inverse ? xi_sub(&r->power, &r->power, &power, p)
                        : xi_add(&r->power, &r->power, &power, p);
    } else if (!(s & BF_ST_MEM_ERROR) && inverse && r->count < POLY_DEGREE) {
        polynomial *poly = poly_new(p.context);
        s = poly ? poly_extract(poly, index, c) : BF_ST_MEM_ERROR;
        for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
            if (i != POLY_DEGREE && i != POLY_DEGREE + 1 && !zero(poly->coefficient + i))
                s = XC_MP_NO_TAIL_BOUND;
        if (!s) {
            xi *slope = poly->coefficient + POLY_DEGREE + 1;
            if (xi_zero_in(slope))
                s = XC_MP_NO_TAIL_BOUND;
            else
                s = xi_div(r->pole + r->count, poly->coefficient + POLY_DEGREE, slope, p);
            if (!s && !positive(r->pole + r->count))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = xi_div(&r->amplitude, &r->amplitude, slope, p);
            if (!s)
                ++r->count;
        }
        poly_free(poly);
    }
    xc_mp_interval_clear(&coefficient);
    xc_mp_interval_clear(&power);
    return s;
}

/* For distinct b_j>0 and 0<a<n, partial fractions and analytic continuation
 * give integral x^(a-1)/prod(x+b_j) = pi*csc(pi*a)*sum c_j*b_j^(a-1),
 * c_j=1/prod(k!=j)(b_k-b_j). Differentiation in a inserts log(x).
 * At integer a=m, the residue sum vanishes algebraically: the removable
 * values are (-1)^m*S'(m), or (-1)^m*S''(m)/2 for one log factor.
 * Endpoint convergence is proved before applying either formula. */
static int rational_moment(xi *result, tail_context c) {
    xi_precision p = c.precision;
    rational_mellin r;
    xi alpha, one, degree, pi, angle, sine, cosine, cotangent, difference, residue, term, total,
        logarithm;
    xi *v[] = {&r.amplitude, &r.power,   &alpha,      &one,     &degree, &pi,    &angle,    &sine,
               &cosine,      &cotangent, &difference, &residue, &term,   &total, &logarithm};
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_init(p.context, v[i]);
    for (unsigned i = 0; i < POLY_DEGREE; ++i)
        xc_mp_interval_init(p.context, r.pole + i);
    r.count = r.logarithm = 0;
    int s = xi_integer(&r.amplitude, 1) | xi_integer(&r.power, 0) | xi_integer(&one, 1) |
            xi_integer(&total, 0);
    if (!s)
        s = mellin_extract(&r, (int)c.expression->count - 1, 0, c);
    if (!s)
        s = xi_add(&alpha, &r.power, &one, p) | xi_integer(&degree, r.count);
    if (!s && (!r.count || !positive(&alpha) || bf_cmp(&alpha.upper, &degree.lower) >= 0))
        s = XC_MP_NO_TAIL_BOUND;
    int integer = 0, m = 0;
    if (!s)
        integer = !constant_integer(&alpha, &m, p);
    if (!s && !integer) {
        s = (bf_const_pi(&pi.lower, p.bits, BF_RNDD) | bf_const_pi(&pi.upper, p.bits, BF_RNDU)) &
            ~BF_ST_INEXACT;
        int twice_alpha = 0;
        if (!s)
            s = xi_scale(&angle, &alpha, 2, 1, p);
        if (!s && !constant_integer(&angle, &twice_alpha, p)) {
            /* Half-integers have exact sine +/-1 and cotangent zero.
             * Preserve exact zero moments without approximating pi/2. */
            s = xi_integer(&sine, (twice_alpha & 2) ? -1 : 1) | xi_integer(&cotangent, 0);
        } else if (!s) {
            s = xi_mul(&angle, &alpha, &pi, p);
            if (!s)
                s = xi_sin_cos(&sine, &angle, 0, p);
            if (!s && xi_zero_in(&sine))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s && r.logarithm) {
                s = xi_sin_cos(&cosine, &angle, 1, p);
                if (!s)
                    s = xi_div(&cotangent, &cosine, &sine, p);
                if (!s)
                    s = xi_mul(&cotangent, &cotangent, &pi, p);
            }
        }
    }
    for (unsigned j = 0; j < r.count && !s; ++j) {
        s = xi_set(&residue, &r.amplitude);
        for (unsigned k = 0; k < r.count && !s; ++k)
            if (k != j) {
                s = xi_sub(&difference, r.pole + k, r.pole + j, p);
                if (!s && xi_zero_in(&difference))
                    s = XC_MP_NO_TAIL_BOUND;
                if (!s)
                    s = xi_div(&residue, &residue, &difference, p);
            }
        if (!s)
            s = integer ? xi_pow_ui(&term, r.pole + j, (unsigned)m - 1, p)
                        : xc_interval_operation(&term, r.pole + j, &r.power, XCMP_POW, p);
        if (!s && (integer || r.logarithm)) {
            s = xi_log(&logarithm, r.pole + j, p);
            if (!s && integer && r.logarithm)
                s = xi_mul(&logarithm, &logarithm, &logarithm, p);
            if (!s && !integer)
                s = xi_sub(&logarithm, &logarithm, &cotangent, p);
            if (!s)
                s = xi_mul(&term, &term, &logarithm, p);
        }
        if (!s)
            s = xi_mul(&term, &term, &residue, p);
        if (!s)
            s = xi_add(&total, &total, &term, p);
    }
    if (!s && integer)
        s = xi_scale(result, &total, (m & 1) ? -1 : 1, r.logarithm ? 2 : 1, p);
    else if (!s) {
        s = xi_mul(&total, &total, &pi, p);
        if (!s)
            s = xi_div(result, &total, &sine, p);
    }
    for (unsigned i = 0; i < POLY_DEGREE; ++i)
        xc_mp_interval_clear(r.pole + i);
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

/* Exactly recognize A*y^m times sin/cos(w*y^d+phi). The substitution
 * u=y^d turns its tail into a decreasing power times a linear oscillation. */
static int oscillation_extract(oscillation *r, int index, tail_context c, unsigned branch,
                               unsigned *terms) {
    expression_node *node = c.expression->nodes + index;
    xi_precision p = c.precision;
    int s = 0;
    *terms = 1;
    if (node->operation == XCMP_SIN || node->operation == XCMP_COS || node->operation == EX_SINC) {
        polynomial *phase = poly_new(p.context);
        if (!phase)
            return BF_ST_MEM_ERROR;
        s = poly_extract(phase, node->left, c);
        int degree = poly_degree(phase);
        if (!s && degree <= 0)
            s = XC_MP_NO_TAIL_BOUND;
        for (int i = 0; i < POLY_SIZE && !s; ++i)
            if (i != POLY_DEGREE && i != POLY_DEGREE + degree && !zero(phase->coefficient + i))
                s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_set(&r->frequency, phase->coefficient + POLY_DEGREE + degree) |
                xi_set(&r->phase, phase->coefficient + POLY_DEGREE) | xi_integer(&r->amplitude, 1);
        if (!s && xi_zero_in(&r->frequency))
            s = XC_MP_NO_TAIL_BOUND;
        r->degree = degree;
        if (!s)
            s = xi_integer(&r->power, 0);
        r->cosine = node->operation == XCMP_COS;
        if (!s && node->operation == EX_SINC) {
            if (!zero(&r->phase))
                s = XC_MP_NO_TAIL_BOUND;
            else {
                s = xi_div(&r->amplitude, &r->amplitude, &r->frequency, p);
                if (!s)
                    s = xi_integer(&r->power, -degree);
            }
        }
        poly_free(phase);
        return s;
    }
    if (node->operation == EX_NEGATE) {
        s = oscillation_extract(r, node->left, c, branch, terms);
        return s ? s : xi_neg(&r->amplitude, &r->amplitude);
    }
    int square = 0;
    if (node->operation == XCMP_POW) {
        polynomial *exponent = poly_new(p.context);
        if (!exponent)
            return BF_ST_MEM_ERROR;
        int n = 0;
        int status = poly_extract(exponent, node->right, c);
        if (!status && poly_constant(exponent))
            status = constant_integer(exponent->coefficient + POLY_DEGREE, &n, p);
        square = !status && n == 2;
        poly_free(exponent);
        if (status & BF_ST_MEM_ERROR)
            return status;
    }
    if (node->operation != XCMP_MUL && node->operation != XCMP_DIV && !square)
        return XC_MP_NO_TAIL_BOUND;
    xi coefficient, power;
    xc_mp_interval_init(p.context, &coefficient);
    xc_mp_interval_init(p.context, &power);
    s = square ? (int)XC_MP_NO_TAIL_BOUND : oscillation_extract(r, node->left, c, branch, terms);
    if (!s) {
        s = monomial(&coefficient, &power, node->right, c);
        if (!s && node->operation == XCMP_MUL) {
            s = xi_mul(&r->amplitude, &r->amplitude, &coefficient, p);
            if (!s)
                s = xi_add(&r->power, &r->power, &power, p);
        } else if (!s) {
            s = xi_div(&r->amplitude, &r->amplitude, &coefficient, p);
            if (!s)
                s = xi_sub(&r->power, &r->power, &power, p);
        }
    }
    if (s && !(s & BF_ST_MEM_ERROR) && node->operation == XCMP_MUL) {
        s = oscillation_extract(r, node->right, c, branch, terms);
        if (!s)
            s = monomial(&coefficient, &power, node->left, c);
        if (!s) {
            s = xi_mul(&r->amplitude, &r->amplitude, &coefficient, p);
            if (!s)
                s = xi_add(&r->power, &r->power, &power, p);
        }
    }
    if (s && !(s & BF_ST_MEM_ERROR) && (node->operation == XCMP_MUL || square)) {
        /* Product-to-sum exposes cancellation in a product of two carriers.
         * Each resulting tail has its own integration-by-parts remainder. */
        oscillation other;
        xi *fields[] = {&other.amplitude, &other.frequency, &other.phase, &other.power};
        for (unsigned i = 0; i < 4; ++i)
            xc_mp_interval_init(p.context, fields[i]);
        unsigned left_terms = 1, right_terms = 1;
        s = oscillation_extract(r, node->left, c, 0, &left_terms);
        if (!s)
            s = oscillation_extract(&other, square ? node->left : node->right, c, 0, &right_terms);
        if (!s && (left_terms != 1 || right_terms != 1 || r->degree != other.degree))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s) {
            int first_cosine = r->cosine, second_cosine = other.cosine;
            s = xi_mul(&r->amplitude, &r->amplitude, &other.amplitude, p);
            if (!s)
                s = xi_scale(&r->amplitude, &r->amplitude, 1, 2, p);
            if (!s)
                s = xi_add(&r->power, &r->power, &other.power, p);
            if (!s && branch)
                s = xi_add(&r->frequency, &r->frequency, &other.frequency, p) |
                    xi_add(&r->phase, &r->phase, &other.phase, p);
            else if (!s)
                s = xi_sub(&r->frequency, &r->frequency, &other.frequency, p) |
                    xi_sub(&r->phase, &r->phase, &other.phase, p);
            if (!s && ((!first_cosine && !second_cosine && branch) ||
                       (first_cosine && !second_cosine && !branch)))
                s = xi_neg(&r->amplitude, &r->amplitude);
            r->cosine = first_cosine == second_cosine;
            if (!s && xi_zero_in(&r->frequency) && !zero(&r->frequency))
                s = XC_MP_NO_TAIL_BOUND;
            *terms = 2;
        }
        for (unsigned i = 0; i < 4; ++i)
            xc_mp_interval_clear(fields[i]);
    }
    xc_mp_interval_clear(&coefficient);
    xc_mp_interval_clear(&power);
    return s;
}
/* Mellin moments after u=x^d, for alpha=(m+1)/d in {-1/2,0,1/2}.
 * Laplace damping gives Gamma(alpha)*(epsilon-i*w)^(-alpha); its limit
 * yields these elementary half-integer values. For alpha<=0, cosine terms
 * require exact cancellation of their constant terms at zero. A zero
 * carrier is admissible at infinity only when alpha<0 (or its sine is zero).
 * These checks prove ordinary convergence before the endpoint formula is used. */
static int oscillatory_moment(xi *result, tail_context c) {
    xi_precision p = c.precision;
    oscillation o = {0};
    xi alpha, one, pi, frequency, term, total, cosine_constant, factor;
    xi *values[] = {&o.amplitude, &o.frequency, &o.phase, &o.power, &alpha,           &one,
                    &pi,          &frequency,   &term,    &total,   &cosine_constant, &factor};
    for (unsigned i = 0; i < 12; ++i)
        xc_mp_interval_init(p.context, values[i]);
    int s = xi_integer(&one, 1) | xi_integer(&total, 0) | xi_integer(&cosine_constant, 0);
    unsigned terms = 1;
    int first_alpha = 2, pi_ready = 0;
    for (unsigned branch = 0; branch < terms && !s; ++branch) {
        s = oscillation_extract(&o, (int)c.expression->count - 1, c, branch, &terms);
        if (!s && !zero(&o.phase))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_add(&alpha, &o.power, &one, p);
        if (!s)
            s = xi_scale(&alpha, &alpha, 2, (unsigned)o.degree, p);
        int twice_alpha = 2;
        if (!s)
            s = constant_integer(&alpha, &twice_alpha, p);
        if (!s && (twice_alpha < -1 || twice_alpha > 1 || (branch && twice_alpha != first_alpha)))
            s = XC_MP_NO_TAIL_BOUND;
        first_alpha = twice_alpha;
        if (!s && o.cosine && twice_alpha <= 0)
            s = xi_add(&cosine_constant, &cosine_constant, &o.amplitude, p);
        if (!s && zero(&o.frequency)) {
            if (o.cosine && twice_alpha >= 0 && !zero(&o.amplitude))
                s = XC_MP_NO_TAIL_BOUND;
            continue;
        }
        if (!s)
            s = negative(&o.frequency) ? xi_neg(&frequency, &o.frequency)
                                       : xi_set(&frequency, &o.frequency);
        if (!s && !pi_ready && (twice_alpha || !o.cosine)) {
            s = (bf_const_pi(&pi.lower, p.bits, BF_RNDD) |
                 bf_const_pi(&pi.upper, p.bits, BF_RNDU)) &
                ~BF_ST_INEXACT;
            pi_ready = !s;
        }
        if (!s && twice_alpha == 1) {
            s = xi_scale(&factor, &frequency, 2, 1, p);
            if (!s)
                s = xi_div(&factor, &pi, &factor, p);
            if (!s)
                s = xi_sqrt(&factor, &factor, p);
        } else if (!s && twice_alpha == -1) {
            s = xi_mul(&factor, &pi, &frequency, p);
            if (!s)
                s = xi_scale(&factor, &factor, 2, 1, p);
            if (!s)
                s = xi_sqrt(&factor, &factor, p);
            if (!s && o.cosine)
                s = xi_neg(&factor, &factor);
        } else if (!s && o.cosine) {
            s = xi_log(&factor, &frequency, p);
            if (!s)
                s = xi_neg(&factor, &factor);
        } else if (!s)
            s = xi_scale(&factor, &pi, 1, 2, p);
        if (!s && !o.cosine && negative(&o.frequency))
            s = xi_neg(&factor, &factor);
        if (!s)
            s = xi_mul(&term, &factor, &o.amplitude, p);
        if (!s)
            s = xi_scale(&term, &term, 1, (unsigned)o.degree, p);
        if (!s)
            s = xi_add(&total, &total, &term, p);
    }
    if (!s && !zero(&cosine_constant))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s)
        s = xi_set(result, &total);
    for (unsigned i = 0; i < 12; ++i)
        xc_mp_interval_clear(values[i]);
    return s;
}

static int oscillatory_term(xi *result, const xi *radius, limb_t bits, tail_context c,
                            unsigned branch, unsigned *terms) {
    xi_precision p = c.precision;
    oscillation o = {0};
    xi u, exponent, coefficient, phase, sine, cosine, term, total, next, denominator, remainder,
        goal, absolute;
    xi *v[] = {&o.amplitude, &o.frequency, &o.phase, &u,        &exponent, &coefficient,
               &phase,       &sine,        &cosine,  &term,     &total,    &next,
               &denominator, &remainder,   &goal,    &absolute, &o.power};
    for (unsigned i = 0; i < 17; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = oscillation_extract(&o, (int)c.expression->count - 1, c, branch, terms), finished = 0;
    if (!s && zero(&o.frequency)) {
        /* Equal carriers produce a constant term. Its algebraic tail is
         * integrated directly; no division by a vanishing frequency occurs. */
        s = xi_integer(&exponent, c.reciprocal ? -1 : 1);
        if (!s)
            s = xi_add(&exponent, &exponent, &o.power, p);
        if (!s && !negative(&exponent))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_log(&u, radius, p);
        if (!s)
            s = xi_mul(&u, &u, &exponent, p);
        if (!s)
            s = xi_exp(&u, &u, p);
        if (!s)
            s = xi_sin_cos(&term, &o.phase, o.cosine, p);
        if (!s)
            s = xi_mul(&term, &term, &o.amplitude, p);
        if (!s)
            s = xi_mul(&term, &term, &u, p);
        if (!s)
            s = xi_neg(&exponent, &exponent);
        if (!s)
            s = xi_div(result, &term, &exponent, p);
        goto done;
    }
    /* p=1-(m+1)/d must be positive for convergence (Dirichlet's test). */
    if (!s)
        s = xi_integer(&exponent, o.degree - 1 + (c.reciprocal ? 2 : 0));
    if (!s)
        s = xi_sub(&exponent, &exponent, &o.power, p);
    if (!s)
        s = xi_scale(&exponent, &exponent, 1, o.degree, p);
    if (!s && !positive(&exponent))
        s = XC_MP_NO_TAIL_BOUND;
    if (!s)
        s = xi_pow_ui(&u, radius, o.degree, p);
    if (!s)
        s = xi_mul(&phase, &u, &o.frequency, p);
    if (!s)
        s = xi_add(&phase, &phase, &o.phase, p);
    if (!s)
        s = xi_sin_cos(&sine, &phase, 0, p) | xi_sin_cos(&cosine, &phase, 1, p);
    if (!s)
        s = xi_neg(&next, &exponent);
    if (!s)
        s = xi_log(&coefficient, &u, p);
    if (!s)
        s = xi_mul(&coefficient, &coefficient, &next, p);
    if (!s)
        s = xi_exp(&coefficient, &coefficient, p);
    if (!s)
        s = xi_mul(&coefficient, &coefficient, &o.amplitude, p);
    if (!s)
        s = xi_scale(&coefficient, &coefficient, 1, o.degree, p);
    if (!s)
        s = xi_div(&coefficient, &coefficient, &o.frequency, p);
    if (!s)
        s = xi_mul(&denominator, &u, &o.frequency, p);
    if (!s)
        s = xi_integer(&total, 0) | xi_integer(&goal, 1);
    if (!s)
        s = bf_mul_2exp(&goal.lower, -(slimb_t)bits - 24, p.bits, BF_RNDD) & ~BF_ST_INEXACT;
    unsigned limit = bits > 4000 ? 8192 : (unsigned)(2 * bits + 128);
    for (unsigned k = 0; k < limit && !s; ++k) {
        unsigned cycle = k & 3;
        const xi *trig = ((k & 1) ^ o.cosine) ? &sine : &cosine;
        int minus = o.cosine ? (cycle == 0 || cycle == 3) : (cycle == 2 || cycle == 3);
        s = xi_mul(&term, &coefficient, trig, p);
        if (!s && minus)
            s = xi_neg(&term, &term);
        if (!s)
            s = xi_add(&total, &total, &term, p);
        if (!s)
            s = xi_integer(&next, k);
        if (!s)
            s = xi_add(&next, &exponent, &next, p);
        if (!s)
            s = xi_mul(&coefficient, &coefficient, &next, p);
        if (!s)
            s = xi_div(&coefficient, &coefficient, &denominator, p);
        /* After N=k+1 boundary terms, integrate the absolute value of
         * the Nth amplitude derivative. No observed oscillatory cancellation
         * is substituted for this remainder bound. */
        if (!s)
            s = xi_mul(&remainder, &coefficient, &denominator, p);
        if (!s)
            s = xi_div(&remainder, &remainder, &next, p);
        if (!s)
            s = xi_magnitude(&absolute.upper, &remainder);
        if (!s && bf_cmp(&absolute.upper, &goal.lower) <= 0) {
            s = symmetric_tail(&absolute, p);
            if (!s)
                s = xi_add(result, &total, &absolute, p);
            finished = !s;
            break;
        }
        if (!s && bf_cmpu(&next.lower, &denominator.upper) >= 0)
            break;
    }
    if (!s && !finished)
        s = XC_MP_NO_CONVERGENCE;
done:
    for (unsigned i = 0; i < 17; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int oscillatory_tail(xi *result, const xi *radius, limb_t bits, tail_context c) {
    unsigned terms = 1;
    int s = oscillatory_term(result, radius, bits + 2, c, 0, &terms);
    if (!s && terms == 2) {
        xi part;
        xc_mp_interval_init(c.precision.context, &part);
        s = oscillatory_term(&part, radius, bits + 2, c, 1, &terms);
        if (!s)
            s = xi_add(result, result, &part, c.precision);
        xc_mp_interval_clear(&part);
    }
    return s;
}

static int find_tail(xi *radius, xi *bound, const bf_t *minimum, limb_t bits, tail_context c) {
    xi_precision p = c.precision;
    bf_t goal, steps, decay;
    bf_init(&p.context->bf, &goal);
    bf_init(&p.context->bf, &steps);
    bf_init(&p.context->bf, &decay);
    int s = bf_set_ui(&goal, 1);
    s |= bf_mul_2exp(&goal, -(slimb_t)bits - 24, p.bits, BF_RNDD) & ~BF_ST_INEXACT;
    slimb_t exponent = minimum && minimum->expn > 1 ? minimum->expn : 1;
    envelope e;
    envelope_init(&e, p.context);
    int finished = 0;
    for (unsigned attempt = 0; attempt < 32 && !s; ++attempt) {
        if (exponent > 1000000) {
            s = XC_MP_NO_CONVERGENCE;
            break;
        }
        s = xi_integer(radius, 1);
        if (!s)
            s = bf_mul_2exp(&radius->lower, exponent, BF_PREC_INF, BF_RNDN) |
                bf_set(&radius->upper, &radius->lower);
        if (!s)
            s = envelope_extract(&e, (int)c.expression->count - 1, radius, c);
        if (!s && c.reciprocal)
            s = bf_add_si(&e.power, &e.power, -2, BF_PREC_INF, BF_RNDN);
        if (!s)
            s = envelope_integral(bound, &e, radius, p);
        if (!s && bf_cmp(&bound->upper, &goal) <= 0) {
            s = symmetric_tail(bound, p);
            finished = !s;
            break;
        }
        if (s & BF_ST_MEM_ERROR)
            break;
        int oscillatory = oscillatory_tail(bound, radius, bits, c);
        if (!oscillatory) {
            s = 0;
            finished = 1;
            break;
        }
        if (oscillatory & BF_ST_MEM_ERROR) {
            s = oscillatory;
            break;
        }
        /* A recognized oscillation needs a longer asymptotic expansion range,
         * not the exponentially larger cutoff of its absolute envelope. */
        if (oscillatory == XC_MP_NO_CONVERGENCE) {
            s = 0;
            ++exponent;
            continue;
        }
        if (s) {
            s = 0;
            exponent = exponent < 8 ? exponent + 1 : exponent * 2;
            continue;
        }
        /* Jump over decades for algebraic tails, but verify the bound again
         * at the new radius. This is only a search heuristic, not a proof. */
        int jump = 1;
        if (!e.degree) {
            s = bf_add_si(&decay, &e.power, 1, BF_PREC_INF, BF_RNDN);
            bf_neg(&decay);
            slimb_t wanted = bound->upper.expn + (slimb_t)bits + 26;
            if (wanted > 0 && !s) {
                s = bf_set_si(&steps, wanted);
                if (!s)
                    s = bf_div(&steps, &steps, &decay, 64, BF_RNDU) & ~BF_ST_INEXACT;
                if (!s && bf_get_int32(&jump, &steps, 0))
                    jump = 1000001;
                if (jump < 1)
                    jump = 1;
            }
        }
        if (!s)
            exponent += jump;
    }
    if (!s && !finished)
        s = XC_MP_NO_TAIL_BOUND;
    envelope_clear(&e);
    bf_delete(&goal);
    bf_delete(&steps);
    bf_delete(&decay);
    return s;
}
static void add_work(xc_enclosure_work *total, const xc_enclosure_work *part) {
    total->panels += part->panels;
    total->evaluations += part->evaluations;
    if (total->working_bits < part->working_bits)
        total->working_bits = part->working_bits;
    if (total->order < part->order)
        total->order = part->order;
}
static int reduce_weight(int *numerator, unsigned *denominator) {
    if (!*denominator)
        return 0;
    uint64_t a = *numerator < 0 ? (uint64_t)-(int64_t)*numerator : (uint64_t)*numerator;
    uint64_t b = *denominator;
    while (b) {
        uint64_t remainder = a % b;
        a = b;
        b = remainder;
    }
    *numerator = (int)((int64_t)*numerator / (int64_t)a);
    *denominator /= (unsigned)a;
    int64_t degree = (int64_t)*numerator + *denominator - 1;
    return *denominator <= INT32_MAX && degree >= 0 && degree <= INT32_MAX;
}

int xc_expression_integrate_weighted_enclosed(xc_mp_context *context, xi *result,
                                              xc_expression *regular, int left_numerator,
                                              unsigned left_denominator, int right_numerator,
                                              unsigned right_denominator, limb_t bits,
                                              size_t capacity, xc_enclosure_work *work) {
    if (!context || !result || !regular || regular->owner != context || !work || !capacity ||
        bits < 2 || bits > BF_PREC_MAX / 4 || !reduce_weight(&left_numerator, &left_denominator) ||
        !reduce_weight(&right_numerator, &right_denominator))
        return BF_ST_INVALID_OP;
    *work = (xc_enclosure_work){0};
    bf_set_nan(&result->lower);
    bf_set_nan(&result->upper);
    xi a, b, part, total;
    xi *values[] = {&a, &b, &part, &total};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(context, values[i]);
    int s = xi_integer(&b, 1);
    if (!s && !left_numerator && !right_numerator) {
        s = xc_integrate_enclosed(context, result, xc_expression_taylor, regular, &a.lower,
                                  &b.upper, bits, capacity, work);
        goto finished;
    }
    int split =
        left_numerator && right_numerator && (left_denominator != 1 || right_denominator != 1);
    /* Equal endpoint weights share the transformed Jacobian and opposite
     * weight. Evaluate g(u^q/2)+g(1-u^q/2) under that single factor. */
    /* Two copies plus the mapping/Jacobian need at most 2*N+32 nodes.
     * Large regular factors retain the two-piece path and its node budget. */
    int paired = split && left_numerator == right_numerator &&
                 left_denominator == right_denominator &&
                 regular->count <= (XC_EXPRESSION_MAX_NODES - 32) / 2;
    unsigned pieces = split && !paired ? 2 : 1;
    int logarithmic_endpoint = xc_expression_endpoint_log(regular);
    xi_precision p = {context, bits + 96};
    for (unsigned i = 0; i < pieces && !s; ++i) {
        int right = split ? (int)i : !left_numerator && right_numerator;
        xc_expression *mapped = xc_expression_weighted_piece(
            regular, right ? right_numerator : left_numerator,
            right ? right_denominator : left_denominator, right ? left_numerator : right_numerator,
            right ? left_denominator : right_denominator, right, split, paired);
        xc_enclosure_work piece = {0};
        s = mapped ? (logarithmic_endpoint
                          ? xc_expression_integrate_enclosed(context, &part, mapped, &a, &b,
                                                             bits + 4, capacity, &piece)
                          : xc_integrate_enclosed(context, &part, xc_expression_taylor, mapped,
                                                  &a.lower, &b.upper, bits + 4, capacity, &piece))
                   : BF_ST_MEM_ERROR;
        /* A logarithmic endpoint can remain after the rational power has
         * been removed. The same tail prover then works on its milder
         * exponent; for example x^(-9/10)*log(x), x=u^10, becomes 100*log(u).
         * Keep the bounded fast path above, and prove any remaining improper
         * endpoint instead of treating it as a regular Taylor panel. */
        if (s && !(s & BF_ST_MEM_ERROR) && mapped && !logarithmic_endpoint) {
            add_work(work, &piece);
            piece = (xc_enclosure_work){0};
            s = xc_expression_integrate_enclosed(context, &part, mapped, &a, &b, bits + 4, capacity,
                                                 &piece);
        }
        add_work(work, &piece);
        if (p.bits < piece.working_bits)
            p.bits = piece.working_bits;
        if (!s)
            s = xi_add(&total, &total, &part, p);
        xc_expression_destroy(mapped);
    }
    if (!s && !xi_narrow_enough(&total, bits, p))
        s = XC_MP_NO_CONVERGENCE;
    if (!s)
        s = xi_set(result, &total);
finished:
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(values[i]);
    return s;
}

typedef struct {
    xi amplitude, power, rate, frequency, phase;
    unsigned logs;
    int trigonometric, cosine;
} finite_carrier;

/* Factor C*x^p*log(x)^k*exp(a*x+c)*sin/cos(b*x+d). Affine arguments and
 * monomials are proved structurally; no sampling or reference values enter
 * the dispatch. Products of exponential factors combine into one carrier. */
static int carrier_extract(finite_carrier *r, int index, int inverse, tail_context c) {
    const expression_node *node = c.expression->nodes + index;
    xi_precision p = c.precision;
    if (node->operation == XCMP_MUL || node->operation == XCMP_DIV) {
        int s = carrier_extract(r, node->left, inverse, c);
        return s ? s : carrier_extract(r, node->right, inverse ^ (node->operation == XCMP_DIV), c);
    }
    if (node->operation == EX_NEGATE) {
        int s = xi_neg(&r->amplitude, &r->amplitude);
        return s ? s : carrier_extract(r, node->left, inverse, c);
    }
    xi coefficient, power;
    xc_mp_interval_init(p.context, &coefficient);
    xc_mp_interval_init(p.context, &power);
    int s = 0, log_index = index, degree = 1;
    if (node->operation == XCMP_POW) {
        log_index = node->left;
        if (c.expression->nodes[log_index].operation == XCMP_LOG) {
            s = monomial(&coefficient, &power, node->right, c);
            if (!s && !zero(&power))
                s = XC_MP_NO_TAIL_BOUND;
            if (!s)
                s = constant_integer(&coefficient, &degree, p);
        }
    }
    const expression_node *log_node = c.expression->nodes + log_index;
    if (!s && !inverse && log_node->operation == XCMP_LOG &&
        c.expression->nodes[log_node->left].operation == EX_X) {
        if (degree < 1 || degree > POLY_DEGREE || r->logs + (unsigned)degree > POLY_DEGREE)
            s = XC_MP_NO_TAIL_BOUND;
        else
            r->logs += (unsigned)degree;
    } else if (!s && (node->operation == XCMP_EXP ||
                      (!inverse && !r->trigonometric &&
                       (node->operation == XCMP_SIN || node->operation == XCMP_COS)))) {
        polynomial *affine = poly_new(p.context);
        s = affine ? poly_extract(affine, node->left, c) : BF_ST_MEM_ERROR;
        for (unsigned i = 0; i < POLY_SIZE && !s; ++i)
            if (i != POLY_DEGREE && i != POLY_DEGREE + 1 && !zero(affine->coefficient + i))
                s = XC_MP_NO_TAIL_BOUND;
        if (!s && node->operation == XCMP_EXP) {
            s = xi_set(&coefficient, affine->coefficient + POLY_DEGREE);
            if (!s && inverse)
                s = xi_neg(&coefficient, &coefficient);
            if (!s)
                s = xi_exp(&coefficient, &coefficient, p);
            if (!s)
                s = xi_mul(&r->amplitude, &r->amplitude, &coefficient, p);
            if (!s)
                s = inverse ? xi_sub(&r->rate, &r->rate, affine->coefficient + POLY_DEGREE + 1, p)
                            : xi_add(&r->rate, &r->rate, affine->coefficient + POLY_DEGREE + 1, p);
        } else if (!s) {
            s = xi_set(&r->frequency, affine->coefficient + POLY_DEGREE + 1) |
                xi_set(&r->phase, affine->coefficient + POLY_DEGREE);
            r->trigonometric = 1;
            r->cosine = node->operation == XCMP_COS;
        }
        poly_free(affine);
    } else if (!s) {
        s = monomial(&coefficient, &power, index, c);
        if (!s)
            s = inverse ? xi_div(&r->amplitude, &r->amplitude, &coefficient, p)
                        : xi_mul(&r->amplitude, &r->amplitude, &coefficient, p);
        if (!s)
            s = inverse ? xi_sub(&r->power, &r->power, &power, p)
                        : xi_add(&r->power, &r->power, &power, p);
    }
    xc_mp_interval_clear(&coefficient);
    xc_mp_interval_clear(&power);
    return s;
}

/* Reject unsupported factor shapes before allocating wide coefficient arrays.
 * This matcher selects a factored carrier; carrier_extract still proves every
 * exponent and affine argument. Other representations use the general rules. */
static int carrier_form(const xc_expression *expression, int index) {
    const expression_node *node = expression->nodes + index;
    if (node->constant || node->operation == EX_X)
        return 1;
    switch (node->operation) {
    case XCMP_MUL:
    case XCMP_DIV:
        return carrier_form(expression, node->left) && carrier_form(expression, node->right);
    case XCMP_POW:
        return expression->nodes[node->right].constant && carrier_form(expression, node->left);
    case EX_NEGATE:
    case XCMP_SQRT:
        return carrier_form(expression, node->left);
    case XCMP_LOG:
        return expression->nodes[node->left].operation == EX_X;
    case XCMP_EXP:
    case XCMP_SIN:
    case XCMP_COS:
        return 1;
    default:
        return 0;
    }
}

/* Integral_0^1 t^(q-1)*(log(L)+log(t))^k dt. Replacing log(L) by
 * |log(L)| and subtraction by addition bounds its absolute integrand. */
static int logarithmic_weight(xi *moment, const xi *q, const xi *log_l, unsigned k, int absolute,
                              xi_precision p) {
    xi power, term;
    xc_mp_interval_init(p.context, &power);
    xc_mp_interval_init(p.context, &term);
    int s = xi_integer(&power, 1);
    if (!s)
        s = xi_div(moment, &power, q, p);
    for (unsigned j = 1; j <= k && !s; ++j) {
        s = xi_mul(&power, &power, log_l, p) | xi_scale(&term, moment, j, 1, p);
        if (!s)
            s = absolute ? xi_add(&term, &power, &term, p) : xi_sub(&term, &power, &term, p);
        if (!s)
            s = xi_div(moment, &term, q, p);
    }
    xc_mp_interval_clear(&power);
    xc_mp_interval_clear(&term);
    return s;
}

/* With z=(a+i*b)*L, the complex exponential coefficients satisfy
 * c_(n+1)=z*c_n/(n+1). For integer R>=|aL|+|bL|, |c_n|<=R^n/n!.
 * After term N, the absolute log moment decreases with n, so the tail
 * is bounded by its first omitted majorant divided by 1-R/(N+2).
 * p>-1 proves integrability at zero and permits termwise integration. */
static int carrier_moment(xi *result, tail_context c, const xi *length, limb_t bits,
                          xc_enclosure_work *work) {
    if (!carrier_form(c.expression, (int)c.expression->count - 1))
        return XC_MP_NO_TAIL_BOUND;
    xi_precision p = c.precision;
    finite_carrier r;
    xi one, q, log_l, abs_log, factor, real, imag, next_real, next_imag, term, sum, moment, bound,
        majorant, radius, denominator;
    xi *v[] = {&r.amplitude, &r.power, &r.rate, &r.frequency, &r.phase,  &one,       &q,
               &log_l,       &abs_log, &factor, &real,        &imag,     &next_real, &next_imag,
               &term,        &sum,     &moment, &bound,       &majorant, &radius,    &denominator};
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = 0, limit = 0;
    /* Re-extract at the wider precision: widening arithmetic alone cannot
     * recover digits lost while parsing the carrier parameters. e^R<2^(2R)
     * bounds cancellation in this direct Taylor representation. */
    for (unsigned attempt = 0; attempt < 2 && !s; ++attempt) {
        r.logs = 0;
        r.trigonometric = 0;
        r.cosine = 1;
        s = xi_integer(&r.amplitude, 1) | xi_integer(&r.power, 0) | xi_integer(&r.rate, 0) |
            xi_integer(&r.frequency, 0) | xi_integer(&r.phase, 0) | xi_integer(&one, 1);
        c.precision = p;
        if (!s)
            s = carrier_extract(&r, (int)c.expression->count - 1, 0, c);
        if (!s)
            s = xi_add(&q, &r.power, &one, p) | xi_mul(&r.rate, &r.rate, length, p) |
                xi_mul(&r.frequency, &r.frequency, length, p);
        if (!s && !positive(&q))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s)
            s = xi_magnitude(&real.upper, &r.rate) | xi_magnitude(&imag.upper, &r.frequency);
        if (!s)
            s = bf_add(&radius.upper, &real.upper, &imag.upper, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
        if (!s && bf_get_int32(&limit, &radius.upper, 0))
            s = XC_MP_NO_TAIL_BOUND;
        if (!s) {
            s = xi_integer(&denominator, limit);
            if (!s && bf_cmp(&denominator.upper, &radius.upper) < 0) {
                if (limit == INT32_MAX)
                    s = XC_MP_NO_TAIL_BOUND;
                else
                    ++limit;
            }
        }
        /* Beyond this range, Taylor cancellation needs more bits than the
         * requested answer; use the existing interval subdivision instead. */
        if (!s && (limb_t)limit > bits + 64)
            s = XC_MP_NO_TAIL_BOUND;
        if (!s && !limit)
            break;
        if (!s && !attempt)
            p.bits += 2 * (limb_t)limit;
    }
    if (!s)
        s = xi_integer(&majorant, 1) | xi_integer(&sum, 0) |
            xc_interval_operation(&factor, length, &q, XCMP_POW, p);
    if (!s && r.logs) {
        s = xi_log(&log_l, length, p);
        if (!s)
            s = xi_magnitude(&abs_log.upper, &log_l);
        if (!s)
            s = bf_set(&abs_log.lower, &abs_log.upper);
    }
    if (!s)
        s = xi_mul(&factor, &factor, &r.amplitude, p);
    if (!s)
        s = r.trigonometric ? xi_sin_cos(&real, &r.phase, 1, p) | xi_sin_cos(&imag, &r.phase, 0, p)
                            : xi_integer(&real, 1) | xi_integer(&imag, 0);
    int accepted = 0;
    for (limb_t n = 0; !s && n < 2 * p.bits + 256; ++n) {
        s = logarithmic_weight(&moment, &q, &log_l, r.logs, 0, p);
        if (!s)
            s = xi_mul(&term, r.cosine ? &real : &imag, &moment, p);
        if (!s)
            s = xi_add(&sum, &sum, &term, p) | xi_add(&q, &q, &one, p) |
                xi_scale(&majorant, &majorant, limit, n + 1, p);
        if (!s && n + 2 > (limb_t)limit) {
            s = logarithmic_weight(&bound, &q, &abs_log, r.logs, 1, p);
            if (!s)
                s = xi_mul(&bound, &bound, &majorant, p) |
                    xi_scale(&denominator, &one, n + 2 - limit, n + 2, p);
            if (!s)
                s = xi_div(&bound, &bound, &denominator, p);
            if (!s)
                s = symmetric_tail(&bound, p);
            if (!s)
                s = xi_add(&term, &sum, &bound, p);
            if (!s)
                s = xi_mul(result, &term, &factor, p);
            if (!s && xc_enclosure_meets_accuracy(p.context, result, bits)) {
                accepted = 1;
                work->evaluations += n + 1;
                if (work->working_bits < p.bits)
                    work->working_bits = p.bits;
                break;
            }
        }
        if (!s)
            s = xi_mul(&next_real, &r.rate, &real, p) | xi_mul(&term, &r.frequency, &imag, p);
        if (!s)
            s = xi_sub(&next_real, &next_real, &term, p) |
                xi_mul(&next_imag, &r.frequency, &real, p) | xi_mul(&term, &r.rate, &imag, p);
        if (!s)
            s = xi_add(&next_imag, &next_imag, &term, p);
        if (!s)
            s = xi_scale(&real, &next_real, 1, n + 1, p) | xi_scale(&imag, &next_imag, 1, n + 1, p);
    }
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_clear(v[i]);
    return s ? s : accepted ? 0 : (int)XC_MP_NO_TAIL_BOUND;
}

/* For g=sin(x) H(cos(x)) and H even, g(pi-x)=g(x). An affine L
 * satisfies L(x)+L(pi-x)=2L(pi/2). Thus the moment over [a,pi-a]
 * equals 2L(pi/2) times the integral of H from 0 to cos(a).
 * An interval enclosing pi is never an exact endpoint identity. Enclose
 * the signed integral on the remaining sliver by length times range. */
static int trig_piece(xi *result, xc_expression *expression, const xi *a, const xi *b,
                      limb_t bits, size_t capacity, xi_precision p, xc_enclosure_work *work) {
    xc_expression *h, *weight;
    int op = xc_expression_trig_kernel(expression, &h, &weight);
    if (op < 0)
        return XI_ANALYTIC_UNSUPPORTED;
    xi lo, hi, pi, mirror, domain, delta, correction, scale, u, v;
    xi *all[] = {&lo, &hi, &pi, &mirror, &domain, &delta, &correction, &scale, &u, &v};
    for (unsigned i = 0; i < sizeof(all)/sizeof(*all); ++i)
        xc_mp_interval_init(p.context, all[i]);
    int cosine = op == XCMP_SIN;
    int s = 0;
    if (weight) {
        s = (bf_const_pi(&pi.lower, p.bits, BF_RNDD) |
             bf_const_pi(&pi.upper, p.bits, BF_RNDU)) & ~BF_ST_INEXACT;
        if (!s)
            s = xi_sub(&mirror, &pi, a, p);
        if (!s)
            s = xi_sub(&delta, b, &mirror, p);
        /* This cutoff only avoids expensive, unpromising trials. */
        if (!s && (delta.lower.expn > -(slimb_t)(bits / 4) ||
                   delta.upper.expn > -(slimb_t)(bits / 4)))
            s = XI_ANALYTIC_UNSUPPORTED;
        if (!s)
            s = bf_set(&domain.lower, bf_cmp(&mirror.lower, &b->lower) < 0 ? &mirror.lower : &b->lower) |
                bf_set(&domain.upper, bf_cmp(&mirror.upper, &b->upper) > 0 ? &mirror.upper : &b->upper);
        if (!s) {
            s = xc_expression_taylor(p.context, &u, &domain, 0, p.bits, expression);
            ++work->evaluations;
        }
        if (!s)
            s = xi_mul(&correction, &delta, &u, p);
        if (!s)
            s = xi_scale(&u, &pi, 1, 2, p);
        if (!s) {
            s = xc_expression_taylor(p.context, &v, &u, 0, p.bits, weight);
            ++work->evaluations;
        }
        if (!s)
            s = xi_scale(&scale, &v, 2, 1, p);
        if (!s)
            s = xi_integer(&lo, 0);
    } else {
        s = xi_sin_cos(&lo, cosine ? b : a, cosine, p);
    }
    if (!s)
        s = xi_sin_cos(&hi, cosine ? a : b, cosine, p);
    xc_expression *primitive = s ? NULL : xc_expression_primitive(h);
    if (!s && primitive) {
        s = xc_expression_taylor(p.context, &u, &lo, 0, p.bits, primitive);
        ++work->evaluations;
        if (!s) {
            s = xc_expression_taylor(p.context, &v, &hi, 0, p.bits, primitive);
            ++work->evaluations;
        }
        if (!s)
            s = xi_sub(result, &v, &u, p);
    } else if (!s && h->nodes[h->count - 1].degree >= 0) {
        xc_enclosure_work part = {0};
        s = xc_integrate_enclosed_bounds(p.context, result, xc_expression_taylor, h, &lo, &hi,
                                         bits + 8, capacity, &part);
        add_work(work, &part);
    } else if (!s)
        s = XI_ANALYTIC_UNSUPPORTED;
    if (!s && weight) {
        s = xi_mul(result, result, &scale, p);
        if (!s)
            s = xi_add(result, result, &correction, p);
    }
    if (!s && !xc_enclosure_meets_accuracy(p.context, result, bits))
        s = XI_ANALYTIC_UNSUPPORTED;
    for (unsigned i = 0; i < sizeof(all)/sizeof(*all); ++i)
        xc_mp_interval_clear(all[i]);
    xc_expression_destroy(weight);
    xc_expression_destroy(h);
    return s;
}

static int finite_piece(xc_mp_context *context, xi *result, xc_expression *expression, const xi *a,
                        const xi *b, limb_t bits, size_t capacity, xc_enclosure_work *work) {
    xi_precision p = {context, bits + 96};
    xi left, right, radius, tail, one, delta, width, minimum, coefficients[2], tails;
    xi *v[] = {&left,    &right,       &radius,          &tail, &one, &delta, &width,
               &minimum, coefficients, coefficients + 1, &tails};
    for (unsigned i = 0; i < 11; ++i)
        xc_mp_interval_init(context, v[i]);
    int s = xi_set(&left, a) | xi_set(&right, b) | xi_integer(&one, 1) | xi_integer(&tails, 0);
    xc_expression *primitive = xc_expression_primitive(expression);
    for (unsigned attempt = 0; !s && primitive && attempt < 2; ++attempt) {
        /* Endpoint evaluation has no quadrature sum: start with one guard
         * limb. Cancellation can request the wider integration precision.
         * The same final enclosure-width test accepts either result. */
        xi_precision endpoint_precision = {context, attempt ? p.bits : bits + 32};
        /* Endpoint subtraction is valid only after proving the original
         * function is defined throughout the interval. In particular,
         * log(abs(b))-log(abs(a)) must not hide a pole of 1/x. */
        s = bf_set(&width.lower, &a->lower) | bf_set(&width.upper, &b->upper);
        if (!s && !expression->nodes[expression->count - 1].real_signs) {
            xc_expression *domain =
                expression->primitive_domain ? expression->primitive_domain : expression;
            s = xc_expression_taylor(context, coefficients, &width, 0, endpoint_precision.bits,
                                     domain);
            ++work->evaluations;
        }
        for (unsigned i = 0; i < 2 && !s; ++i) {
            s = xc_expression_taylor(context, coefficients + i, i ? b : a, 0,
                                     endpoint_precision.bits, primitive);
            ++work->evaluations;
        }
        if (!s)
            s = xi_sub(result, coefficients + 1, coefficients, endpoint_precision);
        if ((s & BF_ST_MEM_ERROR) || (!s && xc_enclosure_meets_accuracy(context, result, bits)))
            goto finished;
        if (s) {
            s = 0;
            break;
        }
    }
    if (!s && !primitive) {
        int candidate = trig_piece(result, expression, a, b, bits, capacity, p, work);
        if (!candidate || (candidate & BF_ST_MEM_ERROR)) {
            s = candidate;
            goto finished;
        }
    }
    if (!s && zero(a) && positive(b)) {
        tail_context c = {expression, p, NULL, 1, 0};
        int candidate = carrier_moment(result, c, b, bits, work);
        if (!candidate || (candidate & BF_ST_MEM_ERROR)) {
            s = candidate;
            goto finished;
        }
    }
    /* Exact unit endpoints admit x^alpha (1-x)^beta extraction. The
     * exponent identities hold on (0,1), where both bases are positive.
     * Remaining logarithms are transformed with the power; the mapped
     * integral proves their endpoint tails. Uncertain endpoints keep the
     * general endpoint-bound path. */
    if (!s && zero(a) && !bf_cmp(&b->lower, &one.lower) && !bf_cmp(&b->upper, &one.upper)) {
        xc_expression *regular = NULL;
        int numerator[2];
        unsigned denominator[2];
        s = xc_expression_endpoint_weights(expression, &regular, numerator, denominator);
        if (!s && regular) {
            xc_enclosure_work mapped = {0};
            s = xc_expression_integrate_weighted_enclosed(context, result, regular, numerator[0],
                                                          denominator[0], numerator[1],
                                                          denominator[1], bits, capacity, &mapped);
            add_work(work, &mapped);
            xc_expression_destroy(regular);
            goto finished;
        }
        xc_expression_destroy(regular);
    }
    if (!s)
        s = xi_sub(&width, b, a, p);
    int trim[2] = {0, 0};
    limb_t coordinate_bits = 0;
    const xi *ends[] = {a, b};
    for (unsigned i = 0; i < 2 && !s; ++i) {
        int domain = xc_expression_taylor(context, coefficients, ends[i], 1, p.bits, expression);
        ++work->evaluations;
        if (domain & BF_ST_MEM_ERROR)
            s = domain;
        else
            trim[i] = domain != 0;
    }
    if (!s && (trim[0] || trim[1])) {
        if (!positive(&width))
            s = XC_MP_NO_CONVERGENCE;
        if (!s)
            s = xi_scale(&minimum, &one, 4, 1, p);
        if (!s)
            s = xi_div(&minimum, &minimum, &width, p);
    }
    for (unsigned i = 0; i < 2 && !s; ++i)
        if (trim[i]) {
            tail_context c = {expression, p, ends[i], i ? -1 : 1, 1};
            s = find_tail(&radius, &tail, &minimum.upper, bits, c);
            /* A cutoff delta=1/radius can be far below one ulp of a nonzero
             * endpoint. Retain the gap plus 64 coordinate bits. The omitted
             * tail already has 24 error-budget guard bits; final acceptance
             * still checks the complete integral at its requested accuracy. */
            if (!s)
                s = xi_magnitude(&delta.upper, ends[i]);
            if (!s && !bf_is_zero(&delta.upper)) {
                slimb_t gap = delta.upper.expn + radius.upper.expn;
                if (gap > 0) {
                    if ((limb_t)gap > BF_PREC_MAX / 4 - 64)
                        s = XC_MP_NO_CONVERGENCE;
                    else if (p.bits < 64 + (limb_t)gap)
                        p.bits = 64 + (limb_t)gap;
                    coordinate_bits = p.bits;
                }
            }
            if (!s)
                s = xi_div(&delta, &one, &radius, p);
            if (!s)
                s = i ? xi_sub(&right, b, &delta, p) : xi_add(&left, a, &delta, p);
            if (!s)
                s = xi_add(&tails, &tails, &tail, p);
        }
    /* The tail certificates prove both domain and convergence near trimmed
     * endpoints. Together with the remaining closed interior, this permits
     * an elementary primitive evaluated at its continuous endpoint limits.
     * Its difference already covers the entire interval: do not add tails. */
    if (!s && primitive && (trim[0] || trim[1])) {
        int candidate = bf_set(&width.lower, &left.lower) | bf_set(&width.upper, &right.upper);
        if (!candidate)
            candidate = xc_expression_taylor(context, coefficients, &width, 0, p.bits, expression);
        ++work->evaluations;
        for (unsigned i = 0; i < 2 && !candidate; ++i) {
            candidate =
                xc_expression_taylor(context, coefficients + i, i ? b : a, 0, p.bits, primitive);
            ++work->evaluations;
        }
        if (!candidate)
            candidate = xi_sub(result, coefficients + 1, coefficients, p);
        if (candidate & BF_ST_MEM_ERROR) {
            s = candidate;
            goto finished;
        }
        if (!candidate && xc_enclosure_meets_accuracy(context, result, bits))
            goto finished;
    }
    xc_enclosure_work part = {0};
    if (!s)
        s = xi_integrate_bounds(context, result, xc_expression_taylor, expression, &left, &right,
                                bits + (trim[0] || trim[1] ? 8 : 0), capacity, coordinate_bits,
                                &part);
    add_work(work, &part);
    if (!s)
        s = xi_add(result, result, &tails, p);
finished:
    for (unsigned i = 0; i < 11; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int valid_bound(const xi *x) {
    return xi_valid(x) || (x->lower.expn == BF_EXP_INF && x->upper.expn == BF_EXP_INF &&
                           x->lower.sign == x->upper.sign);
}
int xc_expression_integrate_enclosed(xc_mp_context *context, xi *result, xc_expression *expression,
                                     const xi *a, const xi *b, limb_t bits, size_t capacity,
                                     xc_enclosure_work *work) {
    if (!context || !result || !expression || expression->owner != context || !a || !b || !work ||
        !capacity || !valid_bound(a) || !valid_bound(b) || bits < 2 || bits > BF_PREC_MAX / 8)
        return BF_ST_INVALID_OP;
    *work = (xc_enclosure_work){0};
    bf_set_nan(&result->lower);
    bf_set_nan(&result->upper);
    int reverse = bf_cmp(&a->lower, &b->lower) > 0;
    const xi *start = reverse ? b : a, *end = reverse ? a : b;
    int infinite_left = start->lower.expn == BF_EXP_INF,
        infinite_right = end->upper.expn == BF_EXP_INF;
    if ((infinite_left && !start->lower.sign) || (infinite_right && end->upper.sign))
        return BF_ST_INVALID_OP;
    if (start->lower.sign && !end->upper.sign && !bf_cmp(&start->lower, &start->upper) &&
        !bf_cmp(&end->lower, &end->upper) && !bf_cmpu(&start->lower, &end->upper)) {
        int parity = xc_expression_parity(expression);
        if (parity < 0 && !infinite_left && !infinite_right) {
            xc_expression *reduced = xc_expression_without_odd_terms(expression);
            if (reduced) {
                int status = xc_expression_integrate_enclosed(context, result, reduced, a, b, bits,
                                                              capacity, work);
                xc_expression_destroy(reduced);
                return status;
            }
        }
        if (parity >= 0) {
            xi zero, domain, range;
            xc_mp_interval_init(context, &zero);
            xc_mp_interval_init(context, &domain);
            xc_mp_interval_init(context, &range);
            int s = 0, bounded = 0;
            /* A finite bounded odd function integrates to zero. If a domain
             * check fails, prove convergence on a half interval first. This
             * must never turn ordinary integral(1/x,-1,1) into a PV. */
            if (parity && !infinite_left) {
                s = bf_set(&domain.lower, &start->lower) | bf_set(&domain.upper, &end->upper);
                if (!s)
                    s = xc_expression_taylor(context, &range, &domain, 0, bits + 96, expression);
                work->evaluations = 1;
                work->working_bits = bits + 96;
                bounded = !s;
                if (!(s & BF_ST_MEM_ERROR))
                    s = 0;
            }
            if (!s && !bounded) {
                xc_enclosure_work half = {0};
                enum xc_mp_accuracy saved = context->accuracy;
                if (parity)
                    context->accuracy = XC_MP_ABSOLUTE;
                s = xc_expression_integrate_enclosed(context, &range, expression, &zero, end,
                                                     parity ? 16 : bits + 2, capacity, &half);
                context->accuracy = saved;
                add_work(work, &half);
            }
            if (!s)
                s = parity ? xi_integer(result, 0)
                           : xi_scale(result, &range, reverse ? -2 : 2, 1,
                                      (xi_precision){context, work->working_bits});
            if (!s && !xc_enclosure_meets_accuracy(context, result, bits))
                s = XC_MP_NO_CONVERGENCE;
            xc_mp_interval_clear(&zero);
            xc_mp_interval_clear(&domain);
            xc_mp_interval_clear(&range);
            return s;
        }
    }
    limb_t accuracy = bits;
    if (!infinite_left && infinite_right && zero(start)) {
        tail_context c = {expression, {context, bits + 96}, NULL, 1, 0};
        int candidate = rational_moment(result, c);
        if (candidate && !(candidate & BF_ST_MEM_ERROR))
            candidate = oscillatory_moment(result, c);
        if (candidate & BF_ST_MEM_ERROR)
            return candidate;
        if (!candidate && xc_enclosure_meets_accuracy(context, result, bits)) {
            work->working_bits = c.precision.bits;
            return reverse ? xi_neg(result, result) : 0;
        }
    }
    int s = 0;
    xi left, right, radius, tail, tails, part, zero, minimum, inverse;
    xi *v[] = {&left, &right, &radius, &tail, &tails, &part, &zero, &minimum, &inverse};
    for (unsigned i = 0; i < 9; ++i)
        xc_mp_interval_init(context, v[i]);
    for (unsigned attempt = 0; attempt < 6; ++attempt) {
        xi_precision p = {context, accuracy + 96};
        work->working_bits = p.bits;
        s = xi_integer(&tails, 0) | xi_integer(&zero, 0) | xi_integer(&minimum, 1);
        if (!s && !infinite_left)
            s = xi_set(&left, start);
        if (!s && !infinite_right)
            s = xi_set(&right, end);
        if (!s && infinite_left && !infinite_right)
            s = xi_magnitude(&minimum.upper, end);
        if (!s && infinite_right && !infinite_left)
            s = xi_magnitude(&minimum.upper, start);
        for (unsigned i = 0; i < 2 && !s; ++i)
            if (i ? infinite_right : infinite_left) {
                tail_context c = {expression, p, NULL, i ? 1 : -1, 0};
                xc_expression *transformed = NULL;
                int transformed_status =
                    reciprocal_rational(&transformed, expression, c.direction, p);
                if (!transformed_status) {
                    slimb_t exponent = minimum.upper.expn > 1 ? minimum.upper.expn : 1;
                    s = xi_integer(&radius, 1) | xi_integer(&inverse, 1);
                    if (!s)
                        s = bf_mul_2exp(&radius.lower, exponent, BF_PREC_INF, BF_RNDN);
                    if (!s)
                        s = bf_set(&radius.upper, &radius.lower);
                    if (!s)
                        s = xi_div(&inverse, &inverse, &radius, p);
                    if (!s)
                        s = finite_piece(context, &tail, transformed, &zero, &inverse, accuracy + 8,
                                         capacity, work);
                    xc_expression_destroy(transformed);
                } else if (transformed_status & BF_ST_MEM_ERROR)
                    s = transformed_status;
                else
                    s = find_tail(&radius, &tail, &minimum.upper, accuracy, c);
                if (!s)
                    s = i ? xi_set(&right, &radius) : xi_neg(&left, &radius);
                if (!s)
                    s = xi_add(&tails, &tails, &tail, p);
            }
        if (!s && infinite_left && infinite_right) {
            /* A whole-line ordinary integral requires each side to converge.
             * Never infer this from cancellation between the two tails. */
            s = finite_piece(context, result, expression, &left, &zero, accuracy, capacity, work);
            if (!s)
                s = finite_piece(context, &part, expression, &zero, &right, accuracy, capacity,
                                 work);
            if (!s)
                s = xi_add(result, result, &part, p);
        } else if (!s)
            s = finite_piece(context, result, expression, &left, &right, accuracy, capacity, work);
        if (!s)
            s = xi_add(result, result, &tails, p);
        if (s || xi_narrow_enough(result, bits, p))
            break;
        s = XC_MP_NO_CONVERGENCE;
        if (accuracy > BF_PREC_MAX / 4)
            break;
        accuracy *= 2;
    }
    if (!s && reverse)
        s = xi_neg(result, result);
    for (unsigned i = 0; i < 9; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
int xc_expression_infinity_pv_enclosed(xc_mp_context *context, xi *result,
                                       xc_expression *expression, limb_t bits, size_t capacity,
                                       xc_enclosure_work *work) {
    if (!context || !expression || expression->owner != context || !result || !work || bits < 2 ||
        bits > BF_PREC_MAX / 8)
        return BF_ST_INVALID_OP;
    xc_expression *pair = xc_expression_symmetric_pair(expression);
    if (!pair)
        return BF_ST_MEM_ERROR;
    xi zero, infinity, point, one, minus_one, part;
    xi *v[] = {&zero, &infinity, &point, &one, &minus_one, &part};
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_init(context, v[i]);
    int s = xi_integer(&zero, 0) | xc_mp_interval_parse(&infinity, "inf", bits + 96);
    xc_enclosure_work local = {0}, check = {0};
    int at_origin = s ? s : xc_expression_taylor(context, &point, &zero, 0, bits + 96, expression);
    if (at_origin & BF_ST_MEM_ERROR)
        s = at_origin;
    else if (at_origin && !s) {
        /* Pairing must not turn an interior pole into a second, implicit PV.
         * Prove each one-sided ordinary integral near the origin first. */
        s = xi_integer(&one, 1) | xi_integer(&minus_one, -1);
        if (!s)
            s = xc_expression_integrate_enclosed(context, &part, expression, &minus_one, &zero,
                                                 bits, capacity, &check);
        add_work(&local, &check);
        if (!s)
            s = xc_expression_integrate_enclosed(context, &part, expression, &zero, &one, bits,
                                                 capacity, &check);
        add_work(&local, &check);
    }
    if (!s)
        s = xc_expression_integrate_enclosed(context, result, pair, &zero, &infinity, bits,
                                             capacity, work);
    if (!s)
        add_work(work, &local);
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_clear(v[i]);
    xc_expression_destroy(pair);
    return s;
}
