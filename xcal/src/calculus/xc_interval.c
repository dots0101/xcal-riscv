/* SPDX-License-Identifier: MIT */
#include "xc_interval_internal.h"

#define DOWN BF_RNDD
#define UP BF_RNDU
#define FATAL                                                                                      \
    (BF_ST_INVALID_OP | BF_ST_DIVIDE_ZERO | BF_ST_OVERFLOW | BF_ST_UNDERFLOW | BF_ST_MEM_ERROR)

void xc_mp_interval_init(xc_mp_context *c, xi *v) {
    bf_init(&c->bf, &v->lower);
    bf_init(&c->bf, &v->upper);
}
void xc_mp_interval_clear(xi *v) {
    bf_delete(&v->lower);
    bf_delete(&v->upper);
}
int xi_valid(const xi *v) {
    return bf_is_finite(&v->lower) && bf_is_finite(&v->upper) && bf_cmp(&v->lower, &v->upper) <= 0;
}
int xi_zero_in(const xi *v) {
    return (v->lower.sign || bf_is_zero(&v->lower)) && (!v->upper.sign || bf_is_zero(&v->upper));
}
static int finish(xi *r, xi *temporary, int status) {
    bf_t old = r->lower;
    r->lower = temporary->lower;
    temporary->lower = old;
    old = r->upper;
    r->upper = temporary->upper;
    temporary->upper = old;
    xc_mp_interval_clear(temporary);
    if (status & FATAL)
        return status & FATAL;
    return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
}
int xc_mp_interval_parse(xi *v, const char *text, limb_t bits) {
    if (!v || !text || bits < BF_PREC_MIN || bits > BF_PREC_MAX)
        return BF_ST_INVALID_OP;
    const char *end;
    int status = bf_atof(&v->lower, text, &end, 10, bits, DOWN);
    if (end == text || *end)
        return BF_ST_INVALID_OP;
    status |= bf_atof(&v->upper, text, &end, 10, bits, UP);
    int infinite = v->lower.expn == BF_EXP_INF && v->upper.expn == BF_EXP_INF &&
                   v->lower.sign == v->upper.sign;
    return (status & FATAL) || (!xi_valid(v) && !infinite) ? BF_ST_INVALID_OP : 0;
}
char *xc_enclosure_decimal(const bf_t *value, unsigned digits, int upper_bound) {
    if (!value || !bf_is_finite(value) || !digits || digits > 10000000)
        return NULL;
    size_t length;
    /* libbf's decimal formatter first removes the sign. Its directed mode
     * therefore applies to the magnitude, unlike ordinary bf arithmetic. */
    bf_rnd_t mode = (upper_bound != value->sign) ? BF_RNDU : BF_RNDD;
    char *text = bf_ftoa(&length, value, 10, digits, mode | BF_FTOA_FORMAT_FIXED);
    if (!text)
        return NULL;
    bf_t parsed;
    bf_init(value->ctx, &parsed);
    const char *end;
    limb_t precision = value->len * LIMB_BITS + 64;
    if (precision < (limb_t)digits * 4 + 64)
        precision = (limb_t)digits * 4 + 64;
    int s = bf_atof(&parsed, text, &end, 10, precision, upper_bound ? BF_RNDD : BF_RNDU);
    int compare = bf_cmp(&parsed, value);
    int valid = !(s & FATAL) && !*end && (upper_bound ? compare >= 0 : compare <= 0);
    bf_delete(&parsed);
    if (!valid) {
        bf_free(value->ctx, text);
        return NULL;
    }
    return text;
}
int xi_set(xi *r, const xi *a) {
    if (r == a)
        return xi_valid(a) ? 0 : BF_ST_INVALID_OP;
    int status = bf_set(&r->lower, &a->lower) | bf_set(&r->upper, &a->upper);
    return (status & FATAL) || !xi_valid(r) ? BF_ST_INVALID_OP : 0;
}
int xi_point(xi *r, const bf_t *a) { return bf_set(&r->lower, a) | bf_set(&r->upper, a); }
int xi_integer(xi *r, int64_t a) { return bf_set_si(&r->lower, a) | bf_set_si(&r->upper, a); }
int xi_neg(xi *r, const xi *a) {
    int status = 0;
    if (r == a) {
        /* Reversing the endpoints also transfers their limb ownership. */
        bf_t lower = r->lower;
        r->lower = r->upper;
        r->upper = lower;
    } else {
        status = bf_set(&r->lower, &a->upper) | bf_set(&r->upper, &a->lower);
    }
    bf_neg(&r->lower);
    bf_neg(&r->upper);
    if (status & FATAL)
        return status & FATAL;
    return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
}
int xi_add(xi *r, const xi *a, const xi *b, xi_precision p) {
    /* Endpoints are independent; libbf handles aliasing within each sum. */
    int status = bf_add(&r->lower, &a->lower, &b->lower, p.bits, DOWN);
    status |= bf_add(&r->upper, &a->upper, &b->upper, p.bits, UP);
    if (status & FATAL)
        return status & FATAL;
    return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
}
int xi_sub(xi *r, const xi *a, const xi *b, xi_precision p) {
    if (r != b) {
        /* Only the subtrahend crosses endpoints. Reusing the minuend or a
         * separate output is safe without an additional pair of buffers. */
        int status = bf_sub(&r->lower, &a->lower, &b->upper, p.bits, DOWN);
        status |= bf_sub(&r->upper, &a->upper, &b->lower, p.bits, UP);
        if (status & FATAL)
            return status & FATAL;
        return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
    }
    xi t;
    xc_mp_interval_init(p.context, &t);
    int status = bf_sub(&t.lower, &a->lower, &b->upper, p.bits, DOWN);
    status |= bf_sub(&t.upper, &a->upper, &b->lower, p.bits, UP);
    return finish(r, &t, status);
}
int xi_mul(xi *r, const xi *a, const xi *b, xi_precision p) {
    xi temporary;
    xi *t = r == a || r == b ? &temporary : r;
    if (t == &temporary)
        xc_mp_interval_init(p.context, t);
    bf_t product;
    bf_init(&p.context->bf, &product);
    const bf_t *av[] = {&a->lower, &a->upper}, *bv[] = {&b->lower, &b->upper};
    unsigned pairs[4] = {0, 1, 2, 3}, count = 4;
    int ap = !a->lower.sign, an = a->upper.sign || bf_is_zero(&a->upper);
    int bp = !b->lower.sign, bn = b->upper.sign || bf_is_zero(&b->upper);
    if (ap && bp) {
        pairs[0] = 0;
        pairs[1] = 3;
        count = 2;
    } else if (ap && bn) {
        pairs[0] = 2;
        pairs[1] = 1;
        count = 2;
    } else if (an && bp) {
        pairs[0] = 1;
        pairs[1] = 2;
        count = 2;
    } else if (an && bn) {
        pairs[0] = 3;
        pairs[1] = 0;
        count = 2;
    } else if (ap) {
        pairs[0] = 2;
        pairs[1] = 3;
        count = 2;
    } else if (an) {
        pairs[0] = 1;
        pairs[1] = 0;
        count = 2;
    } else if (bp) {
        pairs[0] = 1;
        pairs[1] = 3;
        count = 2;
    } else if (bn) {
        pairs[0] = 2;
        pairs[1] = 0;
        count = 2;
    }
    if (a == b) {
        int lower_larger = bf_cmpu(&a->lower, &a->upper) > 0;
        pairs[0] = lower_larger ? 3 : 0;
        pairs[1] = lower_larger ? 0 : 3;
        count = 2;
    }
    if (bf_cmp(&a->lower, &a->upper) == 0 && bf_cmp(&b->lower, &b->upper) == 0) {
        pairs[0] = 0;
        count = 1;
    }
    int status = 0;
    if (count == 2) {
        /* The sign cases above identify the exact extrema. Round each one
         * directly: copying full products and comparing them cannot improve
         * the enclosure. The temporary keeps all output/input aliases safe. */
        if (a == b && xi_zero_in(a))
            bf_set_zero(&t->lower, 0);
        else
            status = bf_mul(&t->lower, av[pairs[0] / 2], bv[pairs[0] % 2], p.bits, DOWN);
        status |= bf_mul(&t->upper, av[pairs[1] / 2], bv[pairs[1] % 2], p.bits, UP);
        bf_delete(&product);
        if (t == &temporary)
            return finish(r, t, status);
        if (status & FATAL)
            return status & FATAL;
        return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
    }
    for (unsigned k = 0; k < count; ++k) {
        /* A finite binary product is exact at full limb precision. Compute it
         * once, select exact extrema, then round only the two final bounds. */
        status |= bf_mul(&product, av[pairs[k] / 2], bv[pairs[k] % 2], BF_PREC_INF, BF_RNDN);
        if (!k || bf_cmp(&product, &t->lower) < 0)
            status |= bf_set(&t->lower, &product);
        if (!k || bf_cmp(&product, &t->upper) > 0)
            status |= bf_set(&t->upper, &product);
    }
    if (a == b && xi_zero_in(a))
        bf_set_zero(&t->lower, 0);
    status |= bf_round(&t->lower, p.bits, DOWN) | bf_round(&t->upper, p.bits, UP);
    bf_delete(&product);
    if (t == &temporary)
        return finish(r, t, status);
    if (status & FATAL)
        return status & FATAL;
    return xi_valid(r) ? 0 : BF_ST_INVALID_OP;
}
int xi_pow_ui(xi *r, const xi *a, unsigned exponent, xi_precision p) {
    if (!exponent)
        return xi_valid(a) ? xi_integer(r, 1) : BF_ST_INVALID_OP;
    xi base;
    xc_mp_interval_init(p.context, &base);
    /* Copy before writing r, so in-place powers retain the original base. */
    int s = xi_set(&base, a);
    int have_value = 0;
    while (exponent && !s) {
        if (exponent & 1) {
            s = have_value ? xi_mul(r, r, &base, p) : xi_set(r, &base);
            have_value = 1;
        }
        exponent >>= 1;
        if (exponent && !s)
            s = xi_mul(&base, &base, &base, p);
    }
    xc_mp_interval_clear(&base);
    return s;
}
int xi_div(xi *r, const xi *a, const xi *b, xi_precision p) {
    if (!xi_valid(b) || xi_zero_in(b))
        return BF_ST_DIVIDE_ZERO;
    /* A nonzero denominator interval has one sign. Monotonicity identifies
     * both extremal quotients, avoiding reciprocal rounding and two products. */
    const bf_t *low_a = b->lower.sign ? &a->upper : &a->lower;
    const bf_t *high_a = b->lower.sign ? &a->lower : &a->upper;
    const bf_t *low_b = low_a->sign ? &b->lower : &b->upper;
    const bf_t *high_b = high_a->sign ? &b->upper : &b->lower;
    xi t;
    xc_mp_interval_init(p.context, &t);
    int status = bf_div(&t.lower, low_a, low_b, p.bits, DOWN);
    status |= bf_div(&t.upper, high_a, high_b, p.bits, UP);
    return finish(r, &t, status);
}
int xi_scale(xi *r, const xi *a, int64_t numerator, uint64_t denominator, xi_precision p) {
    if (!denominator)
        return BF_ST_DIVIDE_ZERO;
    xi t;
    xc_mp_interval_init(p.context, &t);
    bf_t d;
    bf_init(&p.context->bf, &d);
    uint64_t magnitude = numerator < 0 ? -(uint64_t)numerator : (uint64_t)numerator;
    int status = bf_set_ui(&d, denominator);
    status |=
        bf_mul_ui(&t.lower, numerator < 0 ? &a->upper : &a->lower, magnitude, BF_PREC_INF, BF_RNDN);
    status |=
        bf_mul_ui(&t.upper, numerator < 0 ? &a->lower : &a->upper, magnitude, BF_PREC_INF, BF_RNDN);
    if (numerator < 0) {
        bf_neg(&t.lower);
        bf_neg(&t.upper);
    }
    if ((denominator & (denominator - 1)) == 0) {
        slimb_t shift = 0;
        while (denominator > 1) {
            denominator >>= 1;
            --shift;
        }
        status |= bf_mul_2exp(&t.lower, shift, p.bits, DOWN);
        status |= bf_mul_2exp(&t.upper, shift, p.bits, UP);
    } else {
        status |= bf_div(&t.lower, &t.lower, &d, p.bits, DOWN);
        status |= bf_div(&t.upper, &t.upper, &d, p.bits, UP);
    }
    bf_delete(&d);
    return finish(r, &t, status);
}
static int monotone(xi *r, const xi *a, xi_precision p,
                    int (*fn)(bf_t *, const bf_t *, limb_t, bf_flags_t)) {
    xi t;
    xc_mp_interval_init(p.context, &t);
    int status = fn(&t.lower, &a->lower, p.bits, DOWN);
    status |= fn(&t.upper, &a->upper, p.bits, UP);
    return finish(r, &t, status);
}
/* Faithful rounding returns one of the two adjacent representable values.
 * One ulp on each side therefore encloses the exact result. Four extra bits
 * keep this allowance below the final endpoint rounding; no Ziv retry is
 * needed to decide which last bit is correctly rounded in each direction. */
static int rounded_point(xi *r, const bf_t *x, xi_precision p,
                         int (*fn)(bf_t *, const bf_t *, limb_t, bf_flags_t)) {
    /* The callers are exp, sin and cos, each exact at zero. */
    if (bf_is_zero(x)) {
        int s = fn(&r->lower, x, p.bits, DOWN);
        return s | bf_set(&r->upper, &r->lower);
    }
    int s = fn(&r->lower, x, p.bits + 4, BF_RNDF);
    if (s & FATAL)
        return s;
    if (bf_is_finite(&r->lower) && !bf_is_zero(&r->lower)) {
        bf_t ulp;
        bf_init(&p.context->bf, &ulp);
        s |= bf_set_ui(&ulp, 1);
        s |= bf_mul_2exp(&ulp, r->lower.expn - (slimb_t)p.bits - 4, BF_PREC_INF, BF_RNDN);
        s |= bf_add(&r->upper, &r->lower, &ulp, p.bits, UP);
        s |= bf_sub(&r->lower, &r->lower, &ulp, p.bits, DOWN);
        bf_delete(&ulp);
    } else {
        /* Zero has no relative ulp; exceptional values use directed calls. */
        s = fn(&r->lower, x, p.bits, DOWN);
        s |= fn(&r->upper, x, p.bits, UP);
    }
    return s;
}
int xi_sqrt(xi *r, const xi *a, xi_precision p) { return monotone(r, a, p, bf_sqrt); }
int xi_exp(xi *r, const xi *a, xi_precision p) {
    int used, reduced = xi_exp_reduced(r, a, p, &used);
    if (used || reduced)
        return reduced;
    xi t;
    xc_mp_interval_init(p.context, &t);
    bf_t width, factor, half;
    bf_init(&p.context->bf, &width);
    bf_init(&p.context->bf, &factor);
    bf_init(&p.context->bf, &half);
    int s = rounded_point(&t, &a->lower, p, bf_exp);
    s |= bf_sub(&width, &a->upper, &a->lower, p.bits, UP);
    s |= bf_set_ui(&half, 1);
    s |= bf_mul_2exp(&half, -1, BF_PREC_INF, BF_RNDN);
    if (!(s & FATAL) && !bf_is_zero(&width)) {
        if (bf_cmp(&width, &half) <= 0) {
            /* exp(d) <= 1/(1-d) <= 1+2d for 0 <= d <= 1/2. */
            s |= bf_set(&factor, &width);
            s |= bf_mul_2exp(&factor, 1, p.bits, UP);
            s |= bf_add_si(&factor, &factor, 1, p.bits, UP);
            s |= bf_mul(&t.upper, &t.upper, &factor, p.bits, UP);
        } else
            s |= bf_exp(&t.upper, &a->upper, p.bits, UP);
    }
    bf_delete(&width);
    bf_delete(&factor);
    bf_delete(&half);
    return finish(r, &t, s);
}
int xi_log(xi *r, const xi *a, xi_precision p) {
    int used, s = xi_log_reduced(r, a, p, &used);
    return s || used ? s : monotone(r, a, p, bf_log);
}
int xi_atan(xi *r, const xi *a, xi_precision p) {
    int used, status = xi_atan_reduced(r, a, p, &used);
    return status || used ? status : monotone(r, a, p, bf_atan);
}
int xi_asin(xi *r, const xi *a, xi_precision p) { return monotone(r, a, p, bf_asin); }
int xi_acos(xi *r, const xi *a, xi_precision p) {
    xi t;
    xc_mp_interval_init(p.context, &t);
    int s = bf_acos(&t.lower, &a->upper, p.bits, DOWN) | bf_acos(&t.upper, &a->lower, p.bits, UP);
    return finish(r, &t, s);
}
int xi_asinh(xi *r, const xi *a, xi_precision p) {
    xi point, one, value, endpoints[2];
    xc_mp_interval_init(p.context, &point);
    xc_mp_interval_init(p.context, &one);
    xc_mp_interval_init(p.context, &value);
    xc_mp_interval_init(p.context, endpoints);
    xc_mp_interval_init(p.context, endpoints + 1);
    const bf_t *bounds[] = {&a->lower, &a->upper};
    int s = xi_integer(&one, 1);
    for (unsigned i = 0; i < 2 && !s; ++i) {
        s = xi_point(&point, bounds[i]);
        point.lower.sign = point.upper.sign = 0;
        if (!s)
            s = xi_mul(&value, &point, &point, p);
        if (!s)
            s = xi_add(&value, &value, &one, p);
        if (!s)
            s = xi_sqrt(&value, &value, p);
        if (!s)
            s = xi_add(&value, &value, &point, p);
        if (!s)
            s = xi_log(&value, &value, p);
        if (!s)
            s = bounds[i]->sign ? xi_neg(endpoints + i, &value) : xi_set(endpoints + i, &value);
    }
    if (!s)
        s = bf_set(&r->lower, &endpoints[0].lower) | bf_set(&r->upper, &endpoints[1].upper);
    xc_mp_interval_clear(&point);
    xc_mp_interval_clear(&one);
    xc_mp_interval_clear(&value);
    xc_mp_interval_clear(endpoints);
    xc_mp_interval_clear(endpoints + 1);
    return s;
}
int xi_width(bf_t *r, const xi *a, xi_precision p) {
    return bf_sub(r, &a->upper, &a->lower, p.bits, UP) & FATAL;
}
int xi_midpoint(bf_t *r, const xi *a, xi_precision p) {
    int status = bf_add(r, &a->lower, &a->upper, p.bits, BF_RNDN);
    status |= bf_mul_2exp(r, -1, p.bits, BF_RNDN);
    return status & FATAL;
}
int xi_magnitude(bf_t *r, const xi *a) {
    const bf_t *largest = bf_cmpu(&a->lower, &a->upper) > 0 ? &a->lower : &a->upper;
    int status = bf_set(r, largest);
    r->sign = 0;
    return status;
}
int xi_sin_cos(xi *r, const xi *a, int cosine, xi_precision p) {
    xi t;
    xc_mp_interval_init(p.context, &t);
    bf_t mid, radius, other, one;
    bf_init(&p.context->bf, &mid);
    bf_init(&p.context->bf, &radius);
    bf_init(&p.context->bf, &other);
    bf_init(&p.context->bf, &one);
    int status = xi_midpoint(&mid, a, p);
    status |= bf_sub(&radius, &mid, &a->lower, p.bits, UP);
    status |= bf_sub(&other, &a->upper, &mid, p.bits, UP);
    if (bf_cmp(&other, &radius) > 0)
        status |= bf_set(&radius, &other);
    int (*fn)(bf_t *, const bf_t *, limb_t, bf_flags_t) = cosine ? bf_cos : bf_sin;
    status |= rounded_point(&t, &mid, p, fn);
    /* Both sine and cosine are 1-Lipschitz on the real line. */
    status |= bf_sub(&t.lower, &t.lower, &radius, p.bits, DOWN);
    status |= bf_add(&t.upper, &t.upper, &radius, p.bits, UP);
    status |= bf_set_si(&one, -1);
    if (bf_cmp(&t.lower, &one) < 0)
        status |= bf_set(&t.lower, &one);
    bf_neg(&one);
    if (bf_cmp(&t.upper, &one) > 0)
        status |= bf_set(&t.upper, &one);
    bf_delete(&mid);
    bf_delete(&radius);
    bf_delete(&other);
    bf_delete(&one);
    return finish(r, &t, status);
}
