/* SPDX-License-Identifier: MIT
 * Explicit positive-series and geometric-tail bounds for removable functions
 * Euler's constant and the logarithmic integral.
 */
#include "xc_interval_internal.h"

int xi_xlog_power(xi *r, const xi *a, const xi *power, xi_precision p) {
    int n;
    if (bf_cmp(&power->lower, &power->upper) || bf_get_int32(&n, &power->lower, 0) || n < 1 ||
        n > 256)
        return BF_ST_INVALID_OP;
    bf_t integer;
    bf_init(&p.context->bf, &integer);
    int status = bf_set_si(&integer, n);
    int exact = !status && !bf_cmp(&integer, &power->lower);
    bf_delete(&integer);
    if (status)
        return status;
    if (!exact)
        return BF_ST_INVALID_OP;
    if (bf_is_zero(&a->lower) && bf_is_zero(&a->upper))
        return xi_integer(r, 0);
    xi logarithm;
    xc_mp_interval_init(p.context, &logarithm);
    int s = xi_log(&logarithm, a, p);
    if (!s)
        s = xi_pow_ui(&logarithm, &logarithm, (unsigned)n, p);
    if (!s)
        s = xi_mul(r, a, &logarithm, p);
    xc_mp_interval_clear(&logarithm);
    return s;
}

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

/* Ei(t)-gamma-log(|t|) = sum_(k>=1) t^k/(k*k!). For |t|<=1,
 * the ratio of consecutive absolute summands is at most 1/(k+1).
 * Twice the first omitted term therefore bounds the complete tail.
 * Integrating exprel numerically would repeatedly construct these same
 * Taylor coefficients at quadrature nodes. Integrate the series once. */
static int li_small_series(xi *r, const xi *t, xi_precision p) {
    xi term, weighted, sum, tail;
    xi *values[] = {&term, &weighted, &sum, &tail};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(p.context, values[i]);
    bf_t tolerance, magnitude;
    bf_init(&p.context->bf, &tolerance);
    bf_init(&p.context->bf, &magnitude);
    int s = xi_set(&term, t) | xi_integer(&sum, 0) | bf_set_ui(&tolerance, 1);
    s |= bf_mul_2exp(&tolerance, -(slimb_t)p.bits - 8, BF_PREC_INF, BF_RNDN);
    int bounded = 0;
    for (limb_t k = 1; k < p.bits + 64 && !s; ++k) {
        s = xi_scale(&weighted, &term, 1, k, p);
        if (!s)
            s = xi_add(&sum, &sum, &weighted, p);
        if (!s)
            s = xi_mul(&term, &term, t, p);
        if (!s)
            s = xi_scale(&term, &term, 1, k + 1, p);
        if (!s)
            s = xi_scale(&tail, &term, 2, k + 1, p);
        if (!s)
            s = xi_magnitude(&magnitude, &tail);
        if (!s && bf_cmp(&magnitude, &tolerance) <= 0) {
            s = bf_set(&tail.upper, &magnitude) | bf_set(&tail.lower, &magnitude);
            bf_neg(&tail.lower);
            if (!s)
                s = xi_add(r, &sum, &tail, p);
            bounded = 1;
            break;
        }
    }
    if (!s && !bounded)
        s = XC_MP_NO_CONVERGENCE;
    bf_delete(&tolerance);
    bf_delete(&magnitude);
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(values[i]);
    return s;
}

/* For x>=0, erf(x)=2*x*exp(-x*x)/sqrt(pi) * sum t_k, with
 * t_0=1 and t_(k+1)/t_k=2*x*x/(2*k+3). All terms are positive.
 * Once k>=2*x*x, the remaining geometric tail is <=t_k.
 * For x*x>=p+32, erfc(x)<exp(-x*x)/(sqrt(pi)*x)<2^(-p-32).
 * The latter bound avoids constructing enormous exponentials. */
static int erf_point(xi *r, const bf_t *x, xi_precision p) {
    if (bf_is_zero(x))
        return xi_integer(r, 0);
    xi value, square, factor, term, sum, tail, threshold;
    xi *values[] = {&value, &square, &factor, &term, &sum, &tail, &threshold};
    for (unsigned i = 0; i < 7; ++i)
        xc_mp_interval_init(p.context, values[i]);
    int s = xi_point(&value, x);
    value.lower.sign = value.upper.sign = 0;
    if (!s)
        s = xi_mul(&square, &value, &value, p);
    if (!s)
        s = xi_integer(&threshold, (int64_t)p.bits + 32);
    if (!s && bf_cmp(&square.lower, &threshold.upper) >= 0) {
        s = xi_integer(r, 1) | xi_integer(&tail, 1);
        s |= bf_mul_2exp(&tail.upper, -(slimb_t)p.bits - 32, BF_PREC_INF, BF_RNDN);
        if (!s)
            s = bf_sub(&r->lower, &r->lower, &tail.upper, p.bits, BF_RNDD) & ~BF_ST_INEXACT;
        goto finished;
    }
    if (!s)
        s = xi_neg(&tail, &square);
    if (!s)
        s = xi_exp(&factor, &tail, p);
    if (!s)
        s = (bf_const_pi(&tail.lower, p.bits, BF_RNDD) |
             bf_const_pi(&tail.upper, p.bits, BF_RNDU)) &
            ~BF_ST_INEXACT;
    if (!s)
        s = xi_sqrt(&tail, &tail, p);
    if (!s)
        s = xi_div(&factor, &factor, &tail, p);
    if (!s)
        s = xi_mul(&factor, &factor, &value, p);
    if (!s)
        s = xi_scale(&factor, &factor, 2, 1, p);
    if (!s)
        s = xi_integer(&term, 1) | xi_integer(&sum, 1) | xi_integer(&threshold, 1);
    s |= bf_mul_2exp(&threshold.upper, -(slimb_t)p.bits - 8, BF_PREC_INF, BF_RNDN);
    int bounded = 0;
    for (limb_t k = 1; k < 8 * (p.bits + 32) + 256 && !s; ++k) {
        s = xi_mul(&term, &term, &square, p);
        if (!s)
            s = xi_scale(&term, &term, 2, 2 * k + 1, p);
        if (!s)
            s = xi_add(&sum, &sum, &term, p);
        if (!s)
            s = xi_integer(&tail, (int64_t)k);
        if (!s)
            s = bf_mul_2exp(&tail.lower, -1, BF_PREC_INF, BF_RNDN);
        if (!s && bf_cmp(&square.upper, &tail.lower) <= 0) {
            s = xi_mul(&tail, &term, &factor, p);
            if (!s && bf_cmp(&tail.upper, &threshold.upper) <= 0) {
                s = xi_mul(r, &sum, &factor, p);
                if (!s)
                    s = bf_add(&r->upper, &r->upper, &tail.upper, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
                bounded = 1;
                break;
            }
        }
    }
    if (!s && !bounded)
        s = XC_MP_NO_CONVERGENCE;
finished:
    if (!s && x->sign)
        s = xi_neg(r, r);
    for (unsigned i = 0; i < 7; ++i)
        xc_mp_interval_clear(values[i]);
    return s;
}

int xi_erf(xi *r, const xi *x, xi_precision p) {
    xi left, right;
    xc_mp_interval_init(p.context, &left);
    xc_mp_interval_init(p.context, &right);
    int s = erf_point(&left, &x->lower, p);
    if (!s)
        s = bf_cmp(&x->lower, &x->upper) ? erf_point(&right, &x->upper, p) : xi_set(&right, &left);
    if (!s)
        s = bf_set(&r->lower, &left.lower) | bf_set(&r->upper, &right.upper);
    xc_mp_interval_clear(&left);
    xc_mp_interval_clear(&right);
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
    int small = !s && absolute.upper.expn <= 1;
    if (small) {
        /* expn==1 includes [1,2); compare exactly with one. */
        s = xi_integer(&integral, 1);
        small = !s && bf_cmp(&absolute.upper, &integral.lower) <= 0;
    }
    if (!s)
        s = xi_log(&absolute, &absolute, p);
    xc_enclosure_work work;
    if (!s) {
        if (small)
            s = li_small_series(&integral, &logx, p);
        else
            s = xc_integrate_enclosed_bounds(p.context, &integral, xi_entire_coefficients, NULL,
                                             &zero, &logx, p.bits - 16, 4096, &work);
    }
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
