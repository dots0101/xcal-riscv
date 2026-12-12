#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
size_t xcal_heap_high_water(void);
#ifdef USE_FLINT
#include "mpfr.h"
#include "acb.h"
#include "arb.h"
#include "mag.h"
#include "acb_calc.h"
#else
#include "xc_expression.h"
#endif

static const char *expressions[] = {"exp(-x*x)",
                                    "log(x)",
                                    "1/(1+x*x)",
                                    "sin(x*x)",
                                    "1/(1+25*x*x)",
                                    "exp(sin(x))*log(1+x*x)",
                                    "sin(10*x)/sqrt(x*(1-x))",
                                    "pi*sin(5*(1-cos(pi*x)))"};
static const char *left[] = {"0", "0.5", "0", "0", "-1", "0", "0", "0"};
static const char *right[] = {"1", "2", "1", "3", "1", "1", "1", "1"};
#ifdef USE_FLINT
typedef struct {
    int which;
    unsigned long calls;
    acb_t constant;
    slong constant_precision;
} integrand;
static int function(acb_ptr out, const acb_t x, void *argument, slong order, slong precision) {
    integrand *f = argument;
    ++f->calls;
    if (order > 1)
        return 1;
    acb_t temporary;
    acb_init(temporary);
    switch (f->which) {
    case 0:
        acb_mul(out, x, x, precision);
        acb_neg(out, out);
        acb_exp(out, out, precision);
        break;
    case 1:
        acb_log_analytic(out, x, order != 0, precision);
        break;
    case 2:
    case 4:
        acb_mul(out, x, x, precision);
        if (f->which == 4)
            acb_mul_ui(out, out, 25, precision);
        acb_add_ui(out, out, 1, precision);
        acb_inv(out, out, precision);
        break;
    case 3:
        acb_mul(out, x, x, precision);
        acb_sin(out, out, precision);
        break;
    case 5:
        acb_sin(out, x, precision);
        acb_exp(out, out, precision);
        acb_mul(temporary, x, x, precision);
        acb_add_ui(temporary, temporary, 1, precision);
        acb_log_analytic(temporary, temporary, order != 0, precision);
        acb_mul(out, out, temporary, precision);
        break;
    case 6:
        /* QAWS: split at 1/2 and set x=u^2/2 or 1-u^2/2.
         * Combine the two regularized halves in one callback; FLINT gets
         * the same endpoint information as Xcal's structural recognizer. */
        if (f->constant_precision < precision) {
            acb_set_ui(f->constant, 2);
            acb_sqrt(f->constant, f->constant, precision);
            f->constant_precision = precision;
        }
        acb_mul(temporary, x, x, precision);
        acb_mul_2exp_si(temporary, temporary, -1);
        acb_mul_ui(out, temporary, 10, precision);
        acb_sin(out, out, precision);
        acb_neg(temporary, temporary);
        acb_add_ui(temporary, temporary, 1, precision);
        {
            acb_t other, factor;
            acb_init(other);
            acb_init(factor);
            acb_mul_ui(other, temporary, 10, precision);
            acb_sin(other, other, precision);
            acb_add(out, out, other, precision);
            acb_sqrt_analytic(temporary, temporary, order != 0, precision);
            acb_div(factor, f->constant, temporary, precision);
            acb_mul(out, out, factor, precision);
            acb_clear(other);
            acb_clear(factor);
        }
        break;
    case 7:
        /* The Chebyshev substitution x=(1-cos(pi*u))/2 removes both
         * square-root endpoint weights for any regular factor g(x). */
        if (f->constant_precision < precision) {
            acb_const_pi(f->constant, precision);
            f->constant_precision = precision;
        }
        acb_mul(out, f->constant, x, precision);
        acb_cos(out, out, precision);
        acb_neg(out, out);
        acb_add_ui(out, out, 1, precision);
        acb_mul_ui(out, out, 5, precision);
        acb_sin(out, out, precision);
        acb_mul(out, out, f->constant, precision);
        break;
    }
    acb_clear(temporary);
    return 0;
}
#endif
int main(int argc, char **argv) {
#ifdef USE_FLINT
    if (argc != 4 && argc != 5)
        return 2;
    unsigned work_guard = argc == 5 ? (unsigned)atoi(argv[4]) : 16;
    if (work_guard > 512)
        return 2;
#else
    if (argc != 4)
        return 2;
#endif
    int which = atoi(argv[1]), bits = atoi(argv[2]), repeats = atoi(argv[3]);
    if (which < 0 || which >= (int)(sizeof(expressions) / sizeof(*expressions)) || bits < 32 ||
        bits > 4096 || repeats < 1 || repeats > 16)
        return 2;
    unsigned digits = (unsigned)(((uint64_t)bits + 64) * 30103 / 100000);
#ifdef USE_FLINT
    (void)expressions;
    acb_t a, b, result;
    acb_init(a);
    acb_init(b);
    acb_init(result);
    arb_set_str(acb_realref(a), left[which], bits + work_guard);
    arb_set_str(acb_realref(b), right[which], bits + work_guard);
    mag_t tolerance;
    mag_init(tolerance);
    mag_set_ui_2exp_si(tolerance, 1, -bits - 2);
    acb_calc_integrate_opt_t options;
    acb_calc_integrate_opt_init(options);
    options->use_heap = 1;
    integrand f = {.which = which};
    acb_init(f.constant);
    int status = 0;
    for (int i = 0; i < repeats && !status; ++i)
        status = acb_calc_integrate(result, function, &f, a, b, bits + 2, tolerance, options,
                                    bits + work_guard);
    if (status || !acb_is_finite(result) || !arb_contains_zero(acb_imagref(result))) {
        fprintf(stderr, "FLINT status=%d\n", status);
        return 4;
    }
    mpfr_t lower, upper;
    mpfr_init2(lower, bits + 96);
    mpfr_init2(upper, bits + 96);
    arb_get_interval_mpfr(lower, upper, acb_realref(result));
    printf("{\"lower\":\"");
    mpfr_out_str(stdout, 10, digits, lower, MPFR_RNDD);
    printf("\",\"upper\":\"");
    mpfr_out_str(stdout, 10, digits, upper, MPFR_RNDU);
    printf("\",\"evaluations\":%lu,\"repeats\":%d,\"heap_high_water_bytes\":%lu}\n", f.calls,
           repeats, (unsigned long)xcal_heap_high_water());
    mpfr_clear(lower);
    mpfr_clear(upper);
    mag_clear(tolerance);
    acb_clear(a);
    acb_clear(b);
    acb_clear(result);
    acb_clear(f.constant);
    flint_cleanup();
#else
    xc_mp_context context;
    xc_mp_init(&context);
    context.accuracy = XC_MP_BOTH;
    xc_expression *expression = xc_expression_create(&context, expressions[which], NULL);
    if (!expression)
        return 4;
    xc_mp_interval a, b, result;
    xc_mp_interval_init(&context, &a);
    xc_mp_interval_init(&context, &b);
    xc_mp_interval_init(&context, &result);
    int status = xc_mp_interval_parse(&a, left[which], bits + 128) |
                 xc_mp_interval_parse(&b, right[which], bits + 128);
    xc_enclosure_work work;
    unsigned long calls = 0;
    for (int i = 0; i < repeats && !status; ++i) {
        status = xc_expression_integrate_enclosed(&context, &result, expression, &a, &b, bits, 4096,
                                                  &work);
        calls += (unsigned long)work.evaluations;
    }
    if (status) {
        fprintf(stderr, "XCAL status=%d\n", status);
        return 4;
    }
    char *lower = xc_enclosure_decimal(&result.lower, digits, 0),
         *upper = xc_enclosure_decimal(&result.upper, digits, 1);
    if (!lower || !upper)
        return 4;
    printf("{\"lower\":\"%s\",\"upper\":\"%s\",\"evaluations\":%lu,\"repeats\":%d,\"heap_high_"
           "water_bytes\":%lu}\n",
           lower, upper, calls, repeats, (unsigned long)xcal_heap_high_water());
    bf_free(&context.bf, lower);
    bf_free(&context.bf, upper);
    xc_mp_interval_clear(&a);
    xc_mp_interval_clear(&b);
    xc_mp_interval_clear(&result);
    xc_expression_destroy(expression);
    xc_mp_end(&context);
#endif
    fflush(stdout);
    return 0;
}
