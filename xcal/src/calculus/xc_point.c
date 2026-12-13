/* SPDX-License-Identifier: MIT
 * Narrow real enclosures use one high-precision midpoint and a 30-bit
 * outward error magnitude. Public intervals and Taylor coefficients keep
 * directed endpoints. Both paths use the same libbf and elementary core.
 */
#include "xc_expression_internal.h"
#include "xc_interval_internal.h"
#include "xc_gauss_internal.h"
#include <limits.h>
#include <stdlib.h>

typedef xc_magnitude magnitude;
typedef xc_ball ball;

static magnitude mag_normalize(uint64_t m, int64_t e) {
    if (!m)
        return (magnitude){0, 0};
    unsigned length = 64u - (unsigned)__builtin_clzll(m);
    if (length > 30) {
        unsigned shift = length - 30;
        m = (m >> shift) + ((m & ((UINT64_C(1) << shift) - 1)) != 0);
        e += shift;
        if (m == UINT64_C(1) << 30) {
            m >>= 1;
            ++e;
        }
    } else {
        m <<= 30 - length;
        e -= 30 - length;
    }
    return (magnitude){(uint32_t)m, e};
}
static magnitude mag_add(magnitude a, magnitude b) {
    if (!a.mantissa)
        return b;
    if (!b.mantissa)
        return a;
    if (a.exponent < b.exponent) {
        magnitude temporary = a;
        a = b;
        b = temporary;
    }
    int64_t distance = a.exponent - b.exponent;
    uint32_t tail = distance >= 30 ? 1
                                   : (b.mantissa >> distance) +
                                         ((b.mantissa & ((UINT32_C(1) << distance) - 1)) != 0);
    return mag_normalize((uint64_t)a.mantissa + tail, a.exponent);
}
static magnitude mag_mul(magnitude a, magnitude b) {
    return mag_normalize((uint64_t)a.mantissa * b.mantissa, a.exponent + b.exponent);
}
static magnitude mag_div(magnitude a, magnitude lower) {
    if (!a.mantissa)
        return a;
    uint64_t numerator = (uint64_t)a.mantissa << 30;
    uint64_t quotient = numerator / lower.mantissa;
    quotient += numerator % lower.mantissa != 0;
    return mag_normalize(quotient, a.exponent - lower.exponent - 30);
}
static magnitude mag_abs(const bf_t *a, int upper) {
    if (bf_is_zero(a))
        return (magnitude){0, 0};
    uint32_t high = a->tab[a->len - 1] >> 2;
    /* An unconditional extra unit bounds every discarded suffix without
     * scanning the remaining high-precision limbs. */
    return mag_normalize((uint64_t)high + (unsigned)upper, (int64_t)a->expn - 30);
}
static magnitude mag_lower_difference(magnitude lower, magnitude upper) {
    if (!upper.mantissa)
        return lower;
    if (!lower.mantissa || lower.exponent < upper.exponent)
        return (magnitude){0, 0};
    int64_t distance = lower.exponent - upper.exponent;
    uint32_t tail = distance >= 30 ? 1
                                   : (upper.mantissa >> distance) +
                                         ((upper.mantissa & ((UINT32_C(1) << distance) - 1)) != 0);
    if (lower.mantissa <= tail)
        return (magnitude){0, 0};
    /* The difference fits in 30 bits, so normalization is exact. */
    return mag_normalize(lower.mantissa - tail, lower.exponent);
}
static magnitude mag_ulp(const bf_t *a, limb_t bits) {
    if (bf_is_zero(a))
        return (magnitude){0, 0};
    return (magnitude){UINT32_C(1) << 29, (int64_t)a->expn - bits - 29};
}
int xc_ball_export(xi *out, const ball *a, xi_precision p) {
    if (!a->radius.mantissa)
        return xi_point(out, &a->midpoint);
    int64_t exponent = a->radius.exponent + 30;
    if (exponent <= BF_EXP_ZERO || exponent >= BF_EXP_INF)
        return XI_ANALYTIC_UNSUPPORTED;
    uint32_t limb = a->radius.mantissa << 2;
    bf_t radius = {
        .ctx = &p.context->bf, .sign = 0, .expn = (slimb_t)exponent, .len = 1, .tab = &limb};
    int status = bf_sub(&out->lower, &a->midpoint, &radius, p.bits, BF_RNDD);
    status |= bf_add(&out->upper, &a->midpoint, &radius, p.bits, BF_RNDU);
    return status & ~BF_ST_INEXACT;
}
int xc_ball_import(ball *out, const xi *a, xi_precision p) {
    /* The lower endpoint is already a usable center. A radius U-L encloses
     * [L,U] without constructing (L+U)/2 and two separate distances. This
     * path is selected only for narrow inputs; error propagation retains the
     * full, slightly wider radius and the final accuracy check is unchanged. */
    bf_t width;
    bf_init(&p.context->bf, &width);
    int status = bf_set(&out->midpoint, &a->lower);
    status |= bf_sub(&width, &a->upper, &a->lower, p.bits, BF_RNDU);
    if (!(status & ~BF_ST_INEXACT))
        out->radius = mag_abs(&width, 1);
    bf_delete(&width);
    return status & ~BF_ST_INEXACT;
}
static void ball_init(ball *a, xc_mp_context *context) {
    bf_init(&context->bf, &a->midpoint);
    a->radius = (magnitude){0, 0};
}
static int ball_set(ball *out, const ball *a) {
    out->radius = a->radius;
    return bf_set(&out->midpoint, &a->midpoint);
}
static int ball_binary(ball *out, const ball *a, const ball *b, int operation, xi_precision p) {
    magnitude ar = a->radius, br = b->radius, radius, denominator = {0, 0};
    int status;
    if (operation == XCMP_ADD || operation == XCMP_SUB) {
        radius = mag_add(ar, br);
        status = operation == XCMP_ADD
                     ? bf_add(&out->midpoint, &a->midpoint, &b->midpoint, p.bits, BF_RNDN)
                     : bf_sub(&out->midpoint, &a->midpoint, &b->midpoint, p.bits, BF_RNDN);
    } else if (operation == XCMP_MUL) {
        magnitude aa = mag_abs(&a->midpoint, 1), ba = mag_abs(&b->midpoint, 1);
        /* |(A+a)(B+b)-AB| <= |A| rb + |B| ra + ra rb. */
        radius = mag_add(mag_mul(aa, br), mag_mul(ba, ar));
        radius = mag_add(radius, mag_mul(ar, br));
        status = bf_mul(&out->midpoint, &a->midpoint, &b->midpoint, p.bits, BF_RNDN);
    } else {
        denominator = mag_lower_difference(mag_abs(&b->midpoint, 0), br);
        if (!denominator.mantissa)
            return XI_ANALYTIC_UNSUPPORTED;
        radius = ar;
        status = bf_div(&out->midpoint, &a->midpoint, &b->midpoint, p.bits, BF_RNDN);
    }
    if (status & ~BF_ST_INEXACT)
        return status & ~BF_ST_INEXACT;
    magnitude rounding =
        status & BF_ST_INEXACT ? mag_ulp(&out->midpoint, p.bits) : (magnitude){0, 0};
    if (operation == XCMP_DIV) {
        /* The rounded quotient differs from A/B by at most rounding.
         * Perturbing A and B adds (ra + |A/B| rb)/(|B|-rb). */
        magnitude quotient = mag_add(mag_abs(&out->midpoint, 1), rounding);
        radius = mag_div(mag_add(radius, mag_mul(quotient, br)), denominator);
    }
    out->radius = mag_add(radius, rounding);
    return 0;
}
static int ball_elementary(ball *out, const ball *a, const ball *b, int operation, xi_precision p) {
    if (operation == EX_ABS &&
        (!a->radius.mantissa ||
         mag_lower_difference(mag_abs(&a->midpoint, 0), a->radius).mantissa)) {
        int status = ball_set(out, a);
        out->midpoint.sign = 0;
        return status;
    }
    if (operation == XCMP_TANH || operation == XCMP_SECH) {
        magnitude input_radius = a->radius;
        int sign = a->midpoint.sign;
        if (bf_is_zero(&a->midpoint)) {
            out->radius = input_radius;
            return bf_set_ui(&out->midpoint, operation == XCMP_SECH);
        }
        ball z, one, numerator, denominator;
        ball *values[] = {&z, &one, &numerator, &denominator};
        for (unsigned i = 0; i < 4; ++i)
            ball_init(values[i], p.context);
        int status = bf_set(&z.midpoint, &a->midpoint) | bf_set_ui(&one.midpoint, 1);
        z.midpoint.sign = 1;
        if (!status && operation == XCMP_TANH)
            status = bf_mul_2exp(&z.midpoint, 1, BF_PREC_INF, BF_RNDN);
        if (!status)
            status = ball_elementary(&z, &z, NULL, XCMP_EXP, p);
        if (!status && operation == XCMP_TANH) {
            status = ball_binary(&numerator, &one, &z, XCMP_SUB, p);
            status |= ball_binary(&denominator, &one, &z, XCMP_ADD, p);
        } else if (!status) {
            status = ball_binary(&numerator, &z, &z, XCMP_ADD, p);
            status |= ball_binary(&denominator, &z, &z, XCMP_MUL, p);
            if (!status)
                status = ball_binary(&denominator, &one, &denominator, XCMP_ADD, p);
        }
        if (!status)
            status = ball_binary(out, &numerator, &denominator, XCMP_DIV, p);
        if (!status) {
            /* tanh(x)=sgn(x)*(1-exp(-2|x|))/(1+exp(-2|x|));
             * sech(x)=2*exp(-|x|)/(1+exp(-2|x|)). One exponential
             * suffices and cannot overflow. Both derivatives have |f'|<=1. */
            if (operation == XCMP_TANH && sign)
                bf_neg(&out->midpoint);
            out->radius = mag_add(out->radius, input_radius);
        }
        for (unsigned i = 0; i < 4; ++i)
            bf_delete(&values[i]->midpoint);
        return status;
    }
    if (operation == XCMP_ATAN ||
        (operation == XCMP_EXP && (!a->radius.mantissa || a->radius.exponent + 30 <= 0))) {
        xi point, result;
        xc_mp_interval_init(p.context, &point);
        xc_mp_interval_init(p.context, &result);
        magnitude radius = a->radius;
        int used = 0, status = xi_point(&point, &a->midpoint);
        if (!status)
            status = operation == XCMP_ATAN ? xi_atan_reduced(&result, &point, p, &used)
                                            : xi_exp_reduced(&result, &point, p, &used);
        if (!status && used)
            status = xc_ball_import(out, &result, p);
        if (!status && used) {
            if (operation == XCMP_EXP) {
                /* exp(r)-1 <= 2r for 0<=r<=1. */
                ++radius.exponent;
                radius = mag_mul(radius, mag_abs(&result.upper, 1));
            }
            out->radius = mag_add(out->radius, radius);
        }
        xc_mp_interval_clear(&point);
        xc_mp_interval_clear(&result);
        if (status || used)
            return status;
    }
    if (operation == XCMP_SIN || operation == XCMP_COS || operation == XCMP_ATAN) {
        magnitude radius = a->radius;
        int exact_zero = bf_is_zero(&a->midpoint);
        int status = operation == XCMP_SIN ? bf_sin(&out->midpoint, &a->midpoint, p.bits, BF_RNDF)
                     : operation == XCMP_COS
                         ? bf_cos(&out->midpoint, &a->midpoint, p.bits, BF_RNDF)
                         : bf_atan(&out->midpoint, &a->midpoint, p.bits, BF_RNDF);
        if (status & ~BF_ST_INEXACT)
            return status & ~BF_ST_INEXACT;
        /* Real sin, cos and atan are 1-Lipschitz. Faithful rounding contributes
         * at most one ulp, except their exact values at zero. */
        out->radius = exact_zero ? radius : mag_add(radius, mag_ulp(&out->midpoint, p.bits));
        return 0;
    }
    if (operation == XCMP_EXP || operation == XCMP_LOG || operation == XCMP_SQRT) {
        magnitude radius = a->radius, denominator = {0, 0};
        int usable = 1;
        if (operation == XCMP_EXP)
            usable = p.bits <= 192 && (!radius.mantissa || radius.exponent + 30 <= 0);
        else if (a->midpoint.sign || bf_is_zero(&a->midpoint))
            usable = operation == XCMP_SQRT && bf_is_zero(&a->midpoint) && !radius.mantissa;
        else {
            denominator = mag_lower_difference(mag_abs(&a->midpoint, 0), radius);
            usable = denominator.mantissa != 0;
        }
        if (operation == XCMP_LOG && p.bits > 256)
            usable = 0;
        if (usable) {
            /* libbf's transcendental entry points require separate input and
             * output storage. Half-integer powers take an in-place square root. */
            bf_t temporary;
            bf_t *midpoint = &out->midpoint;
            if (out == a) {
                bf_init(&p.context->bf, &temporary);
                midpoint = &temporary;
            }
            int status = operation == XCMP_EXP   ? bf_exp(midpoint, &a->midpoint, p.bits, BF_RNDF)
                         : operation == XCMP_LOG ? bf_log(midpoint, &a->midpoint, p.bits, BF_RNDF)
                                                 : bf_sqrt(midpoint, &a->midpoint, p.bits, BF_RNDN);
            if (status & ~BF_ST_INEXACT) {
                if (out == a)
                    bf_delete(&temporary);
                return status & ~BF_ST_INEXACT;
            }
            if (out == a)
                bf_move(&out->midpoint, &temporary);
            magnitude rounding =
                status & BF_ST_INEXACT ? mag_ulp(&out->midpoint, p.bits) : (magnitude){0, 0};
            if (operation == XCMP_EXP) {
                /* For 0 <= r <= 1, exp(r)-1 <= 2r. */
                ++radius.exponent;
                radius = mag_mul(radius, mag_add(mag_abs(&out->midpoint, 1), rounding));
            } else if (operation == XCMP_LOG) {
                /* The derivative 1/x is bounded by 1/(M-r). */
                radius = mag_div(radius, denominator);
            } else if (radius.mantissa) {
                /* |sqrt(M+d)-sqrt(M)| <= |d|/sqrt(M), for M+d >= 0. */
                denominator = mag_lower_difference(mag_abs(&out->midpoint, 0), rounding);
                if (!denominator.mantissa)
                    return XI_ANALYTIC_UNSUPPORTED;
                radius = mag_div(radius, denominator);
            }
            out->radius = mag_add(radius, rounding);
            return 0;
        }
    }
    xi left, right, result;
    xc_mp_interval_init(p.context, &left);
    xc_mp_interval_init(p.context, &right);
    xc_mp_interval_init(p.context, &result);
    int status = xc_ball_export(&left, a, p);
    if (!status && b)
        status = xc_ball_export(&right, b, p);
    if (!status)
        status = operation == EX_ERF ? xi_erf(&result, &left, p)
                 : operation == EX_XLOG_POWER
                     ? xi_xlog_power(&result, &left, &right, p)
                 : operation == EX_EXP_MOMENT
                     ? xi_exp_moment(&result, &left, &right, p)
                     : xc_interval_operation(&result, &left, b ? &right : NULL, operation, p);
    if (!status)
        status = xc_ball_import(out, &result, p);
    xc_mp_interval_clear(&left);
    xc_mp_interval_clear(&right);
    xc_mp_interval_clear(&result);
    return status;
}
static int ball_power(ball *out, const ball *a, const ball *b, xi_precision p) {
    if (b->radius.mantissa || bf_is_zero(&b->midpoint))
        return ball_elementary(out, a, b, XCMP_POW, p);
    bf_t twice = b->midpoint, integer;
    ++twice.expn;
    int exponent;
    if (bf_get_int32(&exponent, &twice, 0) || exponent < -1000000 || exponent > 1000000)
        return ball_elementary(out, a, b, XCMP_POW, p);
    bf_init(&p.context->bf, &integer);
    int status = bf_set_si(&integer, exponent);
    int half_integer = !status && !bf_cmp(&integer, &twice);
    bf_delete(&integer);
    if (status || !half_integer)
        return status ? status : ball_elementary(out, a, b, XCMP_POW, p);
    ball base, value, one;
    ball_init(&base, p.context);
    ball_init(&value, p.context);
    ball_init(&one, p.context);
    status = ball_set(&base, a);
    unsigned power = exponent < 0 ? (unsigned)-exponent : (unsigned)exponent;
    if (!status && (power & 1))
        status = ball_elementary(&base, &base, NULL, XCMP_SQRT, p);
    else
        power /= 2;
    int have_value = 0;
    while (power && !status) {
        if (power & 1) {
            /* The first selected power is already enclosed. Multiplying it
             * by an exact one adds work and can only widen its radius. */
            status = have_value ? ball_binary(&value, &value, &base, XCMP_MUL, p)
                                : ball_set(&value, &base);
            have_value = 1;
        }
        power >>= 1;
        if (power && !status)
            status = ball_binary(&base, &base, &base, XCMP_MUL, p);
    }
    if (!status && exponent < 0) {
        status = bf_set_ui(&one.midpoint, 1);
        if (!status)
            status = ball_binary(&value, &one, &value, XCMP_DIV, p);
    }
    if (!status)
        status = ball_set(out, &value);
    bf_delete(&base.midpoint);
    bf_delete(&value.midpoint);
    bf_delete(&one.midpoint);
    return status;
}
void xc_expression_point_clear(xc_expression *e) {
    ball *values = e->ball_values;
    if (!values)
        return;
    for (size_t i = 0; i < e->count; ++i)
        bf_delete(&values[i].midpoint);
    free(values);
    e->ball_values = NULL;
    e->ball_precision = 0;
}
/* The returned value belongs to the expression and lasts until its next
 * evaluation. Quadrature consumes it directly instead of converting every
 * node back to endpoints and immediately importing it again. */
static int expression_ball(const ball **out, const ball *input, xi_precision p, xc_expression *e) {
    xc_mp_context *context = p.context;
    limb_t bits = p.bits;
    ball *values = e->ball_values;
    if (!values) {
        values = malloc(e->count * sizeof(*values));
        if (!values)
            return BF_ST_MEM_ERROR;
        for (size_t i = 0; i < e->count; ++i)
            ball_init(values + i, context);
        e->ball_values = values;
    }
    int reuse_constants = e->ball_precision == bits;
    if (!reuse_constants)
        e->ball_precision = 0;
    int status = 0;
    for (size_t i = 0; i < e->count && !status; ++i) {
        expression_node *node = e->nodes + i;
        if (reuse_constants && node->constant)
            continue;
        ball *value = values + i;
        const ball *a = node->left < 0 ? NULL : values + node->left;
        const ball *b = node->right < 0 ? NULL : values + node->right;
        if (node->operation == EX_X)
            status = ball_set(value, input);
        else if (node->operation == EX_NUMBER) {
            const char *end;
            int flags = bf_atof(&value->midpoint, node->literal, &end, 10, bits, BF_RNDN);
            status = flags & ~BF_ST_INEXACT;
            if (!status)
                value->radius =
                    flags & BF_ST_INEXACT ? mag_ulp(&value->midpoint, bits) : (magnitude){0, 0};
        } else if (node->operation == EX_PI || node->operation == EX_E ||
                   node->operation == EX_GAMMA) {
            xi constant;
            xc_mp_interval_init(context, &constant);
            if (node->operation == EX_PI)
                status = (bf_const_pi(&constant.lower, bits, BF_RNDD) |
                          bf_const_pi(&constant.upper, bits, BF_RNDU)) &
                         ~BF_ST_INEXACT;
            else if (node->operation == EX_E) {
                status = xi_integer(&constant, 1);
                if (!status)
                    status = xi_exp(&constant, &constant, p);
            } else
                status = xi_gamma(&constant, p);
            if (!status)
                status = xc_ball_import(value, &constant, p);
            xc_mp_interval_clear(&constant);
        } else if (node->operation == EX_NEGATE) {
            status = ball_set(value, a);
            bf_neg(&value->midpoint);
        } else if (node->operation >= XCMP_ADD && node->operation <= XCMP_DIV)
            status = ball_binary(value, a, b, node->operation, p);
        else if (node->operation == XCMP_POW)
            status = ball_power(value, a, b, p);
        else
            status = ball_elementary(value, a, b, node->operation, p);
    }
    if (!status) {
        e->ball_precision = bits;
        *out = values + e->count - 1;
    }
    return status;
}
int xc_expression_point(xc_mp_context *context, xi *out, const xi *x, limb_t bits,
                        xc_expression *e) {
    xi_precision p = {context, bits};
    ball input;
    ball_init(&input, context);
    int status = xc_ball_import(&input, x, p);
    if (!status && input.radius.mantissa &&
        (bf_is_zero(&input.midpoint) ||
         input.radius.exponent + 30 >= (int64_t)input.midpoint.expn - 16))
        status = XI_ANALYTIC_UNSUPPORTED;
    const ball *value = NULL;
    if (!status)
        status = expression_ball(&value, &input, p, e);
    if (!status)
        status = xc_ball_export(out, value, p);
    bf_delete(&input.midpoint);
    return status && !(status & BF_ST_MEM_ERROR) ? XI_ANALYTIC_UNSUPPORTED : status;
}
int xc_expression_gauss_sum(xi *out, const xi *midpoint, const xi *half, const xc_gauss_rule *rule,
                            xi_precision p, xc_expression *e, size_t *evaluations) {
    ball center, scale, offset, point, value, term, sum;
    ball *temporary[] = {&center, &scale, &offset, &point, &value, &term, &sum};
    for (unsigned i = 0; i < sizeof(temporary) / sizeof(*temporary); ++i)
        ball_init(temporary[i], p.context);
    int status = xc_ball_import(&center, midpoint, p);
    if (!status)
        status = xc_ball_import(&scale, half, p);
    const ball *evaluated = NULL;
    for (unsigned i = 0; i < rule->points / 2 && !status; ++i) {
        status = ball_binary(&offset, &scale, rule->node + i, XCMP_MUL, p);
        if (!status)
            status = ball_binary(&point, &center, &offset, XCMP_ADD, p);
        if (!status) {
            status = expression_ball(&evaluated, &point, p, e);
            ++*evaluations;
        }
        if (!status)
            status = ball_set(&value, evaluated);
        if (!status)
            status = ball_binary(&point, &center, &offset, XCMP_SUB, p);
        if (!status) {
            status = expression_ball(&evaluated, &point, p, e);
            ++*evaluations;
        }
        if (!status)
            status = ball_binary(&value, &value, evaluated, XCMP_ADD, p);
        if (!status)
            status = ball_binary(&term, &value, rule->weight + i, XCMP_MUL, p);
        if (!status)
            status = ball_binary(&sum, &sum, &term, XCMP_ADD, p);
    }
    if (!status)
        status = ball_binary(&sum, &sum, &scale, XCMP_MUL, p);
    if (!status)
        status = xc_ball_export(out, &sum, p);
    for (unsigned i = 0; i < sizeof(temporary) / sizeof(*temporary); ++i)
        bf_delete(&temporary[i]->midpoint);
    return status && !(status & BF_ST_MEM_ERROR) ? XI_ANALYTIC_UNSUPPORTED : status;
}
