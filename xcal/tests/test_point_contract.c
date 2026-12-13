/* SPDX-License-Identifier: MIT
 * Compare narrow point enclosures with higher-precision directed Taylor
 * evaluations at both endpoints and the midpoint of each input interval.
 */
#include "xc_expression.h"
#include <stdio.h>

static int failures;
#define CHECK(condition)                                                                           \
    do {                                                                                           \
        if (!(condition)) {                                                                        \
            fprintf(stderr, "point contract failure at line %d: %s\n", __LINE__, #condition);      \
            ++failures;                                                                            \
        }                                                                                          \
    } while (0)

int main(void) {
    static const char *expressions[] = {"x*x+x/3-0.1",
                                        "(x+0.1)/(1+x*x)",
                                        "sin(x)+cos(x)",
                                        "exp(x)",
                                        "log(1+x*x)",
                                        "sqrt(1+x*x)",
                                        "(x+1)^5-(x-1)^5",
                                        "(x*x+1)^(-1.5)",
                                        "sinh(x)/(1+cosh(x))",
                                        "1e-100+x-x",
                                        "(1+x*x)^3.25",
                                        "expm1(x)",
                                        "x^2",
                                        "x^3",
                                        "(1+x*x)^0.5",
                                        "(1+x*x)^(-2)",
                                        "(1+x*x)^0",
                                        "(1+x*x)^1",
                                        "atan(x)",
                                        "atan(1000*x)",
                                        "atan(x/1000)",
                                        "tanh(x)",
                                        "sech(x)",
                                        "tanh(x/1000000)",
                                        "sech(1000*x)"};
    const limb_t precisions[] = {64, 128, 512};
    xc_mp_context context;
    xc_mp_init(&context);
    xc_mp_interval input, result, point, reference[2];
    xc_mp_interval_init(&context, &input);
    xc_mp_interval_init(&context, &result);
    xc_mp_interval_init(&context, &point);
    xc_mp_interval_init(&context, reference);
    xc_mp_interval_init(&context, reference + 1);
    bf_t center, radius;
    bf_init(&context.bf, &center);
    bf_init(&context.bf, &radius);
    unsigned checks = 0;
    for (unsigned f = 0; f < sizeof(expressions) / sizeof(*expressions); ++f) {
        xc_expression *expression = xc_expression_create(&context, expressions[f], NULL);
        CHECK(expression != NULL);
        for (unsigned p = 0; p < sizeof(precisions) / sizeof(*precisions); ++p) {
            limb_t bits = precisions[p];
            for (unsigned k = 0; k < 64; ++k) {
                int numerator = (int)((k * 317u) % 1025u) - 512;
                CHECK(!bf_set_si(&center, numerator));
                CHECK(!bf_mul_2exp(&center, -7, BF_PREC_INF, BF_RNDN));
                CHECK(!bf_set_ui(&radius, k % 4 ? 1 : 0));
                CHECK(!bf_mul_2exp(&radius, -(slimb_t)bits + 8, BF_PREC_INF, BF_RNDN));
                CHECK(!bf_sub(&input.lower, &center, &radius, BF_PREC_INF, BF_RNDN));
                CHECK(!bf_add(&input.upper, &center, &radius, BF_PREC_INF, BF_RNDN));
                CHECK(!xc_expression_taylor(&context, &result, &input, 0, bits, expression));
                const bf_t *samples[] = {&input.lower, &center, &input.upper};
                for (unsigned sample = 0; sample < 3; ++sample) {
                    CHECK(!bf_set(&point.lower, samples[sample]));
                    CHECK(!bf_set(&point.upper, samples[sample]));
                    CHECK(!xc_expression_taylor(&context, reference, &point, 1, bits + 192,
                                                expression));
                    CHECK(bf_cmp(&result.lower, &reference[0].lower) <= 0);
                    CHECK(bf_cmp(&result.upper, &reference[0].upper) >= 0);
                    ++checks;
                }
            }
        }
        xc_expression_destroy(expression);
    }
    bf_delete(&center);
    bf_delete(&radius);
    xc_mp_interval_clear(&input);
    xc_mp_interval_clear(&result);
    xc_mp_interval_clear(&point);
    xc_mp_interval_clear(reference);
    xc_mp_interval_clear(reference + 1);
    xc_mp_end(&context);
    if (!failures)
        printf("POINT_CONTRACT_PASS %u directed references\n", checks);
    return failures ? 1 : 0;
}
