/* SPDX-License-Identifier: MIT
 * Explicit positive-series and geometric-tail bounds for removable functions
 * and Euler's constant. li still uses the shared numerical integrator.
 */
#include "xc_interval_internal.h"

int xi_gamma(xi *result, xi_precision requested) {
    xc_mp_context *c = requested.context;
    if (c->gamma_enclosure_precision >= requested.bits) {
        int s = bf_set(&result->lower, &c->gamma_lower) | bf_set(&result->upper, &c->gamma_upper);
        s |= bf_round(&result->lower, requested.bits, BF_RNDD) |
             bf_round(&result->upper, requested.bits, BF_RNDU);
        return s & ~BF_ST_INEXACT;
    }
    if (requested.bits > 10000000)
        return XC_MP_NO_CONVERGENCE;
    xi_precision p = {c, requested.bits + 48};
    unsigned n = (unsigned)(requested.bits + 96) / 4;
    xi term, isum, harmonic, ssum, one, temporary, tail, logn, delta;
    xi *v[] = {&term, &isum, &harmonic, &ssum, &one, &temporary, &tail, &logn, &delta};
    for (unsigned i = 0; i < 9; ++i)
        xc_mp_interval_init(c, v[i]);
    int s = xi_integer(&term, 1) | xi_integer(&isum, 1) | xi_integer(&one, 1) |
            xi_integer(&harmonic, 0) | xi_integer(&ssum, 0);
    bf_t threshold;
    bf_init(&c->bf, &threshold);
    unsigned k = 0;
    int bounded = 0;
    for (k = 1; k < 8 * n + (unsigned)requested.bits + 128 && !s; ++k) {
        s = xi_scale(&term, &term, (int64_t)n * n, (uint64_t)k * k, p);
        if (!s)
            s = xi_scale(&temporary, &one, 1, k, p);
        if (!s)
            s = xi_add(&harmonic, &harmonic, &temporary, p);
        if (!s)
            s = xi_add(&isum, &isum, &term, p);
        if (!s)
            s = xi_mul(&temporary, &term, &harmonic, p);
        if (!s)
            s = xi_add(&ssum, &ssum, &temporary, p);
        if (k > 2 * n && !s) {
            s = bf_set(&threshold, &isum.lower);
            s |= bf_mul_2exp(&threshold, -(slimb_t)requested.bits - 32, p.bits, BF_RNDD) &
                 ~BF_ST_INEXACT;
            if (bf_cmp(&term.upper, &threshold) < 0) {
                bounded = 1;
                break;
            }
        }
    }
    if (!s && !bounded)
        s = XC_MP_NO_CONVERGENCE;
    if (!s) {
        /* For k >= 2n, successive a_j=n^(2j)/(j!)^2 have ratio < 1/4;
         * a_j H_j have ratio < 1/2. Including the first omitted term gives
         * the simple upper bounds 2*a_(k+1) and 2*a_(k+1)*H_(k+1). */
        s = xi_scale(&term, &term, (int64_t)n * n, (uint64_t)(k + 1) * (k + 1), p);
        if (!s)
            s = xi_scale(&temporary, &one, 1, k + 1, p);
        if (!s)
            s = xi_add(&harmonic, &harmonic, &temporary, p);
        if (!s)
            s = xi_scale(&tail, &term, 2, 1, p);
        if (!s)
            s = bf_add(&isum.upper, &isum.upper, &tail.upper, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
        if (!s)
            s = xi_mul(&tail, &tail, &harmonic, p);
        if (!s)
            s = bf_add(&ssum.upper, &ssum.upper, &tail.upper, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
        if (!s)
            s = xi_div(&temporary, &ssum, &isum, p);
        if (!s)
            s = xi_integer(&logn, n);
        if (!s)
            s = xi_log(&logn, &logn, p);
        if (!s)
            s = xi_sub(result, &temporary, &logn, p);
        /* Brent-McMillan identity: gamma = S/I - log n - K0(2n)/I0(2n).
         * Integral bounds cos(theta)>=1-theta^2/2 and cosh(t)>=1+t^2/2
         * give 0 < K0(2n)/I0(2n) < 8 exp(-4n), for n>=1. */
        if (!s)
            s = xi_integer(&delta, -4 * (int64_t)n);
        if (!s)
            s = xi_exp(&delta, &delta, p);
        if (!s)
            s = xi_scale(&delta, &delta, 8, 1, p);
        if (!s)
            s = bf_sub(&result->lower, &result->lower, &delta.upper, p.bits, BF_RNDD) &
                ~BF_ST_INEXACT;
        if (!s) {
            s = bf_set(&c->gamma_lower, &result->lower) | bf_set(&c->gamma_upper, &result->upper);
            if (!s)
                c->gamma_enclosure_precision = requested.bits;
        }
    }
    bf_delete(&threshold);
    for (unsigned i = 0; i < 9; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

static int entire_away_from_zero(xi *r, const xi *x, unsigned order, int sinc_mode,
                                 xi_precision p) {
    xi sine, cosine, exponential, coefficient, inverse_factorial, one;
    xi *v[] = {&sine, &cosine, &exponential, &coefficient, &inverse_factorial, &one};
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_integer(&inverse_factorial, 1) | xi_integer(&one, 1);
    if (!s)
        s = sinc_mode ? (xi_sin_cos(&sine, x, 0, p) | xi_sin_cos(&cosine, x, 1, p))
                      : xi_exp(&exponential, x, p);
    for (unsigned k = 0; k <= order && !s; ++k) {
        if (k)
            s = xi_scale(&inverse_factorial, &inverse_factorial, 1, k, p);
        if (!s)
            s = xi_mul(&coefficient, sinc_mode ? ((k & 1) ? &cosine : &sine) : &exponential,
                       &inverse_factorial, p);
        if (!s && sinc_mode && (k & 2))
            s = xi_neg(&coefficient, &coefficient);
        if (!s && !sinc_mode && !k)
            s = xi_sub(&coefficient, &coefficient, &one, p);
        if (!s && k)
            s = xi_sub(&coefficient, &coefficient, r + k - 1, p);
        if (!s)
            s = xi_div(r + k, &coefficient, x, p);
    }
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
int xi_entire_coefficients(xc_mp_context *context, xi *r, const xi *x, unsigned order, limb_t bits,
                           void *sinc_mode) {
    if (bits > 10000000)
        return XC_MP_NO_CONVERGENCE;
    xi_precision p = {context, bits};
    const bf_t *nearest = x->lower.sign ? &x->upper : &x->lower;
    if (!xi_zero_in(x) && nearest->expn > 0)
        return entire_away_from_zero(r, x, order, sinc_mode != NULL, p);
    xi term, majorant, radius, one, weighted, inverse_factorial, tail;
    xi *v[] = {&term, &majorant, &radius, &one, &weighted, &inverse_factorial, &tail};
    for (unsigned i = 0; i < 7; ++i)
        xc_mp_interval_init(context, v[i]);
    bf_t tolerance;
    bf_init(&context->bf, &tolerance);
    int s = xi_integer(&term, 1) | xi_integer(&majorant, 1) | xi_integer(&one, 1);
    s |= xi_magnitude(&radius.upper, x);
    s |= bf_set(&radius.lower, &radius.upper);
    s |= bf_set_ui(&tolerance, 1);
    s |= bf_mul_2exp(&tolerance, -(slimb_t)bits - 16, bits, BF_RNDD) & ~BF_ST_INEXACT;
    for (unsigned k = 0; k <= order && !s; ++k)
        s = xi_integer(r + k, 0);
    unsigned j = 0;
    int bounded = 0;
    for (; j < 4 * bits + 1024 && !s; ++j) {
        s = xi_integer(&inverse_factorial, 1);
        for (unsigned k = 0; k <= order && !s; ++k) {
            if (k)
                s = xi_scale(&inverse_factorial, &inverse_factorial, 1, k, p);
            if (!s && (!sinc_mode || !((j + k) & 1))) {
                s = xi_mul(&weighted, &term, &inverse_factorial, p);
                int sign = sinc_mode && ((j + k) & 2) ? -1 : 1;
                if (!s)
                    s = xi_scale(&weighted, &weighted, sign, j + k + 1, p);
                if (!s)
                    s = xi_add(r + k, r + k, &weighted, p);
            }
        }
        if (!s)
            s = xi_mul(&term, &term, x, p);
        if (!s)
            s = xi_scale(&term, &term, 1, j + 1, p);
        if (!s)
            s = xi_mul(&majorant, &majorant, &radius, p);
        if (!s)
            s = xi_scale(&majorant, &majorant, 1, j + 1, p);
        if (!s)
            s = xi_scale(&weighted, &radius, 2, j + 2, p);
        if (!s && bf_cmp(&weighted.upper, &one.lower) <= 0 &&
            bf_cmp(&majorant.upper, &tolerance) < 0) {
            bounded = 1;
            break;
        }
    }
    if (!s && !bounded)
        s = XC_MP_NO_CONVERGENCE;
    if (!s)
        s = xi_integer(&inverse_factorial, 1);
    for (unsigned k = 0; k <= order && !s; ++k) {
        if (k)
            s = xi_scale(&inverse_factorial, &inverse_factorial, 1, k, p);
        if (!s)
            s = xi_mul(&tail, &majorant, &inverse_factorial, p);
        /* Ratios of the omitted absolute terms are <=1/2. This bound also
         * covers sinc, whose omitted parity-selected terms are a subset. */
        if (!s)
            s = xi_scale(&tail, &tail, 2, j + k + 2, p);
        if (!s)
            s = bf_set(&tail.lower, &tail.upper);
        bf_neg(&tail.lower);
        if (!s)
            s = xi_add(r + k, r + k, &tail, p);
    }
    bf_delete(&tolerance);
    for (unsigned i = 0; i < 7; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

static int li_point(xi *r, const bf_t *x, xi_precision p) {
    xi input, logx, absolute, zero, integral, gamma;
    xi *v[] = {&input, &logx, &absolute, &zero, &integral, &gamma};
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_init(p.context, v[i]);
    int s = xi_point(&input, x) | xi_integer(&zero, 0);
    if (!s)
        s = xi_log(&logx, &input, p);
    if (!s && xi_zero_in(&logx))
        s = BF_ST_INVALID_OP;
    if (!s)
        s = logx.upper.sign ? xi_neg(&absolute, &logx) : xi_set(&absolute, &logx);
    if (!s)
        s = xi_log(&absolute, &absolute, p);
    xc_enclosure_work work;
    if (!s)
        s = xc_integrate_enclosed_bounds(p.context, &integral, xi_entire_coefficients, NULL, &zero,
                                         &logx, p.bits - 16, 4096, &work);
    if (!s)
        s = xi_gamma(&gamma, p);
    if (!s)
        s = xi_add(r, &integral, &gamma, p);
    if (!s)
        s = xi_add(r, r, &absolute, p);
    for (unsigned i = 0; i < 6; ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}
int xi_li(xi *r, const xi *x, xi_precision p) {
    xi left, right, one;
    xc_mp_interval_init(p.context, &left);
    xc_mp_interval_init(p.context, &right);
    xc_mp_interval_init(p.context, &one);
    int s = xi_integer(&one, 1);
    int decreasing = bf_cmp(&x->upper, &one.lower) < 0;
    if (!s && !decreasing && bf_cmp(&x->lower, &one.lower) <= 0)
        s = BF_ST_INVALID_OP;
    if (!s)
        s = li_point(&left, &x->lower, p);
    if (!s && bf_cmp(&x->lower, &x->upper) == 0)
        s = xi_set(&right, &left);
    else if (!s)
        s = li_point(&right, &x->upper, p);
    if (!s)
        s = bf_set(&r->lower, decreasing ? &right.lower : &left.lower) |
            bf_set(&r->upper, decreasing ? &left.upper : &right.upper);
    xc_mp_interval_clear(&left);
    xc_mp_interval_clear(&right);
    xc_mp_interval_clear(&one);
    return s;
}
