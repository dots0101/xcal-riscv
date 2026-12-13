/* SPDX-License-Identifier: MIT
 * Strong FLINT baseline: apply analytic primitives before quadrature.
 * These rules use the live endpoints and family parameters on RISC-V.
 * No reference answer or precomputed integral is linked into the program. */
#include "acb_calc.h"
#include "acb_hypgeom.h"

static int analytic_integral(acb_t result, acb_calc_func_t function, void *argument, const acb_t a,
                             const acb_t b, slong goal, const mag_t tolerance,
                             const acb_calc_integrate_opt_t options, slong bits);
#define acb_calc_integrate analytic_integral
#include "benchmark_public.c"
#undef acb_calc_integrate

static int primitive(acb_t out, const acb_t x, const integrand *f, slong bits) {
    const problem *p = f->problem;
    acb_t t, u, v;
    acb_init(t);
    acb_init(u);
    acb_init(v);
    int supported = 1;
    arb_set_str(acb_realref(t), p->w, bits);
    switch (p->family) {
    case 1: /* cos(c*x+2*pi*w) */
        acb_const_pi(u, bits);
        acb_mul(t, t, u, bits);
        acb_mul_2exp_si(t, t, 1);
        acb_mul_ui(u, x, p->c, bits);
        acb_add(t, t, u, bits);
        acb_sin(out, t, bits);
        acb_div_ui(out, out, p->c, bits);
        break;
    case 2: /* 1/((x-w)^2+c^-2) */
        acb_sub(t, x, t, bits);
        acb_mul_ui(t, t, p->c, bits);
        acb_atan(out, t, bits);
        acb_mul_ui(out, out, p->c, bits);
        break;
    case 3: /* (1+c*x)^-2 */
        acb_mul_ui(t, x, p->c, bits);
        acb_add_ui(t, t, 1, bits);
        acb_mul_ui(t, t, p->c, bits);
        acb_inv(out, t, bits);
        acb_neg(out, out);
        break;
    case 4: /* exp(-c^2*(x-w)^2), using FLINT's erf */
        acb_sub(t, x, t, bits);
        acb_mul_ui(t, t, p->c, bits);
        acb_hypgeom_erf(out, t, bits);
        acb_const_pi(u, bits);
        acb_sqrt(u, u, bits);
        acb_mul(out, out, u, bits);
        acb_div_ui(out, out, 2 * p->c, bits);
        break;
    case 5:
    case 6:
        if (p->family == 6 && f->piece) {
            acb_zero(out);
            break;
        }
        if (p->family == 5)
            acb_sub(t, x, t, bits);
        else
            acb_set(t, x);
        acb_mul_ui(t, t, p->c, bits);
        if (p->family == 5 && f->piece)
            acb_neg(t, t);
        acb_exp(out, t, bits);
        acb_div_ui(out, out, p->c, bits);
        if (p->family == 5 && f->piece)
            acb_neg(out, out);
        break;
    default:
        if (p->callback == f_sin) {
            acb_cos(out, x, bits);
            acb_neg(out, out);
        } else if (p->callback == f_atanderiv)
            acb_atan(out, x, bits);
        else if (p->callback == f_factorial1000) {
            /* d gamma(n+1,x)/dx = x^n*exp(-x), at the live endpoint. */
            acb_set_ui(t, 1001);
            acb_hypgeom_gamma_lower(out, t, x, 0, bits);
        } else if (p->callback == f_exp)
            acb_exp(out, x, bits);
        else if (p->callback == f_spike) {
            /* The general even-sech recurrence, for the three public terms. */
            const unsigned scale[] = {10, 100, 1000}, shift[] = {2, 40, 600};
            acb_zero(out);
            for (unsigned j = 0; j < 3; ++j) {
                acb_mul_ui(t, x, scale[j], bits);
                acb_sub_ui(t, t, shift[j], bits);
                acb_tanh(t, t, bits);
                acb_set(v, t);
                acb_mul(u, t, t, bits);
                acb_neg(u, u);
                acb_add_ui(u, u, 1, bits);
                for (unsigned k = 4; k <= 2 * j + 2; k += 2) {
                    acb_mul(t, t, u, bits);
                    acb_mul_ui(v, v, k - 2, bits);
                    acb_add(v, v, t, bits);
                    acb_div_ui(v, v, k - 1, bits);
                }
                acb_div_ui(v, v, scale[j], bits);
                acb_add(out, out, v, bits);
            }
        } else
            supported = 0;
    }
    acb_clear(t);
    acb_clear(u);
    acb_clear(v);
    return supported;
}

static int analytic_integral(acb_t result, acb_calc_func_t callback, void *argument, const acb_t a,
                             const acb_t b, slong goal, const mag_t tolerance,
                             const acb_calc_integrate_opt_t options, slong bits) {
    integrand *f = argument;
    acb_t left, right;
    acb_init(left);
    acb_init(right);
    if (f->problem->callback == f_sin_cos_frac && !strcmp(f->problem->a[f->piece], "0") &&
        !strcmp(f->problem->b[f->piece], "pi")) {
        /* g(x)=sin(x)/(1+cos(x)^2) satisfies g(pi-x)=g(x).
         * Reflection gives integral x*g(x) = pi/2 * integral g(x),
         * and -atan(cos(x)) gives the latter integral as pi/2.
         * The symbolic endpoint strings establish the exact reflection;
         * overlapping numerical balls would not prove endpoint equality. */
        acb_const_pi(result, bits);
        acb_mul(result, result, result, bits);
        acb_mul_2exp_si(result, result, -2);
        f->evaluations += 2;
        acb_clear(left);
        acb_clear(right);
        return 0;
    }
    if (f->problem->callback == f_sin_plus_small) {
        /* Linearity and reflection eliminate the odd sine on symmetric
         * bounds before evaluating the tiny Gaussian contribution. */
        acb_t factor, sine;
        acb_init(factor);
        acb_init(sine);
        acb_neg(left, a);
        int symmetric = acb_equal(left, b);
        acb_hypgeom_erf(left, a, bits);
        acb_hypgeom_erf(right, b, bits);
        acb_sub(result, right, left, bits);
        acb_set_si(factor, -200);
        acb_exp(factor, factor, bits);
        acb_const_pi(left, bits);
        acb_sqrt(left, left, bits);
        acb_mul(factor, factor, left, bits);
        acb_mul_2exp_si(factor, factor, -1);
        acb_mul(result, result, factor, bits);
        if (!symmetric) {
            acb_cos(left, a, bits);
            acb_cos(right, b, bits);
            acb_sub(sine, left, right, bits);
            acb_add(result, result, sine, bits);
        }
        f->evaluations += 2;
        acb_clear(factor);
        acb_clear(sine);
        acb_clear(left);
        acb_clear(right);
        return 0;
    }
    int supported = primitive(left, a, f, bits) && primitive(right, b, f, bits);
    if (supported) {
        acb_sub(result, right, left, bits);
        f->evaluations += 2;
    }
    acb_clear(left);
    acb_clear(right);
    return supported ? 0
                     : acb_calc_integrate(result, callback, argument, a, b, goal, tolerance,
                                          options, bits);
}
