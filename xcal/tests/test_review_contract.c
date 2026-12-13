/* SPDX-License-Identifier: MIT */
#include "xc_expression.h"
#include "xc_sparse.h"
#include <stdio.h>

static unsigned failures;
#define CHECK(c)                                                                                   \
    do {                                                                                           \
        if (!(c)) {                                                                                \
            fprintf(stderr, "FAIL %d: %s\n", __LINE__, #c);                                        \
            ++failures;                                                                            \
        }                                                                                          \
    } while (0)

static void diagonal(void) {
    const size_t rows[] = {0, 3}, cols[] = {0, 0, 0};
    /* All permutations describe the same 1-by-1 SPD matrix. */
    const double v[][3] = {{0x1p60, 1, -0x1p60}, {0x1p60, -0x1p60, 1}, {1, 0x1p60, -0x1p60}};
    for (int k = 0; k < 3; k++) {
        xc_csr_matrix m = {1, 3, rows, cols, v[k]};
        double x = 0, b = 2, w[9];
        xc_solver_result info;
        CHECK(xc_sparse_pcg(&m, &b, &x, XC_JACOBI, 0, 1e-12, 2, w, 9, &info) == XC_OK && x == 2);
        CHECK(xc_sparse_pcg(&m, &b, &x, XC_IC0, 0, 1e-12, 2, w, 9, &info) == XC_BAD_ARGUMENT);
    }
}

/* A callback can be valid for bisection but fail to enclose its derivative. */
static int reversed_slope(xc_mp_context *c, xc_mp_interval *v, const xc_mp_interval *x,
                          unsigned order, limb_t bits, void *data) {
    int status = xc_expression_taylor(c, v, x, order, bits, data);
    if (!status && order)
        status = bf_set_ui(&v[1].lower, 3) | bf_set_ui(&v[1].upper, 1);
    return status;
}

int main(void) {
    diagonal();
    xc_mp_context c;
    xc_mp_init(&c);
    xc_mp_interval a, b, r;
    xc_mp_interval_init(&c, &a);
    xc_mp_interval_init(&c, &b);
    xc_mp_interval_init(&c, &r);
    xc_enclosure_work w = {0};
    CHECK(!xc_mp_interval_parse(&a, "0", 192));
    CHECK(!xc_mp_interval_parse(&b, "2", 192));
    xc_expression *e = xc_expression_create(&c, "2*x-1", NULL);
    CHECK(e && !xc_root_enclosed(&c, &r, xc_expression_taylor, e, &a.lower, &b.upper, 96, 1, &w));
    CHECK(w.panels == 1 && w.unique_root);
    CHECK(xc_evaluate_enclosed(&c, &r, reversed_slope, e, &a, 1, 96, &w) != 0);
    CHECK(!xc_root_enclosed(&c, &r, reversed_slope, e, &a.lower, &b.upper, 96, 3, &w));
    CHECK(!w.unique_root);
    CHECK(!xc_mp_interval_parse(&b, "0.5", 192));
    CHECK(!bf_cmp(&r.lower, &b.lower) && !bf_cmp(&r.upper, &b.upper));
    xc_expression_destroy(e);
    e = xc_expression_create(&c, "x^2-2", NULL);
    CHECK(!xc_mp_interval_parse(&b, "2", 192));
    CHECK(xc_root_enclosed(&c, &r, xc_expression_taylor, e, &a.lower, &b.upper, 96, 1, &w) ==
          XC_MP_NO_CONVERGENCE);
    xc_expression_destroy(e);
    e = xc_expression_create(&c, "abs(x)", NULL);
    CHECK(!xc_mp_interval_parse(&a, "1e-100", 300));
    CHECK(!xc_evaluate_enclosed(&c, &r, xc_expression_taylor, e, &a, 1, 96, &w));
    CHECK(!xc_mp_interval_parse(&b, "1", 96));
    CHECK(!bf_cmp(&r.lower, &b.lower) && !bf_cmp(&r.upper, &b.upper));
    CHECK(!xc_mp_interval_parse(&a, "-1e-100", 300));
    CHECK(!xc_evaluate_enclosed(&c, &r, xc_expression_taylor, e, &a, 1, 96, &w));
    CHECK(!xc_mp_interval_parse(&b, "-1", 96));
    CHECK(!bf_cmp(&r.lower, &b.lower) && !bf_cmp(&r.upper, &b.upper));
    CHECK(!xc_mp_interval_parse(&a, "0", 128));
    CHECK(xc_evaluate_enclosed(&c, &r, xc_expression_taylor, e, &a, 1, 96, &w) != 0);
    xc_expression_destroy(e);
    xc_mp_interval_clear(&a);
    xc_mp_interval_clear(&b);
    xc_mp_interval_clear(&r);
    xc_mp_end(&c);
    printf("review contract failures = %u\n", failures);
    return failures != 0;
}
