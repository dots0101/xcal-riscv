/* SPDX-License-Identifier: MIT */
#include "xc_interval_internal.h"
#include "xc_limb_square.h"
#include "xc_expression_internal.h"
#include <stdio.h>
#include <string.h>

static int arithmetic_contracts(xc_mp_context *context) {
    /* The square is checked against an independent schoolbook product, with
     * worst-case carries, sparse words and deterministic random limbs. */
    uint32_t a[128], actual[256], expected[256], state = 0x712398ab;
    for (unsigned n = 1; n <= 128; ++n)
        for (unsigned pattern = 0; pattern < 8; ++pattern) {
            for (unsigned i = 0; i < n; ++i) {
                state ^= state << 13;
                state ^= state >> 17;
                state ^= state << 5;
                a[i] = pattern == 0 ? UINT32_MAX : pattern == 1 ? (i & 1 ? 0 : UINT32_MAX) : state;
            }
            memset(expected, 0, sizeof(expected));
            for (unsigned i = 0; i < n; ++i) {
                uint64_t carry = 0;
                for (unsigned j = 0; j < n; ++j) {
                    uint64_t t = (uint64_t)a[i] * a[j] + expected[i + j] + carry;
                    expected[i + j] = (uint32_t)t;
                    carry = t >> 32;
                }
                expected[i + n] = (uint32_t)carry;
            }
            xc_limb_square(actual, a, n);
            if (memcmp(actual, expected, 2 * n * sizeof(*actual)))
                return 1;
        }
    /* Every sign combination and output alias is compared with all four
     * corner values, evaluated at higher precision. */
    xi a_i, b_i, result, alias;
    xi *v[] = {&a_i, &b_i, &result, &alias};
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_init(context, v[i]);
    bf_t reference;
    bf_init(&context->bf, &reference);
    int failed = 0;
    for (int lo = -3; lo <= 3; ++lo)
        for (int hi = lo; hi <= 3; ++hi) {
            bf_set_si(&a_i.lower, lo);
            bf_set_si(&a_i.upper, hi);
            failed |= xi_mul(&a_i, &a_i, &a_i, (xi_precision){context, 32});
            int minimum = lo <= 0 && hi >= 0 ? 0 : (lo * lo < hi * hi ? lo * lo : hi * hi);
            int maximum = lo * lo > hi * hi ? lo * lo : hi * hi;
            bf_set_si(&reference, minimum);
            failed |= bf_cmp(&a_i.lower, &reference);
            bf_set_si(&reference, maximum);
            failed |= bf_cmp(&a_i.upper, &reference);
        }
    for (int al = -3; al <= 3; ++al)
        for (int au = al; au <= 3; ++au)
            for (int bl = -3; bl <= 3; ++bl)
                for (int bu = bl; bu <= 3; ++bu)
                    for (unsigned divide = 0; divide < 2; ++divide) {
                        if (divide && bl <= 0 && bu >= 0)
                            continue;
                        bf_set_si(&a_i.lower, al);
                        bf_set_si(&a_i.upper, au);
                        bf_set_si(&b_i.lower, bl);
                        bf_set_si(&b_i.upper, bu);
                        int (*operation)(xi *, const xi *, const xi *, xi_precision) =
                            divide ? xi_div : xi_mul;
                        xi_precision p = {context, 32};
                        failed |= operation(&result, &a_i, &b_i, p);
                        for (unsigned corner = 0; corner < 4; ++corner) {
                            bf_t *a = corner & 1 ? &a_i.upper : &a_i.lower;
                            bf_t *b = corner & 2 ? &b_i.upper : &b_i.lower;
                            if (divide)
                                bf_div(&reference, a, b, 256, BF_RNDN);
                            else
                                bf_mul(&reference, a, b, BF_PREC_INF, BF_RNDN);
                            failed |= bf_cmp(&result.lower, &reference) > 0 ||
                                      bf_cmp(&result.upper, &reference) < 0;
                        }
                        for (unsigned right = 0; right < 2; ++right) {
                            xi_set(&alias, right ? &b_i : &a_i);
                            failed |=
                                operation(&alias, right ? &a_i : &alias, right ? &alias : &b_i, p);
                            failed |= bf_cmp(&alias.lower, &result.lower) ||
                                      bf_cmp(&alias.upper, &result.upper);
                        }
                    }
    bf_delete(&reference);
    for (unsigned i = 0; i < 4; ++i)
        xc_mp_interval_clear(v[i]);
    return failed;
}

/* Compare reduced-series enclosures with the independent upstream algorithm,
 * including interval widths and values next to powers of two. */
int main(void) {
    xc_mp_context context;
    xc_mp_init(&context);
    if (arithmetic_contracts(&context)) {
        fputs("ARITHMETIC_CONTRACT_FAIL\n", stderr);
        return 1;
    }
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
    const limb_t atan_bits[] = {32, 64, 127, 128, 129, 511, 512, 513, 1024, 1536, 1600, 2048};
    for (unsigned p = 0; p < sizeof(atan_bits) / sizeof(*atan_bits); ++p)
        for (unsigned i = 0; i < 80; ++i) {
            limb_t bits = atan_bits[p];
            int s = bf_set_si(&input.lower, (int)(i % 19) - 9);
            s |= bf_mul_2exp(&input.lower, (int)(i % 9) * 4 - 17, BF_PREC_INF, BF_RNDN);
            s |= bf_set_ui(&width, 1);
            s |= bf_mul_2exp(&width, i % 5 ? -(slimb_t)bits - 5 : -2, BF_PREC_INF, BF_RNDN);
            s |= bf_add(&input.upper, &input.lower, &width, BF_PREC_INF, BF_RNDN);
            s |= bf_atan(&lower, &input.lower, bits + 192, BF_RNDD);
            s |= bf_atan(&upper, &input.upper, bits + 192, BF_RNDU);
            s |= xi_atan(i & 1 ? &input : &result, &input, (xi_precision){&context, bits});
            const xi *out = i & 1 ? &input : &result;
            if ((s & ~BF_ST_INEXACT) || !xi_valid(out) || bf_cmp(&out->lower, &lower) > 0 ||
                bf_cmp(&out->upper, &upper) < 0) {
                fprintf(stderr, "ATAN_REDUCTION_FAIL bits=%u input=%u status=%d\n", (unsigned)bits,
                        i, s);
                return 1;
            }
            ++checks;
        }
    const struct {
        const char *expression;
        int proved;
    } domains[] = {
        {"cos(x)+exp(-x*x)", 1},
        {"1/(1+x*x)", 1},
        {"log(1+x^2)", 1},
        {"sqrt(x*x)", 1},
        {"1/cosh(x)^4", 1},
        {"(2+x*x)^sin(x)", 1},
        {"1/(x*x)", 0},
        {"1/(x*x-1)", 0},
        {"log(-1)", 0},
        {"0*log(-1)", 0},
        {"log(x)-log(x)", 0},
        {"0/x", 0},
        {"sqrt(-x*x)", 0},
        {"(x*x)^(-1)", 0},
        {"sin(1/x)", 0},
        {"sin(x)/(x*x+0e100)", 0},
        {"sin(x)/(x*x+1e-100)", 1},
    };
    for (unsigned i = 0; i < sizeof(domains) / sizeof(*domains); ++i) {
        xc_expression *e = xc_expression_create(&context, domains[i].expression, NULL);
        if (!e || !!e->nodes[e->count - 1].real_signs != domains[i].proved) {
            fprintf(stderr, "DOMAIN_PROOF_FAIL %s\n", domains[i].expression);
            return 1;
        }
        xc_expression_destroy(e);
        ++checks;
    }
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
    /* Range reduction boundaries and large exponents exercise the integer
     * shift independently of the random tests near the origin. */
    for (limb_t bits = 256; bits <= 1024; bits *= 2) {
        xi_precision arithmetic = {&context, bits};
        for (int m = -2048; m <= 2048; m += 64) {
            int s = bf_const_log2(&input.lower, bits + 256, BF_RNDN);
            s |= bf_mul_si(&input.lower, &input.lower, m, bits + 256, BF_RNDN);
            s |= bf_set_ui(&width, 1);
            s |= bf_mul_2exp(&width, -(slimb_t)bits + 4, BF_PREC_INF, BF_RNDN);
            s |= bf_add(&input.upper, &input.lower, &width, BF_PREC_INF, BF_RNDN);
            s |= bf_sub(&input.lower, &input.lower, &width, BF_PREC_INF, BF_RNDN);
            s |= xi_exp(&result, &input, arithmetic);
            s |= bf_exp(&lower, &input.lower, bits + 128, BF_RNDD);
            s |= bf_exp(&upper, &input.upper, bits + 128, BF_RNDU);
            if ((s & ~BF_ST_INEXACT) || !xi_valid(&result) || bf_cmp(&result.lower, &lower) > 0 ||
                bf_cmp(&result.upper, &upper) < 0) {
                fprintf(stderr, "EXP_REDUCTION_FAIL bits=%u shift=%d status=%d\n", (unsigned)bits,
                        m, s);
                return 1;
            }
            ++checks;
        }
    }
    /* Quadrant boundaries, sign changes and limb boundaries. */
    const limb_t trig_bits[] = {192, 256, 512, 767, 768, 1024, 1536};
    const int quadrants[] = {0, 1, -1, 2, -2, 99, -99, 524287, -524287, 1048575, -1048575};
    for (unsigned p = 0; p < sizeof(trig_bits) / sizeof(*trig_bits); ++p)
        for (unsigned q = 0; q < sizeof(quadrants) / sizeof(*quadrants); ++q)
            for (int side = -1; side <= 1; ++side) {
                limb_t bits = trig_bits[p];
                int s = bf_const_pi(&input.lower, bits + 256, BF_RNDN);
                s |= bf_mul_si(&input.lower, &input.lower, quadrants[q], bits + 256, BF_RNDN);
                s |= bf_mul_2exp(&input.lower, -1, BF_PREC_INF, BF_RNDN);
                s |= bf_set_si(&width, side);
                s |= bf_mul_2exp(&width, -(slimb_t)bits, BF_PREC_INF, BF_RNDN);
                s |= bf_add(&input.lower, &input.lower, &width, BF_PREC_INF, BF_RNDN);
                s |= bf_set_ui(&width, 1);
                s |= bf_mul_2exp(&width, -(slimb_t)bits - 20, BF_PREC_INF, BF_RNDN);
                s |= bf_add(&input.upper, &input.lower, &width, BF_PREC_INF, BF_RNDN);
                for (int cosine = 0; cosine < 2; ++cosine) {
                    int (*oracle)(bf_t *, const bf_t *, limb_t, bf_flags_t) =
                        cosine ? bf_cos : bf_sin;
                    s |= xi_sin_cos(&result, &input, cosine, (xi_precision){&context, bits});
                    const bf_t *endpoints[] = {&input.lower, &input.upper};
                    for (unsigned e = 0; e < 2; ++e) {
                        s |= oracle(&lower, endpoints[e], bits + 256, BF_RNDD);
                        s |= oracle(&upper, endpoints[e], bits + 256, BF_RNDU);
                        if ((s & ~BF_ST_INEXACT) || !xi_valid(&result) ||
                            bf_cmp(&result.lower, &lower) > 0 ||
                            bf_cmp(&result.upper, &upper) < 0) {
                            fprintf(stderr,
                                    "TRIG_REDUCTION_FAIL bits=%u quadrant=%d side=%d cosine=%d "
                                    "status=%d\n",
                                    (unsigned)bits, quadrants[q], side, cosine, s);
                            return 1;
                        }
                    }
                    ++checks;
                }
            }
    /* Compare overlapping output buffers with independent directed results. */
    const limb_t storage_bits[] = {32, 65, 256, 769};
    const char *storage_values[] = {"0", "0.1", "-1e100", "1e-100"};
    for (unsigned p = 0; p < 4; ++p)
        for (unsigned v = 0; v < 4; ++v)
            for (unsigned mode = 0; mode < 4; ++mode) {
                limb_t bits = storage_bits[p];
                int s = xc_mp_interval_parse(&input, storage_values[v], bits + 64);
                s |= xc_mp_interval_parse(&result, "0.1", bits + 32);
                if (mode == 3) {
                    s |= bf_set(&lower, &input.upper) | bf_set(&upper, &input.lower);
                    bf_neg(&lower);
                    bf_neg(&upper);
                    s |= xi_neg(&input, &input);
                } else {
                    const xi *right = mode == 2 ? &input : &result;
                    s |= bf_add(&lower, &input.lower, &right->lower, bits, BF_RNDD);
                    s |= bf_add(&upper, &input.upper, &right->upper, bits, BF_RNDU);
                    s |= xi_add(mode == 1 ? &result : &input, &input, right,
                                (xi_precision){&context, bits});
                }
                const xi *out = mode == 1 ? &result : &input;
                if ((s & ~BF_ST_INEXACT) || bf_cmp(&out->lower, &lower) ||
                    bf_cmp(&out->upper, &upper)) {
                    fprintf(stderr, "INTERVAL_STORAGE_FAIL bits=%u value=%u mode=%u\n",
                            (unsigned)bits, v, mode);
                    return 1;
                }
                ++checks;
            }
    /* Copy the base before overwriting an aliased output. */
    for (unsigned n = 0; n <= 9; ++n) {
        int s = xc_mp_interval_parse(&input, "-2", 128);
        s |= xc_mp_interval_parse(&result, "-2", 128);
        s |= xi_pow_ui(&input, &input, n, (xi_precision){&context, 128});
        s |= bf_set_ui(&width, n);
        s |= bf_pow(&lower, &result.lower, &width, 256, BF_RNDD);
        s |= bf_pow(&upper, &result.upper, &width, 256, BF_RNDU);
        if ((s & ~BF_ST_INEXACT) || bf_cmp(&input.lower, &lower) || bf_cmp(&input.upper, &upper)) {
            fprintf(stderr, "INPLACE_POWER_FAIL exponent=%u status=%d\n", n, s);
            return 1;
        }
        ++checks;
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
