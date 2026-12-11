/* SPDX-License-Identifier: MIT */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
size_t xcal_heap_high_water(void);
#ifdef USE_FLINT
#include "mpfr.h"
#include "acb.h"
#include "arb.h"
#include "mag.h"
#include "acb_calc.h"
#include "public_flint_callbacks.h"
#else
#include "xc_expression.h"
#endif

typedef struct {
    int family, c, factor, count;
    const char *w, *expression[2], *a[2], *b[2];
#ifdef USE_FLINT
    acb_calc_func_t callback;
#endif
} problem;
#include "public_cases.h"

#ifdef USE_FLINT
typedef struct {
    const problem *problem;
    int piece;
    unsigned long evaluations;
    acb_t position, constant;
    slong constant_bits;
} integrand;
static int function(acb_ptr out, const acb_t x, void *argument, slong order, slong bits) {
    integrand *f = argument;
    const problem *p = f->problem;
    ++f->evaluations;
    if (p->callback)
        return p->callback(out, x, NULL, order, bits);
    if (order > 1)
        return 1;
    /* Both libraries retain expression constants across quadrature nodes and
     * repeated integrations. Rebuild only when a higher precision is needed. */
    if (bits > f->constant_bits) {
        if (p->family != 3 && p->family != 6)
            arb_set_str(acb_realref(f->position), p->w, bits);
        if (p->family == 1) {
            acb_const_pi(f->constant, bits);
            acb_mul(f->constant, f->constant, f->position, bits);
            acb_mul_2exp_si(f->constant, f->constant, 1);
        } else if (p->family == 2) {
            acb_one(f->constant);
            acb_div_ui(f->constant, f->constant, p->c * p->c, bits);
        }
        f->constant_bits = bits;
    }
    switch (p->family) {
    case 1:
        acb_mul_ui(out, x, p->c, bits);
        acb_add(out, out, f->constant, bits);
        acb_cos(out, out, bits);
        break;
    case 2:
        acb_sub(out, x, f->position, bits);
        acb_mul(out, out, out, bits);
        acb_add(out, out, f->constant, bits);
        acb_inv(out, out, bits);
        break;
    case 3:
        acb_mul_ui(out, x, p->c, bits);
        acb_add_ui(out, out, 1, bits);
        acb_mul(out, out, out, bits);
        acb_inv(out, out, bits);
        break;
    case 4:
        acb_sub(out, x, f->position, bits);
        acb_mul(out, out, out, bits);
        acb_mul_ui(out, out, p->c * p->c, bits);
        acb_neg(out, out);
        acb_exp(out, out, bits);
        break;
    case 5:
        acb_sub(out, x, f->position, bits);
        acb_mul_ui(out, out, p->c, bits);
        if (f->piece)
            acb_neg(out, out);
        acb_exp(out, out, bits);
        break;
    case 6:
        if (f->piece)
            acb_zero(out);
        else {
            acb_mul_ui(out, x, p->c, bits);
            acb_exp(out, out, bits);
        }
        break;
    }
    return 0;
}
static void endpoint(acb_t value, const char *text, slong bits) {
    if (!strcmp(text, "pi"))
        acb_const_pi(value, bits);
    else
        arb_set_str(acb_realref(value), text, bits);
}
#else
static int endpoint(xc_mp_interval *value, const char *text, limb_t bits) {
    if (!strcmp(text, "pi"))
        return (bf_const_pi(&value->lower, bits, BF_RNDD) |
                bf_const_pi(&value->upper, bits, BF_RNDU)) &
               ~BF_ST_INEXACT;
    return xc_mp_interval_parse(value, text, bits);
}
#endif

int main(int argc, char **argv) {
    if (argc < 4 || argc > 6)
        return 2;
    unsigned index = (unsigned)atoi(argv[1]), bits = (unsigned)atoi(argv[2]),
             repeats = (unsigned)atoi(argv[3]), guard = argc >= 5 ? (unsigned)atoi(argv[4]) : 16,
             goal = argc == 6 ? (unsigned)atoi(argv[5]) : 2;
    if (index >= sizeof(problems) / sizeof(*problems) || bits < 32 || bits > 4096 || repeats < 1 ||
        repeats > 16 || guard > 2048 || goal < 2 || goal > 2048)
        return 2;
    const problem *p = problems + index;
    unsigned digits = (unsigned)(((uint64_t)bits + 64) * 30103 / 100000);
    int status = 0;
    unsigned long evaluations = 0;
#ifdef USE_FLINT
    acb_t a[2], b[2], part, result;
    acb_init(part);
    acb_init(result);
    for (int k = 0; k < p->count; ++k) {
        acb_init(a[k]);
        acb_init(b[k]);
        endpoint(a[k], p->a[k], bits + guard);
        endpoint(b[k], p->b[k], bits + guard);
    }
    mag_t tolerance;
    mag_init(tolerance);
    mag_zero(tolerance);
    acb_calc_integrate_opt_t options;
    acb_calc_integrate_opt_init(options);
    options->use_heap = 1;
    integrand f = {.problem = p};
    acb_init(f.position);
    acb_init(f.constant);
    for (unsigned i = 0; i < repeats && !status; ++i) {
        acb_zero(result);
        for (int k = 0; k < p->count && !status; ++k) {
            if (!strcmp(p->expression[k], "0"))
                continue;
            f.piece = k;
            status = acb_calc_integrate(part, function, &f, a[k], b[k], bits + goal, tolerance,
                                        options, bits + guard);
            acb_add(result, result, part, bits + guard);
        }
        acb_mul_ui(result, result, p->factor, bits + guard);
    }
    if (status || !acb_is_finite(result) || !arb_contains_zero(acb_imagref(result))) {
        fprintf(stderr, "FLINT status=%d\n", status);
        return 4;
    }
    evaluations = f.evaluations;
    mpfr_t lower, upper;
    mpfr_init2(lower, bits + 96);
    mpfr_init2(upper, bits + 96);
    arb_get_interval_mpfr(lower, upper, acb_realref(result));
    printf("{\"lower\":\"");
    mpfr_out_str(stdout, 10, digits, lower, MPFR_RNDD);
    printf("\",\"upper\":\"");
    mpfr_out_str(stdout, 10, digits, upper, MPFR_RNDU);
    printf("\"");
    mpfr_clear(lower);
    mpfr_clear(upper);
    mag_clear(tolerance);
    for (int k = 0; k < p->count; ++k) {
        acb_clear(a[k]);
        acb_clear(b[k]);
    }
    acb_clear(part);
    acb_clear(result);
    acb_clear(f.position);
    acb_clear(f.constant);
    flint_cleanup();
#else
    (void)guard;
    (void)goal;
    xc_mp_context context;
    xc_mp_init(&context);
    context.accuracy = XC_MP_RELATIVE;
    xc_expression *expression[2];
    xc_mp_interval a[2], b[2], part, result;
    xc_mp_interval_init(&context, &part);
    xc_mp_interval_init(&context, &result);
    for (int k = 0; k < p->count; ++k) {
        expression[k] = xc_expression_create(&context, p->expression[k], NULL);
        if (!expression[k])
            return 4;
        xc_mp_interval_init(&context, a + k);
        xc_mp_interval_init(&context, b + k);
        status |= endpoint(a + k, p->a[k], bits + 128) | endpoint(b + k, p->b[k], bits + 128);
    }
    xc_enclosure_work work;
    for (unsigned i = 0; i < repeats && !status; ++i) {
        bf_set_zero(&result.lower, 0);
        bf_set_zero(&result.upper, 0);
        for (int k = 0; k < p->count && !status; ++k) {
            if (!strcmp(p->expression[k], "0"))
                continue;
            status = xc_expression_integrate_enclosed(&context, &part, expression[k], a + k, b + k,
                                                      bits + 8, 4096, &work);
            evaluations += (unsigned long)work.evaluations;
            status |= (bf_add(&result.lower, &result.lower, &part.lower, bits + 64, BF_RNDD) |
                       bf_add(&result.upper, &result.upper, &part.upper, bits + 64, BF_RNDU)) &
                      ~BF_ST_INEXACT;
        }
        status |= (bf_mul_ui(&result.lower, &result.lower, p->factor, bits + 64, BF_RNDD) |
                   bf_mul_ui(&result.upper, &result.upper, p->factor, bits + 64, BF_RNDU)) &
                  ~BF_ST_INEXACT;
    }
    if (status || !xc_enclosure_meets_accuracy(&context, &result, bits)) {
        fprintf(stderr, "XCAL status=%d\n", status);
        return 4;
    }
    char *lower = xc_enclosure_decimal(&result.lower, digits, 0),
         *upper = xc_enclosure_decimal(&result.upper, digits, 1);
    if (!lower || !upper)
        return 4;
    printf("{\"lower\":\"%s\",\"upper\":\"%s\"", lower, upper);
    bf_free(&context.bf, lower);
    bf_free(&context.bf, upper);
    for (int k = 0; k < p->count; ++k) {
        xc_expression_destroy(expression[k]);
        xc_mp_interval_clear(a + k);
        xc_mp_interval_clear(b + k);
    }
    xc_mp_interval_clear(&part);
    xc_mp_interval_clear(&result);
    xc_mp_end(&context);
#endif
    printf(",\"evaluations\":%lu,\"repeats\":%u,\"heap_high_water_bytes\":%lu}\n", evaluations,
           repeats, (unsigned long)xcal_heap_high_water());
    fflush(stdout);
    return 0;
}
