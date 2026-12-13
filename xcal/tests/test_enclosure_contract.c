/* SPDX-License-Identifier: MIT */
#include "xc_expression.h"
#include <stdio.h>

static int failures;
static bf_realloc_func_t *normal_allocator;
static void *deny_allocation(void *context, void *pointer, size_t size) {
    return size ? NULL : normal_allocator(context, pointer, size);
}
#define CHECK(condition)                                                                           \
    do {                                                                                           \
        if (!(condition)) {                                                                        \
            fprintf(stderr, "contract failure at line %d: %s\n", __LINE__, #condition);            \
            ++failures;                                                                            \
        }                                                                                          \
    } while (0)

static int memory_failure(xc_mp_context *context, xc_mp_interval *out, const xc_mp_interval *x,
                          unsigned order, limb_t bits, void *argument) {
    (void)context;
    (void)out;
    (void)x;
    (void)order;
    (void)bits;
    (void)argument;
    return BF_ST_MEM_ERROR;
}
static void run_contracts(void) {
    xc_mp_context c;
    xc_mp_init(&c);
    xc_mp_interval x, result, a, b;
    xc_mp_interval_init(&c, &x);
    xc_mp_interval_init(&c, &result);
    xc_mp_interval_init(&c, &a);
    xc_mp_interval_init(&c, &b);
    xc_enclosure_work work;
    /* A failed precision upgrade must invalidate a previously cached literal.
     * Retry the original precision after restoring the allocator. */
    xc_expression *literal = xc_expression_create(&c, "0.1", NULL);
    CHECK(literal != NULL);
    CHECK(xc_expression_taylor(&c, &result, NULL, 0, 128, literal) == BF_ST_INVALID_OP);
    CHECK(!(xc_expression_eval(&c, &result.lower, &x.lower, 128, literal) & ~BF_ST_INEXACT));
    normal_allocator = c.bf.realloc_func;
    c.bf.realloc_func = deny_allocation;
    CHECK(xc_expression_eval(&c, &result.lower, &x.lower, 256, literal) & BF_ST_MEM_ERROR);
    c.bf.realloc_func = normal_allocator;
    CHECK(!(xc_expression_eval(&c, &result.lower, &x.lower, 128, literal) & ~BF_ST_INEXACT));
    const char *decimal_end;
    CHECK(!(bf_atof(&a.lower, "0.1", &decimal_end, 10, 128, BF_RNDN) & ~BF_ST_INEXACT));
    CHECK(bf_cmp(&result.lower, &a.lower) == 0);
    xc_expression_destroy(literal);
    /* The point cache must also survive a failed precision upgrade. */
    literal = xc_expression_create(&c, "0.1+sin(x)", NULL);
    CHECK(literal != NULL);
    CHECK(!xc_mp_interval_parse(&x, "0.25", 128));
    CHECK(!xc_expression_taylor(&c, &result, &x, 0, 128, literal));
    CHECK(!bf_set(&a.lower, &result.lower) && !bf_set(&a.upper, &result.upper));
    c.bf.realloc_func = deny_allocation;
    CHECK(xc_expression_taylor(&c, &result, &x, 0, 1024, literal) & BF_ST_MEM_ERROR);
    c.bf.realloc_func = normal_allocator;
    CHECK(!xc_expression_taylor(&c, &result, &x, 0, 128, literal));
    CHECK(!bf_cmp(&result.lower, &a.lower) && !bf_cmp(&result.upper, &a.upper));
    xc_expression_destroy(literal);
    /* Empty libbf values own no limbs. Copying them must not pass null
     * pointers to memcpy, including a zero-length copy under sanitizers. */
    bf_set_zero(&x.lower, 1);
    CHECK(!bf_set(&result.lower, &x.lower));
    CHECK(bf_is_zero(&result.lower) && result.lower.sign);
    bf_set_inf(&x.lower, 0);
    CHECK(!bf_set(&result.lower, &x.lower));
    CHECK(!bf_is_finite(&result.lower) && !bf_is_nan(&result.lower));
    bf_set_nan(&x.lower);
    CHECK(!bf_set(&result.lower, &x.lower));
    CHECK(bf_is_nan(&result.lower));
    /* Force the NTT path: (2^4096-1)(2^4096+1) = 2^8192-1.
     * AVX2-capable hosts must still use the NTT for our 32-bit limb ABI. */
    CHECK(!bf_set_ui(&x.lower, 1));
    CHECK(!bf_mul_2exp(&x.lower, 4096, BF_PREC_INF, BF_RNDN));
    CHECK(!bf_add_si(&x.upper, &x.lower, 1, BF_PREC_INF, BF_RNDN));
    CHECK(!bf_add_si(&x.lower, &x.lower, -1, BF_PREC_INF, BF_RNDN));
    CHECK(!bf_mul(&result.lower, &x.lower, &x.upper, BF_PREC_INF, BF_RNDN));
    CHECK(!bf_set_ui(&a.lower, 1));
    CHECK(!bf_mul_2exp(&a.lower, 8192, BF_PREC_INF, BF_RNDN));
    CHECK(!bf_add_si(&a.lower, &a.lower, -1, BF_PREC_INF, BF_RNDN));
    CHECK(bf_cmp(&result.lower, &a.lower) == 0);
    /* Equal lower endpoints do not erase uncertainty in the upper endpoints.
     * Integrating 1 must retain the exact interval of possible lengths. */
    literal = xc_expression_create(&c, "1", NULL);
    CHECK(literal != NULL);
    CHECK(!xc_mp_interval_parse(&a, "0", 256));
    CHECK(!xc_mp_interval_parse(&b, "0", 256));
    CHECK(!bf_set_ui(&b.upper, 1));
    CHECK(!bf_mul_2exp(&b.upper, -200, BF_PREC_INF, BF_RNDN));
    CHECK(!xc_integrate_enclosed_bounds(&c, &result, xc_expression_taylor, literal, &a, &b, 128, 32,
                                        &work));
    CHECK(work.working_bits >= 128 && bf_is_zero(&result.lower));
    CHECK(bf_cmp(&result.upper, &b.upper) == 0);
    CHECK(!bf_set(&x.lower, &b.upper));
    bf_neg(&x.lower);
    CHECK(!xc_integrate_enclosed_bounds(&c, &result, xc_expression_taylor, literal, &b, &a, 128, 32,
                                        &work));
    CHECK(bf_cmp(&result.lower, &x.lower) == 0 && bf_is_zero(&result.upper));
    CHECK(!bf_set(&a.upper, &b.upper));
    CHECK(!bf_mul_2exp(&b.upper, 1, BF_PREC_INF, BF_RNDN));
    CHECK(!xc_integrate_enclosed_bounds(&c, &result, xc_expression_taylor, literal, &a, &b, 128, 32,
                                        &work));
    CHECK(bf_cmp(&result.lower, &x.lower) == 0 && bf_cmp(&result.upper, &b.upper) == 0);
    xc_expression_destroy(literal);
    xc_expression *e = xc_expression_create(&c, "abs(x)", NULL);
    CHECK(e != NULL);
    CHECK(!xc_mp_interval_parse(&x, "0", 128));
    CHECK(xc_evaluate_enclosed(&c, &result, xc_expression_taylor, e, &x, 1, 64, &work) != 0);
    bf_set_ui(&x.upper, 1);
    CHECK(xc_evaluate_enclosed(&c, &result, xc_expression_taylor, e, &x, 1, 64, &work) != 0);
    xc_expression_destroy(e);

    e = xc_expression_create(&c, "x*x*x-2", NULL);
    CHECK(e != NULL);
    CHECK(!xc_mp_interval_parse(&a, "1", 128));
    CHECK(!xc_mp_interval_parse(&b, "2", 128));
    CHECK(xc_root_enclosed(&c, &result, xc_expression_taylor, e, &a.lower, &b.upper, 0, 32,
                           &work) != 0);
    CHECK(xc_root_enclosed(&c, &result, xc_expression_taylor, e, &a.lower, &b.upper, 64, 0,
                           &work) != 0);
    CHECK(!xc_root_enclosed(&c, &result, xc_expression_taylor, e, &a.lower, &b.upper, 128, 64,
                            &work));
    CHECK(work.unique_root && bf_cmp(&result.lower, &a.lower) > 0 &&
          bf_cmp(&result.upper, &b.upper) < 0);
    CHECK(xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 64, 0, &work) != 0);
    /* Guard precision must not wrap an invalid request into a small valid one. */
    CHECK(xc_integrate_enclosed_bounds(&c, &result, xc_expression_taylor, e, &a, &b, UINT32_MAX, 8,
                                       &work) == BF_ST_INVALID_OP);
    CHECK(xc_integrate_enclosed_bounds(&c, &result, xc_expression_taylor, e, &a, &b, 0, 8, &work) ==
          BF_ST_INVALID_OP);
    CHECK(
        xc_integrate_enclosed(&c, &result, memory_failure, NULL, &a.lower, &b.upper, 64, 8, &work) &
        BF_ST_MEM_ERROR);
    CHECK(xc_mp_interval_parse(&x, "0.1", 0) != 0);
    CHECK(xc_mp_interval_parse(&x, "nan", 128) != 0);
    CHECK(!xc_mp_interval_parse(&x, "inf", 128));
    CHECK(xc_evaluate_enclosed(&c, &result, xc_expression_taylor, e, &x, 0, 64, &work) != 0);
    xc_expression_destroy(e);

    /* Exercise destruction of cached Gauss rules and all interval temporaries. */
    e = xc_expression_create(&c, "exp(-x*x)", NULL);
    CHECK(e != NULL);
    CHECK(!xc_mp_interval_parse(&a, "0", 192));
    CHECK(!xc_mp_interval_parse(&b, "1", 192));
    CHECK(!xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 128, 64, &work));
    char *lower = xc_enclosure_decimal(&result.lower, 50, 0);
    char *upper = xc_enclosure_decimal(&result.upper, 50, 1);
    CHECK(lower != NULL && upper != NULL);
    bf_free(&c.bf, lower);
    bf_free(&c.bf, upper);
    xc_expression_destroy(e);
    CHECK(xc_expression_create(&c, "x +", NULL) == NULL);
    e = xc_expression_create(&c, "x^2.5", NULL);
    CHECK(e != NULL);
    CHECK(!xc_mp_interval_parse(&x, "4", 256));
    CHECK(!xc_evaluate_enclosed(&c, &result, xc_expression_taylor, e, &x, 3, 128, &work));
    CHECK(!xc_mp_interval_parse(&a, "0.9375", 256));
    CHECK(bf_cmp(&result.lower, &a.lower) <= 0 && bf_cmp(&result.upper, &a.upper) >= 0);
    CHECK(!xc_mp_interval_parse(&x, "-1", 256));
    CHECK(xc_expression_taylor(&c, &result, &x, 0, 256, e) != 0);
    xc_expression_destroy(e);
    /* Reusing an expression across precision changes must refresh every
     * constant subtree while updating its x-dependent values each time. */
    e = xc_expression_create(&c, "0.1*x+pi", NULL);
    CHECK(e != NULL);
    const limb_t cache_bits[] = {64, 576, 128, 576};
    for (unsigned i = 0; i < 4; ++i) {
        limb_t p = cache_bits[i];
        CHECK(!bf_set_ui(&x.lower, i + 1) && !bf_set(&x.upper, &x.lower));
        CHECK(!xc_expression_taylor(&c, &result, &x, 0, p, e));
        CHECK(!xc_mp_interval_parse(&a, "0.1", p + 128));
        bf_mul_ui(&a.lower, &a.lower, i + 1, p + 128, BF_RNDD);
        bf_mul_ui(&a.upper, &a.upper, i + 1, p + 128, BF_RNDU);
        bf_const_pi(&b.lower, p + 128, BF_RNDD);
        bf_const_pi(&b.upper, p + 128, BF_RNDU);
        bf_add(&a.lower, &a.lower, &b.lower, p + 128, BF_RNDD);
        bf_add(&a.upper, &a.upper, &b.upper, p + 128, BF_RNDU);
        CHECK(bf_cmp(&result.lower, &a.lower) <= 0 && bf_cmp(&result.upper, &a.upper) >= 0);
        CHECK(xc_enclosure_meets_accuracy(&c, &result, p - 8));
    }
    xc_expression_destroy(e);
    /* Analytic disk and point caches share expression ownership, but their
     * inputs and precision change independently between integration calls. */
    e = xc_expression_create(&c, "1/(1+x*x)", NULL);
    CHECK(e != NULL);
    const int endpoints[][2] = {{0, 1}, {1, 2}, {-2, -1}, {-1, 1}, {1, 0}};
    bf_t atan_lower, atan_upper;
    bf_init(&c.bf, &atan_lower);
    bf_init(&c.bf, &atan_upper);
    for (unsigned i = 0; i < 5; ++i) {
        limb_t bits = i & 1 ? 512 : 128;
        CHECK(!bf_set_si(&a.lower, endpoints[i][0]) && !bf_set(&a.upper, &a.lower));
        CHECK(!bf_set_si(&b.lower, endpoints[i][1]) && !bf_set(&b.upper, &b.lower));
        CHECK(!xc_expression_integrate_enclosed(&c, &result, e, &a, &b, bits, 512, &work));
        bf_atan(&x.lower, &b.lower, bits + 192, BF_RNDD);
        bf_atan(&x.upper, &b.upper, bits + 192, BF_RNDU);
        bf_atan(&atan_lower, &a.lower, bits + 192, BF_RNDD);
        bf_atan(&atan_upper, &a.upper, bits + 192, BF_RNDU);
        bf_sub(&x.lower, &x.lower, &atan_upper, bits + 192, BF_RNDD);
        bf_sub(&x.upper, &x.upper, &atan_lower, bits + 192, BF_RNDU);
        CHECK(bf_cmp(&result.lower, &x.lower) <= 0 && bf_cmp(&result.upper, &x.upper) >= 0);
        CHECK(xc_enclosure_meets_accuracy(&c, &result, bits));
    }
    xc_expression_destroy(e);
    bf_delete(&atan_lower);
    bf_delete(&atan_upper);
    /* Parity reduces work only after ordinary convergence is established.
     * Neither an interior pole nor cancelling divergent tails becomes a PV. */
    const char *odd_singular[] = {"1/x", "x/(1+x*x)"};
    for (unsigned i = 0; i < 2; ++i) {
        e = xc_expression_create(&c, odd_singular[i], NULL);
        CHECK(e != NULL);
        CHECK(!xc_mp_interval_parse(&a, i ? "-inf" : "-1", 128));
        CHECK(!xc_mp_interval_parse(&b, i ? "inf" : "1", 128));
        CHECK(xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 64, 32, &work) != 0);
        xc_expression_destroy(e);
    }
    /* Mellin endpoint formulas require both convergence and negative poles. */
    const char *invalid_mellin[] = {"log(x)/(x+1)", "1/((x-1)*(x+2))", "1/(x*(x+1))"};
    for (unsigned i = 0; i < 3; ++i) {
        e = xc_expression_create(&c, invalid_mellin[i], NULL);
        CHECK(e != NULL);
        CHECK(!xc_mp_interval_parse(&a, "0", 128));
        CHECK(!xc_mp_interval_parse(&b, "inf", 128));
        CHECK(xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 64, 8, &work) != 0);
        xc_expression_destroy(e);
    }
    e = xc_expression_create(&c, "log(x)/(sqrt(x)*(x+1))", NULL);
    CHECK(e != NULL);
    enum xc_mp_accuracy saved_accuracy = c.accuracy;
    c.accuracy = XC_MP_BOTH;
    CHECK(!xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 512, 8, &work));
    CHECK(bf_is_zero(&result.lower) && bf_is_zero(&result.upper));
    c.accuracy = saved_accuracy;
    xc_expression_destroy(e);
    /* Logarithmic moments cannot hide endpoint divergence or interior poles. */
    const char *invalid_log_moments[] = {"exp(x)*log(x)/x", "log(x)^2*cos(x)/x^2",
                                         "exp(x)*log(x)/cos(x)"};
    for (unsigned i = 0; i < 3; ++i) {
        e = xc_expression_create(&c, invalid_log_moments[i], NULL);
        CHECK(e != NULL);
        CHECK(!xc_mp_interval_parse(&a, "0", 128));
        CHECK(!xc_mp_interval_parse(&b, i == 2 ? "2" : "1", 128));
        CHECK(xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 64, 8, &work) != 0);
        xc_expression_destroy(e);
    }
    /* Sharing an identical subtree must preserve its domain restrictions. */
    e = xc_expression_create(&c, "log(x)-log(x)", NULL);
    CHECK(e != NULL);
    CHECK(!xc_mp_interval_parse(&x, "-1", 128));
    CHECK(xc_expression_taylor(&c, &result, &x, 0, 128, e) != 0);
    xc_expression_destroy(e);
    e = xc_expression_create(&c, "1", NULL);
    CHECK(e != NULL);
    CHECK(xc_expression_integrate_weighted_enclosed(&c, &result, e, -1, 1, 0, 1, 64, 32, &work) ==
          BF_ST_INVALID_OP);
    CHECK(xc_expression_integrate_weighted_enclosed(&c, &result, e, 0, 0, 0, 1, 64, 32, &work) ==
          BF_ST_INVALID_OP);
    CHECK(!xc_expression_integrate_weighted_enclosed(&c, &result, e, -2, 4, 0, 1, 128, 32, &work));
    CHECK(!xc_mp_interval_parse(&x, "2", 128));
    CHECK(bf_cmp(&result.lower, &x.lower) == 0 && bf_cmp(&result.upper, &x.upper) == 0);
    xc_expression_destroy(e);
    /* Endpoint extraction acts on factors, including a shared x node that
     * remains inside a nonlinear function. These are exact algebraic
     * integrals, independent of the quadrature implementation. */
    const char *weighted_forms[] = {"1/sqrt(x)",
                                    "root(x,3)",
                                    "x^(-1/3)",
                                    "x*(1-x)/sqrt(x)",
                                    "(x+1)/(sqrt(x)*(x+1))",
                                    "x^(-5.000000000000e-1)"};
    const unsigned exact_numerator[] = {2, 3, 3, 4, 2, 2};
    const unsigned exact_denominator[] = {1, 4, 2, 15, 1, 1};
    CHECK(!xc_mp_interval_parse(&a, "0", 128));
    CHECK(!xc_mp_interval_parse(&b, "1", 128));
    for (unsigned i = 0; i < sizeof(weighted_forms) / sizeof(*weighted_forms); ++i) {
        e = xc_expression_create(&c, weighted_forms[i], NULL);
        CHECK(e != NULL);
        CHECK(!xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 128, 32, &work));
        CHECK(work.evaluations < 2048);
        CHECK(!bf_set_ui(&x.lower, exact_numerator[i]));
        CHECK(!bf_set_ui(&x.upper, exact_denominator[i]));
        bf_div(&x.lower, &x.lower, &x.upper, 320, BF_RNDN);
        CHECK(bf_cmp(&result.lower, &x.lower) <= 0 && bf_cmp(&result.upper, &x.lower) >= 0);
        CHECK(xc_enclosure_meets_accuracy(&c, &result, 128));
        xc_expression_destroy(e);
    }
    const char *invalid_weights[] = {"1/sqrt(-x)", "1/(x*sqrt(x))", "1/(sqrt(x)*(2*x-1))"};
    for (unsigned i = 0; i < 3; ++i) {
        e = xc_expression_create(&c, invalid_weights[i], NULL);
        CHECK(e != NULL);
        CHECK(xc_expression_integrate_enclosed(&c, &result, e, &a, &b, 64, 16, &work) != 0);
        xc_expression_destroy(e);
    }
    /* Pairing is optional: a regular DAG that fits one substitution must
     * remain usable when duplicating it would exceed the parser budget.
     * Sum_{k=1}^1000 (x+k) has integral 501000*pi under the Chebyshev weight. */
    char large_regular[16384];
    size_t used = 0;
    for (unsigned k = 1; k <= 1000; ++k)
        used += (size_t)snprintf(large_regular + used, sizeof(large_regular) - used,
                                 k == 1 ? "(x+%u)" : "+(x+%u)", k);
    e = xc_expression_create(&c, large_regular, NULL);
    CHECK(e != NULL);
    CHECK(!xc_expression_integrate_weighted_enclosed(&c, &result, e, -1, 2, -1, 2, 64, 32, &work));
    bf_const_pi(&x.lower, 256, BF_RNDD);
    bf_const_pi(&x.upper, 256, BF_RNDU);
    bf_mul_ui(&x.lower, &x.lower, 501000, 256, BF_RNDD);
    bf_mul_ui(&x.upper, &x.upper, 501000, 256, BF_RNDU);
    CHECK(bf_cmp(&result.lower, &x.lower) <= 0 && bf_cmp(&result.upper, &x.upper) >= 0);
    CHECK(xc_enclosure_meets_accuracy(&c, &result, 64));
    xc_expression_destroy(e);
    /* A zero-containing interval may meet an absolute target, but cannot
     * establish relative accuracy for an unknown nonzero value. */
    CHECK(!xc_mp_interval_parse(&result, "1e-100", 256));
    bf_neg(&result.lower);
    c.accuracy = XC_MP_ABSOLUTE;
    CHECK(xc_enclosure_meets_accuracy(&c, &result, 128));
    c.accuracy = XC_MP_RELATIVE;
    CHECK(!xc_enclosure_meets_accuracy(&c, &result, 128));
    c.accuracy = XC_MP_BOTH;
    CHECK(!xc_enclosure_meets_accuracy(&c, &result, 128));
    CHECK(!xc_mp_interval_parse(&result, "0", 128));
    CHECK(xc_enclosure_meets_accuracy(&c, &result, 128));
    /* Endpoint separation proves that this input's uncertainty cannot meet
     * the requested output width. Increasing arithmetic precision cannot
     * change that fact, for either increasing or decreasing functions. */
    CHECK(!xc_mp_interval_parse(&x, "1", 128));
    CHECK(!bf_set_ui(&x.upper, 2));
    const char *wide_inputs[] = {"x", "-x", "x*x"};
    for (unsigned i = 0; i < 3; ++i) {
        e = xc_expression_create(&c, wide_inputs[i], NULL);
        CHECK(e != NULL);
        CHECK(xc_evaluate_enclosed(&c, &result, xc_expression_taylor, e, &x, i == 2 ? 1 : 0, 64,
                                   &work) == XC_MP_NO_CONVERGENCE);
        CHECK(work.working_bits == 128);
        xc_expression_destroy(e);
    }
    xc_mp_interval_clear(&x);
    xc_mp_interval_clear(&result);
    xc_mp_interval_clear(&a);
    xc_mp_interval_clear(&b);
    xc_mp_end(&c);
}
int main(void) {
    for (unsigned i = 0; i < 4; ++i)
        run_contracts();
    if (!failures)
        puts("ENCLOSURE_CONTRACT_PASS");
    return failures ? 1 : 0;
}
