/* SPDX-License-Identifier: MIT
 * QUADPACK QAGP: integrate |x-a|^-1/4 |x-b|^-11/20 on [0,1],
 * with the supplied singularities a=1/7 and b=2/3.
 *
 * Split at a, (a+b)/2 and b. Orient each piece away from its singular
 * endpoint, x=s +/- h*t. The Jacobian h combines with the singular power:
 * h*(h*t)^-alpha = h^(1-alpha)*t^-alpha. Every transformed piece is on
 * [0,1], with its only singularity at zero. The general weighted-integral
 * API removes each rational power together with its Jacobian. The example
 * supplies the regular factors and weights, not a precomputed substitution.
 */
#include "xc_expression.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    char *end = NULL;
    unsigned long requested = argc == 2 ? strtoul(argv[1], &end, 10) : 0;
    if (!end || *end || requested < 32 || requested > 4096)
        return 2;
    limb_t bits = (limb_t)requested;
    const char *pieces[] = {
        "(1/7)^0.75*(11/21+x/7)^(-0.55)", "(11/42)^0.75*(11/21-11*x/42)^(-0.55)",
        "(11/42)^0.45*(11/21-11*x/42)^(-0.25)", "(1/3)^0.45*(11/21+x/3)^(-0.25)"};
    xc_mp_context context;
    xc_mp_init(&context);
    context.accuracy = XC_MP_BOTH;
    xc_mp_interval part, total;
    xc_mp_interval *values[] = {&part, &total};
    for (unsigned i = 0; i < 2; ++i)
        xc_mp_interval_init(&context, values[i]);
    int status = 0;
    xc_enclosure_work sum = {0};
    for (unsigned i = 0; i < 4 && !status; ++i) {
        xc_expression *expression = xc_expression_create(&context, pieces[i], NULL);
        xc_enclosure_work work = {0};
        status = expression
                     ? xc_expression_integrate_weighted_enclosed(&context, &part, expression,
                                                                 i < 2 ? -1 : -11, i < 2 ? 4 : 20,
                                                                 0, 1, bits + 4, 4096, &work)
                     : BF_ST_MEM_ERROR;
        if (!status)
            status = (bf_add(&total.lower, &total.lower, &part.lower, bits + 64, BF_RNDD) |
                      bf_add(&total.upper, &total.upper, &part.upper, bits + 64, BF_RNDU)) &
                     ~BF_ST_INEXACT;
        sum.panels += work.panels;
        sum.evaluations += work.evaluations;
        if (sum.working_bits < work.working_bits)
            sum.working_bits = work.working_bits;
        xc_expression_destroy(expression);
    }
    if (!status && !xc_enclosure_meets_accuracy(&context, &total, bits))
        status = XC_MP_NO_CONVERGENCE;
    unsigned digits = (unsigned)((bits + 64) * 30103 / 100000);
    char *lower = status ? NULL : xc_enclosure_decimal(&total.lower, digits, 0);
    char *upper = status ? NULL : xc_enclosure_decimal(&total.upper, digits, 1);
    if (!status && (!lower || !upper))
        status = BF_ST_MEM_ERROR;
    if (!status)
        printf("{\"lower\":\"%s\",\"upper\":\"%s\",\"guarantee\":\"enclosure\","
               "\"accuracy_goal\":\"both\",\"precision_bits\":%lu,\"working_bits\":%lu,"
               "\"panels\":%lu,\"function_evaluations\":%lu}\n",
               lower, upper, requested, (unsigned long)sum.working_bits, (unsigned long)sum.panels,
               (unsigned long)sum.evaluations);
    else
        fprintf(stderr, "Split integral failed: status=%d\n", status);
    bf_free(&context.bf, lower);
    bf_free(&context.bf, upper);
    for (unsigned i = 0; i < 2; ++i)
        xc_mp_interval_clear(values[i]);
    xc_mp_end(&context);
    return status ? 4 : 0;
}
