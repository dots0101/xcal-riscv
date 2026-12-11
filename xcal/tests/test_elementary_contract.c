/* SPDX-License-Identifier: MIT */
#include "xc_interval_internal.h"
#include <stdio.h>

/* Compare reduced-series enclosures with the independent upstream algorithm,
 * including interval widths and values next to powers of two. */
int main(void) {
    xc_mp_context context;
    xc_mp_init(&context);
    xi input, result;
    xc_mp_interval_init(&context, &input);
    xc_mp_interval_init(&context, &result);
    bf_t lower, upper, width;
    bf_init(&context.bf, &lower);
    bf_init(&context.bf, &upper);
    bf_init(&context.bf, &width);
    const limb_t precisions[] = {32, 64, 128, 256, 512, 1024, 1536};
    uint32_t state = 0x734629a1;
    unsigned checks = 0;
    for (unsigned p = 0; p < sizeof(precisions) / sizeof(*precisions); ++p) {
        limb_t bits = precisions[p];
        xi_precision arithmetic = {&context, bits};
        for (unsigned i = 0; i < 200; ++i) {
            state ^= state << 13;
            state ^= state >> 17;
            state ^= state << 5;
            int exponent = (int)(i % 31) * 37 - 555;
            int s = bf_set_ui(&input.lower, i < 32 ? 32 + i : (state | 1u));
            s |= bf_mul_2exp(&input.lower, exponent - 32, BF_PREC_INF, BF_RNDN);
            s |= bf_set_ui(&width, 1);
            s |= bf_mul_2exp(&width, input.lower.expn - (i % 3 ? (slimb_t)bits : 3), BF_PREC_INF,
                             BF_RNDN);
            s |= bf_add(&input.upper, &input.lower, &width, BF_PREC_INF, BF_RNDN);
            s |= xi_log(&result, &input, arithmetic);
            s |= bf_log(&lower, &input.lower, bits + 128, BF_RNDD);
            s |= bf_log(&upper, &input.upper, bits + 128, BF_RNDU);
            if ((s & ~BF_ST_INEXACT) || !xi_valid(&result) || bf_cmp(&result.lower, &lower) > 0 ||
                bf_cmp(&result.upper, &upper) < 0) {
                fprintf(stderr, "LOG_ENCLOSURE_FAIL bits=%u case=%u status=%d\n", (unsigned)bits, i,
                        s);
                return 1;
            }
            ++checks;
            s = bf_set_si(&input.lower, (int64_t)state - INT64_C(2147483648));
            s |= bf_mul_2exp(&input.lower, -27, BF_PREC_INF, BF_RNDN);
            s |= bf_set_ui(&width, 1);
            s |= bf_mul_2exp(&width, i % 3 ? -(slimb_t)bits + 4 : 0, BF_PREC_INF, BF_RNDN);
            s |= bf_add(&input.upper, &input.lower, &width, BF_PREC_INF, BF_RNDN);
            for (unsigned operation = 0; operation < 3; ++operation) {
                int (*oracle)(bf_t *, const bf_t *, limb_t, bf_flags_t) = operation == 0   ? bf_exp
                                                                          : operation == 1 ? bf_sin
                                                                                           : bf_cos;
                s |= operation == 0 ? xi_exp(&result, &input, arithmetic)
                                    : xi_sin_cos(&result, &input, operation == 2, arithmetic);
                const bf_t *endpoints[] = {&input.lower, &input.upper};
                for (unsigned endpoint = 0; endpoint < 2; ++endpoint) {
                    s |= oracle(&lower, endpoints[endpoint], bits + 128, BF_RNDD);
                    s |= oracle(&upper, endpoints[endpoint], bits + 128, BF_RNDU);
                    if ((s & ~BF_ST_INEXACT) || !xi_valid(&result) ||
                        bf_cmp(&result.lower, &lower) > 0 || bf_cmp(&result.upper, &upper) < 0) {
                        fprintf(stderr,
                                "ELEMENTARY_ENCLOSURE_FAIL bits=%u case=%u op=%u status=%d\n",
                                (unsigned)bits, i, operation, s);
                        return 1;
                    }
                }
                ++checks;
            }
        }
    }
    bf_delete(&lower);
    bf_delete(&upper);
    bf_delete(&width);
    xc_mp_interval_clear(&input);
    xc_mp_interval_clear(&result);
    xc_mp_end(&context);
    printf("ELEMENTARY_CONTRACT_PASS %u\n", checks);
    return 0;
}
