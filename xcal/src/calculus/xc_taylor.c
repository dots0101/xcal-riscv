/* SPDX-License-Identifier: MIT
 * Interval Taylor coefficients carry f^(k)(x)/k!. The recurrences are obtained
 * by equating coefficients in product and chain rules; no finite differences.
 */
#include "xc_expression_internal.h"
#include "xc_interval_internal.h"
#include <stdlib.h>

typedef struct {
    unsigned order;
    xi_precision precision;
} series_context;
static int exact_zero(const xi *a) { return bf_is_zero(&a->lower) && bf_is_zero(&a->upper); }

static xi *series_new(series_context c) {
    xi *v = malloc(((size_t)c.order + 1) * sizeof(*v));
    if (v)
        for (unsigned i = 0; i <= c.order; ++i) {
            xc_mp_interval_init(c.precision.context, v + i);
        }
    return v;
}
static void series_free(xi *v, series_context c) {
    if (!v)
        return;
    for (unsigned i = 0; i <= c.order; ++i)
        xc_mp_interval_clear(v + i);
    free(v);
}
static int series_set(xi *r, const xi *a, series_context c) {
    int s = 0;
    for (unsigned i = 0; i <= c.order; ++i)
        s |= xi_set(r + i, a + i);
    return s;
}
static int series_constant(xi *r, int64_t a, series_context c) {
    int s = xi_integer(r, a);
    for (unsigned i = 1; i <= c.order; ++i)
        s |= xi_integer(r + i, 0);
    return s;
}
static int series_add(xi *r, const xi *a, const xi *b, int subtract, series_context c) {
    int s = 0;
    for (unsigned i = 0; i <= c.order; ++i)
        s |= subtract ? xi_sub(r + i, a + i, b + i, c.precision)
                      : xi_add(r + i, a + i, b + i, c.precision);
    return s;
}
static int series_scale(xi *r, const xi *a, int64_t n, uint64_t d, series_context c) {
    int s = 0;
    for (unsigned i = 0; i <= c.order; ++i)
        s |= xi_scale(r + i, a + i, n, d, c.precision);
    return s;
}
static int series_mul(xi *r, const xi *a, const xi *b, series_context c) {
    if (!c.order)
        return xi_mul(r, a, b, c.precision);
    xi *t = series_new(c), term;
    xc_mp_interval_init(c.precision.context, &term);
    if (!t) {
        xc_mp_interval_clear(&term);
        return BF_ST_MEM_ERROR;
    }
    int s = 0;
    for (unsigned n = 0; n <= c.order && !s; ++n)
        for (unsigned k = 0; k <= n && !s; ++k) {
            if (exact_zero(a + k) || exact_zero(b + n - k))
                continue;
            s |= xi_mul(&term, a + k, b + n - k, c.precision);
            s |= xi_add(t + n, t + n, &term, c.precision);
        }
    if (!s)
        s = series_set(r, t, c);
    xc_mp_interval_clear(&term);
    series_free(t, c);
    return s;
}
static int series_div(xi *r, const xi *a, const xi *b, series_context c) {
    if (!c.order)
        return xi_div(r, a, b, c.precision);
    if (xi_zero_in(b))
        return BF_ST_DIVIDE_ZERO;
    xi *t = series_new(c), term;
    xc_mp_interval_init(c.precision.context, &term);
    if (!t) {
        xc_mp_interval_clear(&term);
        return BF_ST_MEM_ERROR;
    }
    int s = 0;
    for (unsigned n = 0; n <= c.order && !s; ++n) {
        s |= xi_set(t + n, a + n);
        for (unsigned k = 1; k <= n && !s; ++k) {
            if (exact_zero(b + k) || exact_zero(t + n - k))
                continue;
            s |= xi_mul(&term, b + k, t + n - k, c.precision);
            s |= xi_sub(t + n, t + n, &term, c.precision);
        }
        if (!s)
            s |= xi_div(t + n, t + n, b, c.precision);
    }
    if (!s)
        s = series_set(r, t, c);
    xc_mp_interval_clear(&term);
    series_free(t, c);
    return s;
}
static int series_exp(xi *r, const xi *a, series_context c) {
    if (!c.order)
        return xi_exp(r, a, c.precision);
    xi *t = series_new(c), term;
    xc_mp_interval_init(c.precision.context, &term);
    if (!t) {
        xc_mp_interval_clear(&term);
        return BF_ST_MEM_ERROR;
    }
    int s = xi_exp(t, a, c.precision);
    for (unsigned n = 1; n <= c.order && !s; ++n) {
        for (unsigned k = 1; k <= n && !s; ++k) {
            if (exact_zero(a + k) || exact_zero(t + n - k))
                continue;
            s |= xi_mul(&term, a + k, t + n - k, c.precision);
            s |= xi_scale(&term, &term, k, 1, c.precision);
            s |= xi_add(t + n, t + n, &term, c.precision);
        }
        s |= xi_scale(t + n, t + n, 1, n, c.precision);
    }
    if (!s)
        s = series_set(r, t, c);
    xc_mp_interval_clear(&term);
    series_free(t, c);
    return s;
}
static int series_log(xi *r, const xi *a, series_context c) {
    if (!c.order)
        return xi_log(r, a, c.precision);
    xi *t = series_new(c), term, denominator;
    xc_mp_interval_init(c.precision.context, &term);
    xc_mp_interval_init(c.precision.context, &denominator);
    if (!t) {
        xc_mp_interval_clear(&term);
        xc_mp_interval_clear(&denominator);
        return BF_ST_MEM_ERROR;
    }
    int s = xi_log(t, a, c.precision);
    for (unsigned n = 1; n <= c.order && !s; ++n) {
        s |= xi_scale(t + n, a + n, n, 1, c.precision);
        for (unsigned k = 1; k < n && !s; ++k) {
            if (exact_zero(t + k) || exact_zero(a + n - k))
                continue;
            s |= xi_mul(&term, t + k, a + n - k, c.precision);
            s |= xi_scale(&term, &term, k, 1, c.precision);
            s |= xi_sub(t + n, t + n, &term, c.precision);
        }
        s |= xi_scale(&denominator, a, n, 1, c.precision);
        if (!s)
            s |= xi_div(t + n, t + n, &denominator, c.precision);
    }
    if (!s)
        s = series_set(r, t, c);
    xc_mp_interval_clear(&term);
    xc_mp_interval_clear(&denominator);
    series_free(t, c);
    return s;
}
static int series_sqrt(xi *r, const xi *a, series_context c) {
    if (!c.order)
        return xi_sqrt(r, a, c.precision);
    xi *t = series_new(c), term, denominator;
    xc_mp_interval_init(c.precision.context, &term);
    xc_mp_interval_init(c.precision.context, &denominator);
    if (!t) {
        xc_mp_interval_clear(&term);
        xc_mp_interval_clear(&denominator);
        return BF_ST_MEM_ERROR;
    }
    int s = xi_sqrt(t, a, c.precision);
    s |= xi_scale(&denominator, t, 2, 1, c.precision);
    for (unsigned n = 1; n <= c.order && !s; ++n) {
        s |= xi_set(t + n, a + n);
        for (unsigned k = 1; k < n && !s; ++k) {
            if (exact_zero(t + k) || exact_zero(t + n - k))
                continue;
            s |= xi_mul(&term, t + k, t + n - k, c.precision);
            s |= xi_sub(t + n, t + n, &term, c.precision);
        }
        if (!s)
            s |= xi_div(t + n, t + n, &denominator, c.precision);
    }
    if (!s)
        s = series_set(r, t, c);
    xc_mp_interval_clear(&term);
    xc_mp_interval_clear(&denominator);
    series_free(t, c);
    return s;
}
static int series_sin_cos(xi *r, const xi *a, int cosine, series_context c) {
    if (!c.order)
        return xi_sin_cos(r, a, cosine, c.precision);
    xi *sine = series_new(c), *cosine_series = series_new(c), term;
    xc_mp_interval_init(c.precision.context, &term);
    int s = (!sine || !cosine_series) ? BF_ST_MEM_ERROR : 0;
    if (!s)
        s = xi_sin_cos(sine, a, 0, c.precision) | xi_sin_cos(cosine_series, a, 1, c.precision);
    for (unsigned n = 1; n <= c.order && !s; ++n) {
        for (unsigned k = 1; k <= n && !s; ++k) {
            if (exact_zero(a + k))
                continue;
            s |= xi_mul(&term, a + k, cosine_series + n - k, c.precision);
            s |= xi_scale(&term, &term, k, n, c.precision);
            s |= xi_add(sine + n, sine + n, &term, c.precision);
            s |= xi_mul(&term, a + k, sine + n - k, c.precision);
            s |= xi_scale(&term, &term, k, n, c.precision);
            s |= xi_sub(cosine_series + n, cosine_series + n, &term, c.precision);
        }
    }
    if (!s)
        s = series_set(r, cosine ? cosine_series : sine, c);
    xc_mp_interval_clear(&term);
    series_free(sine, c);
    series_free(cosine_series, c);
    return s;
}
static int series_power(xi *r, const xi *a, const xi *b, series_context c) {
    int integer = bf_cmp(&b->lower, &b->upper) == 0, half = 0, n = 0;
    for (unsigned k = 1; k <= c.order && integer; ++k)
        integer = bf_is_zero(&b[k].lower) && bf_is_zero(&b[k].upper);
    if (integer) {
        bf_t exact;
        bf_init(&c.precision.context->bf, &exact);
        int conversion = bf_get_int32(&n, &b->lower, 0);
        bf_set_si(&exact, n);
        integer = !conversion && bf_cmp(&exact, &b->lower) == 0 && n >= -1000000 && n <= 1000000;
        if (!integer) {
            bf_set(&exact, &b->lower);
            bf_mul_2exp(&exact, 1, BF_PREC_INF, BF_RNDN);
            conversion = bf_get_int32(&n, &exact, 0);
            bf_set_si(&exact, n);
            bf_mul_2exp(&exact, -1, BF_PREC_INF, BF_RNDN);
            half = !conversion && bf_cmp(&exact, &b->lower) == 0 && n >= -1000000 && n <= 1000000;
        }
        bf_delete(&exact);
    }
    if (!c.order && (integer || half)) {
        xi base, value, one;
        xc_mp_interval_init(c.precision.context, &base);
        xc_mp_interval_init(c.precision.context, &value);
        xc_mp_interval_init(c.precision.context, &one);
        int s = half ? xi_sqrt(&base, a, c.precision) : xi_set(&base, a);
        if (!s)
            s = xi_pow_ui(&value, &base, n < 0 ? (unsigned)-n : (unsigned)n, c.precision);
        if (!s && n < 0) {
            s = xi_integer(&one, 1);
            if (!s)
                s = xi_div(r, &one, &value, c.precision);
        } else if (!s)
            s = xi_set(r, &value);
        xc_mp_interval_clear(&base);
        xc_mp_interval_clear(&value);
        xc_mp_interval_clear(&one);
        return s;
    }
    xi *t = series_new(c), *base = series_new(c), *one = series_new(c);
    int s = (!t || !base || !one) ? BF_ST_MEM_ERROR : 0;
    if (!s && (integer || half)) {
        s = series_constant(t, 1, c) | series_constant(one, 1, c);
        if (!s)
            s = half ? series_sqrt(base, a, c) : series_set(base, a, c);
        unsigned exponent = n < 0 ? (unsigned)-n : (unsigned)n;
        while (exponent && !s) {
            if (exponent & 1)
                s |= series_mul(t, t, base, c);
            exponent >>= 1;
            if (exponent)
                s |= series_mul(base, base, base, c);
        }
        if (!s)
            s = n < 0 ? series_div(r, one, t, c) : series_set(r, t, c);
    } else if (!s) {
        s = series_log(t, a, c);
        if (!s)
            s = series_mul(base, t, b, c);
        if (!s)
            s = series_exp(r, base, c);
    }
    series_free(t, c);
    series_free(base, c);
    series_free(one, c);
    return s;
}
static int series_atan(xi *r, const xi *a, series_context c) {
    xi *denominator = series_new(c), *derivative = series_new(c), *quotient = series_new(c);
    int s = (!denominator || !derivative || !quotient) ? BF_ST_MEM_ERROR : 0;
    xi one;
    xc_mp_interval_init(c.precision.context, &one);
    xi_integer(&one, 1);
    if (!s)
        s = series_mul(denominator, a, a, c);
    if (!s)
        s = xi_add(denominator, denominator, &one, c.precision);
    for (unsigned k = 0; k < c.order && !s; ++k)
        s = xi_scale(derivative + k, a + k + 1, k + 1, 1, c.precision);
    if (!s)
        s = series_div(quotient, derivative, denominator, c);
    if (!s)
        s = xi_atan(r, a, c.precision);
    for (unsigned k = 1; k <= c.order && !s; ++k)
        s = xi_scale(r + k, quotient + k - 1, 1, k, c.precision);
    xc_mp_interval_clear(&one);
    series_free(denominator, c);
    series_free(derivative, c);
    series_free(quotient, c);
    return s;
}
static int series_asin_acos(xi *r, const xi *a, int cosine, series_context c) {
    int s = cosine ? xi_acos(r, a, c.precision) : xi_asin(r, a, c.precision);
    if (s || !c.order)
        return s;
    xi *denominator = series_new(c), *derivative = series_new(c), *quotient = series_new(c);
    xi *one = series_new(c);
    if (!denominator || !derivative || !quotient || !one)
        s = BF_ST_MEM_ERROR;
    if (!s)
        s = series_constant(one, 1, c) | series_mul(denominator, a, a, c);
    if (!s)
        s = series_add(denominator, one, denominator, 1, c);
    if (!s)
        s = series_sqrt(denominator, denominator, c);
    for (unsigned k = 0; k < c.order && !s; ++k)
        s = xi_scale(derivative + k, a + k + 1, k + 1, 1, c.precision);
    if (!s)
        s = series_div(quotient, derivative, denominator, c);
    for (unsigned k = 1; k <= c.order && !s; ++k)
        s = xi_scale(r + k, quotient + k - 1, cosine ? -1 : 1, k, c.precision);
    series_free(denominator, c);
    series_free(derivative, c);
    series_free(quotient, c);
    series_free(one, c);
    return s;
}
static int series_entire(xi *r, const xi *a, int sinc_mode, series_context c) {
    xi *outer = series_new(c), *delta = series_new(c), *value = series_new(c);
    int s = (!outer || !delta || !value) ? BF_ST_MEM_ERROR : 0;
    if (!s)
        s = xi_entire_coefficients(c.precision.context, outer, a, c.order, c.precision.bits,
                                   sinc_mode ? (void *)1 : NULL);
    int affine = 1;
    for (unsigned k = 2; k <= c.order; ++k)
        if (!exact_zero(a + k))
            affine = 0;
    if (!s && affine) {
        s = xi_integer(value, 1);
        for (unsigned k = 0; k <= c.order && !s; ++k) {
            if (k)
                s = xi_mul(value, value, a + 1, c.precision);
            if (!s)
                s = xi_mul(r + k, outer + k, value, c.precision);
        }
    } else if (!s) {
        s = series_set(delta, a, c);
        if (!s)
            s = xi_integer(delta, 0);
        for (unsigned k = c.order + 1; k-- && !s;) {
            s = series_mul(value, value, delta, c);
            if (!s)
                s = xi_add(value, value, outer + k, c.precision);
        }
        if (!s)
            s = series_set(r, value, c);
    }
    series_free(outer, c);
    series_free(delta, c);
    series_free(value, c);
    return s;
}
static int series_li(xi *r, const xi *a, series_context c) {
    xi *denominator = series_new(c), *derivative = series_new(c), *quotient = series_new(c);
    int s = (!denominator || !derivative || !quotient) ? BF_ST_MEM_ERROR : 0;
    if (!s)
        s = series_log(denominator, a, c);
    for (unsigned k = 0; k < c.order && !s; ++k)
        s = xi_scale(derivative + k, a + k + 1, k + 1, 1, c.precision);
    if (!s)
        s = series_div(quotient, derivative, denominator, c);
    if (!s)
        s = xi_li(r, a, c.precision);
    for (unsigned k = 1; k <= c.order && !s; ++k)
        s = xi_scale(r + k, quotient + k - 1, 1, k, c.precision);
    series_free(denominator, c);
    series_free(derivative, c);
    series_free(quotient, c);
    return s;
}
static int series_asinh(xi *r, const xi *a, series_context c) {
    xi *denominator = series_new(c), *derivative = series_new(c), *quotient = series_new(c);
    xi one;
    xc_mp_interval_init(c.precision.context, &one);
    int s = (!denominator || !derivative || !quotient) ? BF_ST_MEM_ERROR : xi_integer(&one, 1);
    if (!s)
        s = series_mul(denominator, a, a, c);
    if (!s)
        s = xi_add(denominator, denominator, &one, c.precision);
    if (!s)
        s = series_sqrt(denominator, denominator, c);
    for (unsigned k = 0; k < c.order && !s; ++k)
        s = xi_scale(derivative + k, a + k + 1, k + 1, 1, c.precision);
    if (!s)
        s = series_div(quotient, derivative, denominator, c);
    if (!s)
        s = xi_asinh(r, a, c.precision);
    for (unsigned k = 1; k <= c.order && !s; ++k)
        s = xi_scale(r + k, quotient + k - 1, 1, k, c.precision);
    series_free(denominator, c);
    series_free(derivative, c);
    series_free(quotient, c);
    xc_mp_interval_clear(&one);
    return s;
}
static int root_interval(xi *r, const xi *a, int degree, xi_precision p) {
    if (!degree || (degree < 0 && xi_zero_in(a)) ||
        (!(degree & 1) && a->lower.sign && !bf_is_zero(&a->lower)))
        return BF_ST_INVALID_OP;
    xi ends[2], absolute;
    xc_mp_interval_init(p.context, ends);
    xc_mp_interval_init(p.context, ends + 1);
    xc_mp_interval_init(p.context, &absolute);
    const bf_t *x[] = {&a->lower, &a->upper};
    int s = 0;
    for (unsigned i = 0; i < 2 && !s; ++i) {
        if (bf_is_zero(x[i])) {
            s = xi_integer(ends + i, 0);
            continue;
        }
        s = xi_point(&absolute, x[i]);
        absolute.lower.sign = absolute.upper.sign = 0;
        if (!s)
            s = xi_log(&absolute, &absolute, p);
        if (!s)
            s = xi_scale(&absolute, &absolute, degree < 0 ? -1 : 1,
                         degree < 0 ? -(uint64_t)(int64_t)degree : (uint64_t)degree, p);
        if (!s)
            s = xi_exp(ends + i, &absolute, p);
        if (!s && x[i]->sign)
            s = xi_neg(ends + i, ends + i);
    }
    if (!s)
        s = bf_set(&r->lower,
                   bf_cmp(&ends[0].lower, &ends[1].lower) < 0 ? &ends[0].lower : &ends[1].lower) |
            bf_set(&r->upper,
                   bf_cmp(&ends[0].upper, &ends[1].upper) > 0 ? &ends[0].upper : &ends[1].upper);
    xc_mp_interval_clear(ends);
    xc_mp_interval_clear(ends + 1);
    xc_mp_interval_clear(&absolute);
    return s;
}
static int series_operation(xi *r, const xi *a, const xi *b, int operation, series_context c) {
    switch (operation) {
    case EX_NEGATE:
        return series_scale(r, a, -1, 1, c);
    case XCMP_ADD:
        return series_add(r, a, b, 0, c);
    case XCMP_SUB:
        return series_add(r, a, b, 1, c);
    case XCMP_MUL:
        return series_mul(r, a, b, c);
    case XCMP_DIV:
        return series_div(r, a, b, c);
    case XCMP_POW:
        return series_power(r, a, b, c);
    case XCMP_EXP:
        return series_exp(r, a, c);
    case XCMP_LOG:
        return series_log(r, a, c);
    case XCMP_SQRT:
        return series_sqrt(r, a, c);
    case XCMP_SIN:
        return series_sin_cos(r, a, 0, c);
    case XCMP_COS:
        return series_sin_cos(r, a, 1, c);
    case XCMP_ATAN:
        return series_atan(r, a, c);
    case XCMP_ASIN:
        return series_asin_acos(r, a, 0, c);
    case XCMP_ACOS:
        return series_asin_acos(r, a, 1, c);
    case XCMP_ASINH:
        return series_asinh(r, a, c);
    case EX_SINC:
        return series_entire(r, a, 1, c);
    case EX_EXPREL:
        return series_entire(r, a, 0, c);
    case EX_LI:
        return series_li(r, a, c);
    case EX_ERF:
        return c.order ? BF_ST_INVALID_OP : xi_erf(r, a, c.precision);
    case EX_XLOG_POWER:
        return c.order ? BF_ST_INVALID_OP : xi_xlog_power(r, a, b, c.precision);
    case EX_EXP_MOMENT:
        return c.order ? BF_ST_INVALID_OP : xi_exp_moment(r, a, b, c.precision);
    default:
        break;
    }
    xi *u = series_new(c), *v = series_new(c), *one = series_new(c);
    int s = (!u || !v || !one) ? BF_ST_MEM_ERROR : series_constant(one, 1, c);
    if (!s)
        switch (operation) {
        case EX_ABS:
            if (c.order && exact_zero(a)) {
                unsigned first = 1;
                while (first <= c.order && exact_zero(a + first))
                    ++first;
                if (first > c.order)
                    s = series_constant(r, 0, c);
                else if ((first & 1) || xi_zero_in(a + first))
                    s = BF_ST_INVALID_OP;
                else
                    s = a[first].upper.sign ? series_scale(r, a, -1, 1, c) : series_set(r, a, c);
                break;
            }
            if (!a->lower.sign)
                s = series_set(r, a, c);
            else if (a->upper.sign || bf_is_zero(&a->upper))
                s = series_scale(r, a, -1, 1, c);
            else if (!c.order) {
                s = xi_integer(r, 0);
                if (!s)
                    s = xi_magnitude(&r->upper, a);
            } else
                s = BF_ST_INVALID_OP;
            break;
        case EX_ROOTN:
        case EX_CBRT: {
            int degree = 3;
            if (operation == EX_ROOTN) {
                int status = bf_get_int32(&degree, &b->lower, 0);
                xi_integer(u, degree);
                if (status || bf_cmp(&b->lower, &b->upper) || bf_cmp(&u->lower, &b->lower))
                    s = BF_ST_INVALID_OP;
                for (unsigned k = 1; k <= c.order && !s; ++k)
                    if (!exact_zero(b + k))
                        s = BF_ST_INVALID_OP;
            }
            if (!degree)
                s = BF_ST_INVALID_OP;
            if (!s && !c.order) {
                s = root_interval(r, a, degree, c.precision);
                break;
            }
            if (!s && exact_zero(a)) {
                if (degree < 0)
                    s = BF_ST_DIVIDE_ZERO;
                else if (!c.order)
                    s = series_constant(r, 0, c);
                else if (degree == 1)
                    s = series_set(r, a, c);
                else
                    s = BF_ST_INVALID_OP;
                break;
            }
            int negative = a->upper.sign && !bf_is_zero(&a->upper);
            if (!s && (negative && !(degree & 1)))
                s = BF_ST_INVALID_OP;
            if (!s)
                s = negative ? series_scale(v, a, -1, 1, c) : series_set(v, a, c);
            if (!s)
                s = series_constant(u, degree, c);
            if (!s)
                s = series_div(u, one, u, c);
            if (!s)
                s = series_power(r, v, u, c);
            if (!s && negative)
                s = series_scale(r, r, -1, 1, c);
            break;
        }
        case XCMP_EXPM1:
            s = series_exp(u, a, c);
            if (!s)
                s = series_add(r, u, one, 1, c);
            break;
        case XCMP_LOG1P:
            s = series_add(u, a, one, 0, c);
            if (!s)
                s = series_log(r, u, c);
            break;
        case XCMP_TAN:
            s = series_sin_cos(u, a, 0, c) | series_sin_cos(v, a, 1, c);
            if (!s)
                s = series_div(r, u, v, c);
            break;
        case XCMP_SINH:
        case XCMP_COSH:
        case XCMP_TANH:
            s = series_exp(u, a, c);
            if (!s)
                s = series_scale(v, a, -1, 1, c);
            if (!s)
                s = series_exp(v, v, c);
            if (!s && operation == XCMP_TANH) {
                s = series_add(one, u, v, 1, c);
                s |= series_add(u, u, v, 0, c);
                if (!s)
                    s = series_div(r, one, u, c);
            } else if (!s) {
                s = series_add(u, u, v, operation == XCMP_SINH, c);
                if (!s)
                    s = series_scale(r, u, 1, 2, c);
            }
            break;
        case XCMP_SEC:
        case XCMP_CSC:
        case XCMP_COT:
        case XCMP_SECH:
        case XCMP_CSCH:
        case XCMP_COTH: {
            int inner = operation == XCMP_SEC    ? XCMP_COS
                        : operation == XCMP_CSC  ? XCMP_SIN
                        : operation == XCMP_COT  ? XCMP_TAN
                        : operation == XCMP_SECH ? XCMP_COSH
                        : operation == XCMP_CSCH ? XCMP_SINH
                                                 : XCMP_TANH;
            s = series_operation(u, a, NULL, inner, c);
            if (!s)
                s = series_div(r, one, u, c);
            break;
        }
        case XCMP_EXP2:
        case XCMP_LOG2:
        case XCMP_LOG10:
            s = series_constant(u, operation == XCMP_LOG10 ? 10 : 2, c);
            if (!s)
                s = series_log(u, u, c);
            if (!s && operation == XCMP_EXP2) {
                s = series_mul(v, a, u, c);
                if (!s)
                    s = series_exp(r, v, c);
            } else if (!s) {
                s = series_log(v, a, c);
                if (!s)
                    s = series_div(r, v, u, c);
            }
            break;
        case XCMP_ACOSH:
            s = series_mul(u, a, a, c);
            if (!s)
                s = series_add(u, u, one, operation == XCMP_ACOSH, c);
            if (!s)
                s = series_sqrt(u, u, c);
            if (!s)
                s = series_add(u, a, u, 0, c);
            if (!s)
                s = series_log(r, u, c);
            if (!s && operation == XCMP_ACOSH && bf_cmp(&a->lower, &one->lower) < 0)
                s = BF_ST_INVALID_OP;
            break;
        case XCMP_ATANH:
            s = series_add(u, one, a, 0, c) | series_add(v, one, a, 1, c);
            /* Both logarithms enforce the real branch -1 < a < 1. */
            if (!s)
                s = series_log(u, u, c) | series_log(v, v, c);
            if (!s)
                s = series_add(u, u, v, 1, c);
            if (!s)
                s = series_scale(r, u, 1, 2, c);
            break;
        case XCMP_ASEC:
        case XCMP_ACSC:
        case XCMP_ASECH:
        case XCMP_ACSCH:
        case XCMP_ACOTH: {
            int inner = operation == XCMP_ASEC    ? XCMP_ACOS
                        : operation == XCMP_ACSC  ? XCMP_ASIN
                        : operation == XCMP_ASECH ? XCMP_ACOSH
                        : operation == XCMP_ACSCH ? XCMP_ASINH
                                                  : XCMP_ATANH;
            s = series_div(u, one, a, c);
            if (!s)
                s = series_operation(r, u, NULL, inner, c);
            break;
        }
        case XCMP_ACOT:
            s = series_atan(u, a, c);
            if (!s)
                s = (bf_const_pi(&v->lower, c.precision.bits, BF_RNDD) |
                     bf_const_pi(&v->upper, c.precision.bits, BF_RNDU)) &
                    ~BF_ST_INEXACT;
            if (!s)
                s = series_scale(v, v, 1, 2, c);
            if (!s)
                s = series_add(r, v, u, 1, c);
            break;
        case XCMP_ATAN2: {
            int vertical = xi_zero_in(b), sign = 0;
            if (vertical && xi_zero_in(a)) {
                s = BF_ST_INVALID_OP;
                break;
            }
            if (!vertical && b->upper.sign && xi_zero_in(a)) {
                s = BF_ST_INVALID_OP;
                break;
            }
            s = vertical ? series_div(u, b, a, c) : series_div(u, a, b, c);
            if (!s)
                s = series_atan(u, u, c);
            if (vertical)
                sign = a->upper.sign ? -1 : 1;
            else if (b->upper.sign)
                sign = a->upper.sign ? -2 : 2;
            if (sign && !s) {
                s = (bf_const_pi(&v->lower, c.precision.bits, BF_RNDD) |
                     bf_const_pi(&v->upper, c.precision.bits, BF_RNDU)) &
                    ~BF_ST_INEXACT;
                if (!s)
                    s = series_scale(v, v, sign, 2, c);
                if (!s)
                    s = vertical ? series_add(r, v, u, 1, c) : series_add(r, v, u, 0, c);
            } else if (!s)
                s = series_set(r, u, c);
            break;
        }
        default:
            s = BF_ST_INVALID_OP;
            break;
        }
    series_free(u, c);
    series_free(v, c);
    series_free(one, c);
    return s;
}
int xc_interval_operation(xi *r, const xi *a, const xi *b, int operation, xi_precision p) {
    return series_operation(r, a, b, operation, (series_context){0, p});
}
int xc_expression_taylor(xc_mp_context *context, xi *coefficients, const xi *x, unsigned order,
                         limb_t bits, void *opaque) {
    xc_expression *e = opaque;
    if (!e || e->owner != context || !coefficients || !x || !xi_valid(x) || order > 256 ||
        bits < 2 || bits > BF_PREC_MAX - 128)
        return BF_ST_INVALID_OP;
    if (!order) {
        int status = xc_expression_point(context, coefficients, x, bits, e);
        if (status != XI_ANALYTIC_UNSUPPORTED)
            return status;
    }
    series_context c = {order, {context, bits}};
    if (e->count > SIZE_MAX / ((size_t)order + 1) / sizeof(xi))
        return BF_ST_MEM_ERROR;
    size_t count = e->count * ((size_t)order + 1);
    xi *values = order ? NULL : e->point_values;
    if (!values) {
        values = malloc(count * sizeof(*values));
        if (values) {
            for (size_t i = 0; i < count; ++i)
                xc_mp_interval_init(context, values + i);
            if (!order)
                e->point_values = values;
        }
    }
    if (!values)
        return BF_ST_MEM_ERROR;
    int s = 0;
    int reuse_constants = !order && e->point_precision == bits;
    if (!order && !reuse_constants)
        e->point_precision = 0;
    for (size_t i = 0; i < e->count && !s; ++i) {
        expression_node *n = e->nodes + i;
        xi *r = values + i * (order + 1);
        xi *a = n->left < 0 ? NULL : values + (size_t)n->left * (order + 1);
        xi *b = n->right < 0 ? NULL : values + (size_t)n->right * (order + 1);
        if (reuse_constants && n->constant)
            continue;
        if (n->operation == EX_X) {
            s = xi_set(r, x);
            if (order)
                s |= xi_integer(r + 1, 1);
        } else if (n->operation == EX_NUMBER)
            s = xc_mp_interval_parse(r, n->literal, bits);
        else if (n->operation == EX_PI) {
            s = bf_const_pi(&r->lower, bits, BF_RNDD) | bf_const_pi(&r->upper, bits, BF_RNDU);
            s &= ~BF_ST_INEXACT;
        } else if (n->operation == EX_E) {
            s = xi_integer(r, 1);
            if (!s)
                s = xi_exp(r, r, c.precision);
        } else if (n->operation == EX_GAMMA)
            s = xi_gamma(r, c.precision);
        else
            s = series_operation(r, a, b, n->operation,
                                 n->constant ? (series_context){0, c.precision} : c);
    }
    if (!s)
        s = series_set(coefficients, values + (e->count - 1) * (order + 1), c);
    if (order) {
        for (size_t i = 0; i < count; ++i)
            xc_mp_interval_clear(values + i);
        free(values);
    } else if (!s)
        e->point_precision = bits;
    return s;
}
