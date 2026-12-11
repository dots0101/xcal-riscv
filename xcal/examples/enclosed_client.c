/* SPDX-License-Identifier: MIT
 * A consumer of the installed package: no repository-private headers. */
#include <xc_expression.h>
#include <stdio.h>

int main(void) {
    xc_mp_context context;
    xc_mp_init(&context);
    xc_mp_interval a, b, result;
    xc_mp_interval_init(&context, &a);
    xc_mp_interval_init(&context, &b);
    xc_mp_interval_init(&context, &result);
    int status = xc_mp_interval_parse(&a, "0", 256) | xc_mp_interval_parse(&b, "1", 256);
    size_t error_offset;
    xc_expression *function = xc_expression_create(&context, "exp(-x*x)", &error_offset);
    xc_enclosure_work work;
    if (!function)
        status = BF_ST_INVALID_OP;
    if (!status)
        status = xc_integrate_enclosed_bounds(&context, &result, xc_expression_taylor, function, &a,
                                              &b, 128, 256, &work);
    char *lower = status ? NULL : xc_enclosure_decimal(&result.lower, 45, 0);
    char *upper = status ? NULL : xc_enclosure_decimal(&result.upper, 45, 1);
    if (lower && upper)
        printf("Gaussian integral: [%s, %s]\n", lower, upper);
    else
        status = BF_ST_INVALID_OP;
    bf_free(&context.bf, lower);
    bf_free(&context.bf, upper);
    xc_expression_destroy(function);
    xc_mp_interval_clear(&a);
    xc_mp_interval_clear(&b);
    xc_mp_interval_clear(&result);
    xc_mp_end(&context);
    return status ? 1 : 0;
}
