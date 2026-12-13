/* SPDX-License-Identifier: MIT
 * Sum integrals over caller-supplied pieces, entirely on the target.
 * Usage: piecewise-integral BITS EXPR A B [EXPR A B ...]
 * Endpoints are constant expressions, so pi and rational split points retain
 * their enclosures instead of passing through binary64 or rounded decimals.
 */
#include "xc_expression.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>

static int endpoint(xc_mp_context *context, xc_mp_interval *result, const char *text, limb_t bits) {
    xc_expression *expression = xc_expression_create(context, text, NULL);
    if (!expression)
        return BF_ST_INVALID_OP;
    xc_mp_interval zero;
    xc_mp_interval_init(context, &zero);
    xc_enclosure_work work = {0};
    int status = xc_evaluate_enclosed(context, result, xc_expression_taylor, expression, &zero, 0,
                                      bits, &work);
    xc_mp_interval_clear(&zero);
    xc_expression_destroy(expression);
    return status;
}

int main(int argc, char **argv) {
    if (argc < 5 || (argc - 2) % 3)
        return 2;
    char *end;
    errno = 0;
    unsigned long requested = strtoul(argv[1], &end, 10);
    if (errno || end == argv[1] || *end || requested < 32 || requested > 1000000)
        return 2;
    limb_t bits = (limb_t)requested;
    xc_mp_context context;
    xc_mp_init(&context);
    context.accuracy = XC_MP_BOTH;
    xc_mp_interval part, total, a, b;
    xc_mp_interval *values[] = {&part, &total, &a, &b};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(&context, values[i]);
    int status = 0;
    xc_enclosure_work sum = {0};
    /* Re-evaluate pieces only if cancellation requires extra precision in
     * their sum. The check is on the final full width, not on each piece. */
    for (unsigned attempt = 0; attempt < 4; ++attempt) {
        limb_t solve_bits = bits + 16 + 64 * attempt;
        bf_set_zero(&total.lower, 0);
        bf_set_zero(&total.upper, 0);
        for (int i = 2; i < argc && !status; i += 3) {
            xc_expression *expression = xc_expression_create(&context, argv[i], NULL);
            xc_enclosure_work work = {0};
            status = expression ? endpoint(&context, &a, argv[i + 1], solve_bits + 128)
                                : BF_ST_INVALID_OP;
            if (!status)
                status = endpoint(&context, &b, argv[i + 2], solve_bits + 128);
            if (!status)
                status = xc_expression_integrate_enclosed(&context, &part, expression, &a, &b,
                                                          solve_bits, 4096, &work);
            if (!status)
                status =
                    (bf_add(&total.lower, &total.lower, &part.lower, solve_bits + 64, BF_RNDD) |
                     bf_add(&total.upper, &total.upper, &part.upper, solve_bits + 64, BF_RNDU)) &
                    ~BF_ST_INEXACT;
            sum.panels += work.panels;
            sum.evaluations += work.evaluations;
            if (sum.working_bits < work.working_bits)
                sum.working_bits = work.working_bits;
            xc_expression_destroy(expression);
        }
        if (status || xc_enclosure_meets_accuracy(&context, &total, bits))
            break;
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
        fprintf(stderr, "Piecewise integral failed: status=%d\n", status);
    bf_free(&context.bf, lower);
    bf_free(&context.bf, upper);
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(values[i]);
    xc_mp_end(&context);
    return status ? 4 : 0;
}
