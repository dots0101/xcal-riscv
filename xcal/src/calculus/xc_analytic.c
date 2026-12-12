/* SPDX-License-Identifier: MIT
 * Complex disks with real centers prove analyticity without evaluating a
 * dense derivative series. Inscribed Bernstein ellipses bound the Gauss remainder.
 * Every radius is rounded upward; an unproved branch returns an error.
 */
#include "xc_expression_internal.h"
#include "xc_interval_internal.h"
#include "xc_gauss_geometry.h"
#include <stdlib.h>

typedef struct {
    xi center, radius;
} disk;
static void disk_init(disk *d, xc_mp_context *c) {
    xc_mp_interval_init(c, &d->center);
    xc_mp_interval_init(c, &d->radius);
}
static void disk_clear(disk *d) {
    xc_mp_interval_clear(&d->center);
    xc_mp_interval_clear(&d->radius);
}
static int magnitude(xi *r, const xi *a) {
    int s = xi_magnitude(&r->upper, a);
    return s ? s : bf_set(&r->lower, &r->upper);
}
static int radius_up(disk *d) {
    if (!xi_valid(&d->radius) || (d->radius.upper.sign && !bf_is_zero(&d->radius.upper)))
        return BF_ST_INVALID_OP;
    /* -log(1) is negative zero, which is still a valid zero disk radius. */
    if (bf_is_zero(&d->radius.upper))
        d->radius.upper.sign = 0;
    return bf_set(&d->radius.lower, &d->radius.upper);
}
static int disk_copy(disk *r, const disk *a) {
    return xi_set(&r->center, &a->center) | xi_set(&r->radius, &a->radius);
}
static int disk_constant(disk *r, int n) {
    return xi_integer(&r->center, n) | xi_integer(&r->radius, 0);
}
static int disk_operation(disk *r, const disk *a, const disk *b, int operation, xi_precision p);
/* A disk enclosing cosh(z) can contain zero even when cosh has no zero in
 * the input disk. Bound the reciprocal using the elementary function. */
static int disk_sech(disk *r, const disk *a, xi_precision p) {
    xi distance, negative, denominator, one;
    xi *v[] = {&distance, &negative, &denominator, &one};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_integer(&one, 1);
    if (!s && !xi_zero_in(&a->center)) {
        s = a->center.lower.sign ? xi_neg(&distance, &a->center) : xi_set(&distance, &a->center);
        if (!s)
            s = xi_sub(&distance, &distance, &a->radius, p);
    }
    if (!s && !distance.lower.sign && !bf_is_zero(&distance.lower)) {
        /* |cosh(z)| >= sinh(|center|-radius). */
        s = xi_neg(&negative, &distance);
        if (!s)
            s = xi_exp(&distance, &distance, p) | xi_exp(&negative, &negative, p);
        if (!s)
            s = xi_sub(&denominator, &distance, &negative, p);
        if (!s)
            s = xi_scale(&denominator, &denominator, 1, 2, p);
    } else if (!s && bf_cmp(&a->radius.upper, &one.lower) <= 0) {
        /* |cosh(u+iv)|^2 = sinh(u)^2 + cos(v)^2 >= cos(radius)^2. */
        s = xi_sin_cos(&denominator, &a->radius, 1, p);
    } else if (!s)
        s = BF_ST_INVALID_OP;
    if (!s && (denominator.lower.sign || bf_is_zero(&denominator.lower)))
        s = BF_ST_INVALID_OP;
    if (!s)
        s = xi_div(&r->radius, &one, &denominator, p) | xi_integer(&r->center, 0);
    if (!s)
        s = radius_up(r);
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int disk_product(disk *r, const disk *a, const disk *b, int divide, xi_precision p) {
    xi ac, bc, term, denominator;
    xi *v[] = {&ac, &bc, &term, &denominator};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = 0;
    if (divide) {
        if (xi_zero_in(&b->center))
            s = BF_ST_INVALID_OP;
        if (!s)
            s = xi_point(&bc, b->center.lower.sign ? &b->center.upper : &b->center.lower);
        if (!s && bc.lower.sign)
            s = xi_neg(&bc, &bc);
        if (!s)
            s = xi_sub(&denominator, &bc, &b->radius, p);
        if (!s && (denominator.lower.sign || bf_is_zero(&denominator.lower)))
            s = BF_ST_INVALID_OP;
        if (!s)
            s = xi_div(&r->center, &a->center, &b->center, p);
        if (!s)
            s = magnitude(&ac, &r->center);
        if (!s)
            s = xi_mul(&term, &ac, &b->radius, p);
        if (!s)
            s = xi_add(&term, &term, &a->radius, p);
        if (!s)
            s = xi_div(&r->radius, &term, &denominator, p);
    } else {
        s = magnitude(&ac, &a->center) | magnitude(&bc, &b->center);
        if (!s)
            s = xi_add(&ac, &ac, &a->radius, p);
        if (!s)
            s = xi_mul(&term, &ac, &b->radius, p);
        if (!s)
            s = xi_mul(&r->radius, &bc, &a->radius, p);
        if (!s)
            s = xi_add(&r->radius, &r->radius, &term, p);
        if (!s)
            s = xi_mul(&r->center, &a->center, &b->center, p);
    }
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int disk_exp_log(disk *r, const disk *a, int logarithm, xi_precision p) {
    xi one, term;
    xc_mp_interval_init(p.context, &one);
    xc_mp_interval_init(p.context, &term);
    int s = xi_integer(&one, 1);
    if (logarithm) {
        if (a->center.lower.sign || bf_is_zero(&a->center.lower))
            s = BF_ST_INVALID_OP;
        if (!s)
            s = xi_point(&term, &a->center.lower);
        if (!s)
            s = xi_div(&term, &a->radius, &term, p);
        if (!s)
            s = xi_sub(&term, &one, &term, p);
        if (!s)
            s = xi_log(&term, &term, p);
        if (!s)
            s = xi_neg(&r->radius, &term);
        if (!s)
            s = xi_log(&r->center, &a->center, p);
    } else {
        if (!s)
            s = xi_exp(&term, &a->radius, p);
        if (!s)
            s = xi_sub(&term, &term, &one, p);
        if (!s)
            s = xi_exp(&r->center, &a->center, p);
        if (!s)
            s = xi_mul(&r->radius, &r->center, &term, p);
    }
    xc_mp_interval_clear(&one);
    xc_mp_interval_clear(&term);
    return s;
}
static int disk_trig(disk *r, const disk *a, int cosine, xi_precision p) {
    xi sine, cos, term, one;
    xi *v[] = {&sine, &cos, &term, &one};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_sin_cos(&sine, &a->center, 0, p) | xi_sin_cos(&cos, &a->center, 1, p);
    if (!s)
        s = xi_set(&r->center, cosine ? &cos : &sine);
    if (!s)
        s = magnitude(&sine, &sine) | magnitude(&cos, &cos);
    if (!s)
        s = xi_add(&term, &sine, &cos, p);
    if (!s)
        s = xi_exp(&r->radius, &a->radius, p) | xi_integer(&one, 1);
    if (!s)
        s = xi_sub(&r->radius, &r->radius, &one, p);
    if (!s)
        s = xi_mul(&r->radius, &r->radius, &term, p);
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
static int disk_power(disk *r, const disk *a, const disk *b, xi_precision p) {
    disk base, value, temporary, one;
    disk *v[] = {&base, &value, &temporary, &one};
    for (unsigned i = 0; i < 4; ++i)
        disk_init(v[i], p.context);
    int exponent = 0,
        integer = bf_is_zero(&b->radius.upper) && bf_cmp(&b->center.lower, &b->center.upper) == 0;
    if (integer) {
        int status = bf_get_int32(&exponent, &b->center.lower, 0);
        xi_integer(&one.center, exponent);
        integer = !status && !bf_cmp(&one.center.lower, &b->center.lower) && exponent >= -1000000 &&
                  exponent <= 1000000;
    }
    int s = 0;
    if (integer) {
        s = disk_copy(&base, a) | disk_constant(&value, 1) | disk_constant(&one, 1);
        unsigned n = exponent < 0 ? (unsigned)-exponent : (unsigned)exponent;
        while (n && !s) {
            if (n & 1) {
                s = disk_operation(&temporary, &value, &base, XCMP_MUL, p);
                if (!s)
                    s = disk_copy(&value, &temporary);
            }
            n >>= 1;
            if (n && !s) {
                s = disk_operation(&temporary, &base, &base, XCMP_MUL, p);
                if (!s)
                    s = disk_copy(&base, &temporary);
            }
        }
        if (!s)
            s = exponent < 0 ? disk_operation(r, &one, &value, XCMP_DIV, p) : disk_copy(r, &value);
    } else {
        s = disk_operation(&base, a, NULL, XCMP_LOG, p);
        if (!s)
            s = disk_operation(&value, &base, b, XCMP_MUL, p);
        if (!s)
            s = disk_operation(r, &value, NULL, XCMP_EXP, p);
    }
    for (unsigned i = 0; i < 4; ++i)
        disk_clear(v[i]);
    return s;
}
/* Inputs and output do not alias. Internal compositions use distinct disks. */
static int disk_operation(disk *r, const disk *a, const disk *b, int operation, xi_precision p) {
    int s = 0;
    switch (operation) {
    case EX_NEGATE:
        s = xi_neg(&r->center, &a->center) | xi_set(&r->radius, &a->radius);
        break;
    case XCMP_ADD:
    case XCMP_SUB:
        s = operation == XCMP_ADD ? xi_add(&r->center, &a->center, &b->center, p)
                                  : xi_sub(&r->center, &a->center, &b->center, p);
        if (!s)
            s = xi_add(&r->radius, &a->radius, &b->radius, p);
        break;
    case XCMP_MUL:
    case XCMP_DIV:
        s = disk_product(r, a, b, operation == XCMP_DIV, p);
        break;
    case XCMP_EXP:
    case XCMP_LOG:
        s = disk_exp_log(r, a, operation == XCMP_LOG, p);
        break;
    case XCMP_SIN:
    case XCMP_COS:
        s = disk_trig(r, a, operation == XCMP_COS, p);
        break;
    case XCMP_POW:
        s = disk_power(r, a, b, p);
        break;
    case XCMP_SECH:
        s = disk_sech(r, a, p);
        break;
    default: {
        disk u, v, w, one;
        disk *temporary[] = {&u, &v, &w, &one};
        for (unsigned i = 0; i < 4; ++i)
            disk_init(temporary[i], p.context);
        s = disk_constant(&one, 1);
        if (!s)
            switch (operation) {
            case XCMP_EXPM1:
                s = disk_operation(&u, a, NULL, XCMP_EXP, p);
                if (!s)
                    s = disk_operation(r, &u, &one, XCMP_SUB, p);
                break;
            case XCMP_LOG1P:
                s = disk_operation(&u, a, &one, XCMP_ADD, p);
                if (!s)
                    s = disk_operation(r, &u, NULL, XCMP_LOG, p);
                break;
            case XCMP_SQRT:
            case EX_CBRT:
            case EX_ROOTN: {
                int n = operation == XCMP_SQRT ? 2 : 3;
                if (operation == EX_ROOTN) {
                    int status = bf_get_int32(&n, &b->center.lower, 0);
                    xi_integer(&u.center, n);
                    if (status || !bf_is_zero(&b->radius.upper) ||
                        bf_cmp(&b->center.lower, &b->center.upper) ||
                        bf_cmp(&u.center.lower, &b->center.lower))
                        s = BF_ST_INVALID_OP;
                }
                if (!s && !n)
                    s = BF_ST_INVALID_OP;
                if (!s)
                    s = disk_constant(&u, n);
                if (!s)
                    s = disk_operation(&v, &one, &u, XCMP_DIV, p);
                if (!s)
                    s = disk_power(r, a, &v, p);
                break;
            }
            case XCMP_TAN:
                s = disk_operation(&u, a, NULL, XCMP_SIN, p) |
                    disk_operation(&v, a, NULL, XCMP_COS, p);
                if (!s)
                    s = disk_operation(r, &u, &v, XCMP_DIV, p);
                break;
            case XCMP_SINH:
            case XCMP_COSH:
            case XCMP_TANH:
                s = disk_operation(&u, a, NULL, XCMP_EXP, p) |
                    disk_operation(&w, a, NULL, EX_NEGATE, p);
                if (!s)
                    s = disk_operation(&v, &w, NULL, XCMP_EXP, p);
                if (!s)
                    s = disk_operation(&w, &u, &v, operation == XCMP_COSH ? XCMP_ADD : XCMP_SUB, p);
                if (!s && operation == XCMP_TANH) {
                    s = disk_operation(&one, &u, &v, XCMP_ADD, p);
                    if (!s)
                        s = disk_operation(r, &w, &one, XCMP_DIV, p);
                } else if (!s)
                    s = xi_scale(&r->center, &w.center, 1, 2, p) |
                        xi_scale(&r->radius, &w.radius, 1, 2, p);
                break;
            case EX_SINC:
            case EX_EXPREL:
                s = xi_entire_coefficients(p.context, &r->center, &a->center, 0, p.bits,
                                           operation == EX_SINC ? (void *)1 : NULL);
                if (!s)
                    s = xi_set(&u.center, &a->radius);
                if (!s && operation == EX_EXPREL && !a->center.upper.sign)
                    s = xi_add(&u.center, &u.center, &a->center, p);
                if (!s)
                    s = xi_exp(&v.center, &u.center, p);
                if (!s)
                    s = xi_mul(&u.center, &v.center, &a->radius, p);
                if (!s)
                    s = xi_scale(&r->radius, &u.center, 1, 2, p);
                break;
            default:
                s = BF_ST_INVALID_OP;
                break;
            }
        for (unsigned i = 0; i < 4; ++i)
            disk_clear(temporary[i]);
        break;
    }
    }
    return s ? s : radius_up(r);
}
static int analytic_disk(disk *result, const xi *midpoint, const xi *radius, xi_precision p,
                         xc_expression *e) {
    disk *values = e->analytic_values;
    if (!values) {
        values = malloc(e->count * sizeof(*values));
        if (!values)
            return BF_ST_MEM_ERROR;
        for (size_t i = 0; i < e->count; ++i)
            disk_init(values + i, p.context);
        e->analytic_values = values;
    }
    int s = 0;
    for (size_t i = 0; i < e->count && !s; ++i) {
        expression_node *n = e->nodes + i;
        if (n->constant && e->analytic_constants_valid)
            continue;
        disk *r = values + i;
        const disk *a = n->left < 0 ? NULL : values + n->left,
                   *b = n->right < 0 ? NULL : values + n->right;
        if (n->operation == EX_X)
            s = xi_set(&r->center, midpoint) | xi_set(&r->radius, radius);
        else if (n->operation == EX_NUMBER)
            s = xc_mp_interval_parse(&r->center, n->literal, p.bits) | xi_integer(&r->radius, 0);
        else if (n->operation == EX_PI)
            s = ((bf_const_pi(&r->center.lower, p.bits, BF_RNDD) |
                  bf_const_pi(&r->center.upper, p.bits, BF_RNDU)) &
                 ~BF_ST_INEXACT) |
                xi_integer(&r->radius, 0);
        else if (n->operation == EX_GAMMA)
            s = xi_gamma(&r->center, p) | xi_integer(&r->radius, 0);
        else if (n->operation == EX_E) {
            s = disk_constant(r, 1);
            if (!s)
                s = xi_exp(&r->center, &r->center, p);
        } else if (n->operation == XCMP_DIV && n->right >= 0) {
            /* For cosh(g)^n, invert cosh before taking the integer power. */
            expression_node *denominator = e->nodes + n->right;
            int power = 1, cosh_node = n->right;
            if (denominator->operation == XCMP_POW) {
                const disk *exponent = values + denominator->right;
                int status = bf_get_int32(&power, &exponent->center.lower, 0);
                cosh_node = denominator->left;
                if (status || power < 1 || power > 1000000 ||
                    !bf_is_zero(&exponent->radius.upper) ||
                    bf_cmp(&exponent->center.lower, &exponent->center.upper))
                    cosh_node = -1;
                else {
                    s = xi_integer(&r->center, power);
                    if (s || bf_cmp(&r->center.lower, &exponent->center.lower))
                        cosh_node = -1;
                }
            }
            if (s)
                break;
            if (cosh_node >= 0 && e->nodes[cosh_node].operation == XCMP_COSH) {
                disk reciprocal, exponent, raised;
                disk_init(&reciprocal, p.context);
                disk_init(&exponent, p.context);
                disk_init(&raised, p.context);
                s = disk_sech(&reciprocal, values + e->nodes[cosh_node].left, p);
                if (!s)
                    s = disk_constant(&exponent, power);
                if (!s)
                    s = disk_power(&raised, &reciprocal, &exponent, p);
                if (!s)
                    s = disk_product(r, a, &raised, 0, p);
                disk_clear(&reciprocal);
                disk_clear(&exponent);
                disk_clear(&raised);
            } else
                s = disk_operation(r, a, b, n->operation, p);
        } else
            s = disk_operation(r, a, b, n->operation, p);
    }
    if (!s)
        s = disk_copy(result, values + e->count - 1);
    if (!s)
        e->analytic_constants_valid = 1;
    return s;
}
void xc_expression_analytic_clear(xc_expression *e) {
    disk *values = e->analytic_values;
    if (!values)
        return;
    for (size_t i = 0; i < e->count; ++i)
        disk_clear(values + i);
    free(values);
    e->analytic_values = NULL;
    e->analytic_constants_valid = 0;
}
int xc_expression_gauss_remainder(xi *bound, unsigned *points, const xi *domain, unsigned order,
                                  limb_t target_bits, const bf_t *budget, size_t budget_parts,
                                  xi_precision p, xc_expression *expression) {
    /* Only an upper bound is needed here, not an accurate function value.
     * Directed 64-bit arithmetic preserves the proof at every answer precision. */
    p.bits = 64;
    int degree = expression->nodes[expression->count - 1].degree;
    if (degree >= 0 && degree < (int)order) {
        /* The Taylor path still checks all intermediate domains. */
        return XI_ANALYTIC_UNSUPPORTED;
    }
    for (size_t i = 0; i < expression->count; ++i)
        switch (expression->nodes[i].operation) {
        case EX_X:
        case EX_NUMBER:
        case EX_PI:
        case EX_GAMMA:
        case EX_E:
        case EX_NEGATE:
        case XCMP_ADD:
        case XCMP_SUB:
        case XCMP_MUL:
        case XCMP_DIV:
        case XCMP_POW:
        case XCMP_EXP:
        case XCMP_LOG:
        case XCMP_SIN:
        case XCMP_COS:
        case XCMP_SQRT:
        case XCMP_EXPM1:
        case XCMP_LOG1P:
        case XCMP_TAN:
        case XCMP_SINH:
        case XCMP_COSH:
        case XCMP_TANH:
        case XCMP_SECH:
        case EX_SINC:
        case EX_EXPREL:
            break;
        default:
            return XI_ANALYTIC_UNSUPPORTED;
        }
    disk image;
    disk_init(&image, p.context);
    xi mid, half, radius, mass, candidate, target;
    xi *v[] = {&mid, &half, &radius, &mass, &candidate, &target};
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = bf_add(&mid.lower, &domain->lower, &domain->upper, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_mul_2exp(&mid.lower, -1, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_set(&mid.upper, &mid.lower);
    if (!s)
        s = bf_sub(&half.lower, &domain->upper, &domain->lower, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_mul_2exp(&half.lower, -1, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_set(&half.upper, &half.lower);
    if (!s)
        s = bf_set_ui(&target.upper, budget_parts);
    if (!s)
        s = bf_div(&target.lower, budget, &target.upper, p.bits, BF_RNDD) & ~BF_ST_INEXACT;
    if (!s)
        s = bf_set(&target.upper, &target.lower);
    /* Intermediate radii matter when a nearby singularity excludes R=2h. */
    unsigned best = 0, limit = target_bits <= 160 ? 64 : 128;
    for (unsigned i = 0; i < sizeof(xc_gauss_geometries) / sizeof(*xc_gauss_geometries) && !s;
         ++i) {
        const xc_gauss_geometry *geometry = xc_gauss_geometries + i;
        s = xi_scale(&radius, &half, geometry->radius_eighths, 8, p);
        if (!s)
            s = analytic_disk(&image, &mid, &radius, p, expression);
        if (s & BF_ST_MEM_ERROR)
            break;
        if (s) {
            s = 0;
            break;
        }
        s = magnitude(&mass, &image.center);
        if (!s)
            s = xi_add(&mass, &mass, &image.radius, p);
        if (!s)
            s = xi_mul(&mass, &mass, &half, p);
        /* For R/h fixed by the table, the whole coefficient
         * 64 / (15*(rho^2-1)*rho^(2*n-2)) is independent of the panel.
         * Its stored dyadic upper bound has an exact-integer certificate. */
        for (unsigned j = 0; j < sizeof(xc_gauss_node_counts) / sizeof(*xc_gauss_node_counts) && !s;
             ++j) {
            unsigned n = xc_gauss_node_counts[j];
            if (n > limit || (best && n > best))
                break;
            const xc_gauss_factor *factor = geometry->factors + j;
            /* This read-only view borrows static limbs; bf_mul never owns or
             * changes its inputs, so it requires no allocation or cleanup. */
            bf_t coefficient = {.ctx = &p.context->bf,
                                .sign = 0,
                                .expn = factor->exponent,
                                .len = 2,
                                .tab = (limb_t *)factor->limbs};
            s = bf_mul(&candidate.upper, &mass.upper, &coefficient, p.bits, BF_RNDU) &
                ~BF_ST_INEXACT;
            if (!s && bf_cmp(&candidate.upper, &target.lower) <= 0 &&
                (!best || n < best || bf_cmp(&candidate.upper, &bound->upper) < 0)) {
                s = bf_set(&bound->upper, &candidate.upper) |
                    bf_set(&bound->lower, &candidate.upper);
                bf_neg(&bound->lower);
                best = n;
                break;
            }
        }
        if (best == 16)
            break;
    }
    *points = best;
    disk_clear(&image);
    for (unsigned i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_clear(v[i]);
    return s ? s : best ? 0 : (int)XC_MP_NO_CONVERGENCE;
}
