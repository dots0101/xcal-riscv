/* SPDX-License-Identifier: MIT
 * Finite trigonometric substitutions. The expression parser proves the
 * structure and domain. This file encloses the transformed endpoints.
 */
#include "xc_integration_internal.h"

/* For g=sin(x) H(cos(x)) and H even, g(pi-x)=g(x). An affine L
 * satisfies L(x)+L(pi-x)=2L(pi/2). Thus the moment over [a,pi-a]
 * equals 2L(pi/2) times the integral of H from 0 to cos(a).
 * An interval enclosing pi is never an exact endpoint identity. Enclose
 * the signed integral on the remaining sliver by length times range. */
static int reflection_terms(xi *scale, xi *correction, xc_expression *expression,
                            xc_expression *weight, const xi *a, const xi *b, limb_t bits,
                            xi_precision p, xc_enclosure_work *work) {
    xi pi, mirror, domain, delta, value, factor;
    xi *all[] = {&pi, &mirror, &domain, &delta, &value, &factor};
    for (size_t i = 0; i < sizeof(all) / sizeof(*all); ++i)
        xc_mp_interval_init(p.context, all[i]);
    int s;
    s = (bf_const_pi(&pi.lower, p.bits, BF_RNDD) | bf_const_pi(&pi.upper, p.bits, BF_RNDU)) &
        ~BF_ST_INEXACT;
    if (!s)
        s = xi_sub(&mirror, &pi, a, p);
    if (!s)
        s = xi_sub(&delta, b, &mirror, p);
    /* This cutoff only avoids expensive, unpromising trials. */
    if (!s && (delta.lower.expn > -(slimb_t)(bits / 4) || delta.upper.expn > -(slimb_t)(bits / 4)))
        s = XI_ANALYTIC_UNSUPPORTED;
    if (!s)
        s = bf_set(&domain.lower,
                   bf_cmp(&mirror.lower, &b->lower) < 0 ? &mirror.lower : &b->lower) |
            bf_set(&domain.upper, bf_cmp(&mirror.upper, &b->upper) > 0 ? &mirror.upper : &b->upper);
    if (!s) {
        s = xc_expression_taylor(p.context, &value, &domain, 0, p.bits, expression);
        ++work->evaluations;
    }
    if (!s)
        s = xi_mul(correction, &delta, &value, p);
    if (!s)
        s = xi_scale(&value, &pi, 1, 2, p);
    if (!s) {
        s = xc_expression_taylor(p.context, &factor, &value, 0, p.bits, weight);
        ++work->evaluations;
    }
    if (!s)
        s = xi_scale(scale, &factor, 2, 1, p);
    for (size_t i = 0; i < sizeof(all) / sizeof(*all); ++i)
        xc_mp_interval_clear(all[i]);
    return s;
}

static int integrate_kernel(xi *result, xc_expression *kernel, const xi *lo, const xi *hi,
                            limb_t bits, size_t capacity, xi_precision p, xc_enclosure_work *work) {
    xi u, v;
    xc_mp_interval_init(p.context, &u);
    xc_mp_interval_init(p.context, &v);
    int s;
    xc_expression *primitive = xc_expression_primitive(kernel);
    if (primitive) {
        s = xc_expression_taylor(p.context, &u, lo, 0, p.bits, primitive);
        ++work->evaluations;
        if (!s) {
            s = xc_expression_taylor(p.context, &v, hi, 0, p.bits, primitive);
            ++work->evaluations;
        }
        if (!s)
            s = xi_sub(result, &v, &u, p);
    } else if (kernel->nodes[kernel->count - 1].degree >= 0) {
        xc_enclosure_work part = {0};
        s = xc_integrate_enclosed_bounds(p.context, result, xc_expression_taylor, kernel, lo, hi,
                                         bits + 8, capacity, &part);
        xc_add_work(work, &part);
    } else {
        s = XI_ANALYTIC_UNSUPPORTED;
    }
    xc_mp_interval_clear(&u);
    xc_mp_interval_clear(&v);
    return s;
}

int xc_integrate_trig(xi *result, xc_expression *expression, const xi *a, const xi *b, limb_t bits,
                      size_t capacity, xi_precision p, xc_enclosure_work *work) {
    xc_expression *kernel, *weight;
    int op = xc_expression_trig_kernel(expression, &kernel, &weight);
    if (op < 0)
        return XI_ANALYTIC_UNSUPPORTED;

    xi lo, hi, correction, scale;
    xi *all[] = {&lo, &hi, &correction, &scale};
    for (size_t i = 0; i < sizeof(all) / sizeof(*all); ++i)
        xc_mp_interval_init(p.context, all[i]);

    /* sin(x) dx = -d cos(x), so only the cosine substitution swaps bounds. */
    int cosine = op == XCMP_SIN;
    int s;
    if (weight) {
        s = reflection_terms(&scale, &correction, expression, weight, a, b, bits, p, work);
        if (!s)
            s = xi_integer(&lo, 0);
    } else {
        s = xi_sin_cos(&lo, cosine ? b : a, cosine, p);
    }
    if (!s)
        s = xi_sin_cos(&hi, cosine ? a : b, cosine, p);
    if (!s)
        s = integrate_kernel(result, kernel, &lo, &hi, bits, capacity, p, work);
    if (!s && weight) {
        s = xi_mul(result, result, &scale, p);
        if (!s)
            s = xi_add(result, result, &correction, p);
    }
    if (!s && !xc_enclosure_meets_accuracy(p.context, result, bits))
        s = XI_ANALYTIC_UNSUPPORTED;
    for (unsigned i = 0; i < sizeof(all) / sizeof(*all); ++i)
        xc_mp_interval_clear(all[i]);
    xc_expression_destroy(weight);
    xc_expression_destroy(kernel);
    return s;
}
