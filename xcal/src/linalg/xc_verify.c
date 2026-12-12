/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "xc_reduction_internal.h"
#include "xc_sparse_internal.h"
static int finite(double x) {
    return (xc_double_bits(x) & UINT64_C(0x7ff0000000000000)) != UINT64_C(0x7ff0000000000000);
}
static double absolute(double x) {
    return xc_bits_double(xc_double_bits(x) & UINT64_C(0x7fffffffffffffff));
}
static double up(double x) {
    uint64_t bits = xc_double_bits(x);
    return bits >= UINT64_C(0x7ff0000000000000) ? x : xc_bits_double(bits + 1);
}
static int valid(const xc_csr_matrix *a, const double *b, const double *x) {
    if (!a || !a->n || !a->row || !a->column || !a->value || !b || !x || a->row[0] ||
        a->row[a->n] != a->nnz)
        return 0;
    for (size_t i = 0; i < a->n; ++i) {
        if (!finite(b[i]) || !finite(x[i]) || a->row[i] > a->row[i + 1] || a->row[i + 1] > a->nnz ||
            a->row[i + 1] - a->row[i] >= UINT32_MAX)
            return 0;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            if (a->column[k] >= a->n || !finite(a->value[k]))
                return 0;
    }
    return 1;
}
static void row_residual(xc_reduction *s, const xc_csr_matrix *a, const double *b, const double *x,
                         size_t i) {
    xc_reduction_begin(s);
    xc_reduction_product(s, b[i], 1);
    for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
        xc_reduction_product(s, -a->value[k], x[a->column[k]]);
}
enum xc_status xc_residual_exact(const xc_csr_matrix *a, const double *b, const double *x,
                                 double *r) {
    if (!r || !valid(a, b, x))
        return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < a->n; ++i) {
        xc_reduction s;
        row_residual(&s, a, b, x, i);
        r[i] = xc_reduction_round(&s, XC_RNE);
    }
    return XC_OK;
}
enum xc_status xc_verify_solution(const xc_csr_matrix *a, const double *b, const double *x,
                                  xc_solution_certificate *out) {
    if (!out)
        return XC_BAD_ARGUMENT;
    if (!valid(a, b, x)) {
        *out = (xc_solution_certificate){0};
        return XC_BAD_ARGUMENT;
    }
    xc_verify_solution_validated(a, b, x, out);
    return XC_OK;
}
void xc_verify_solution_validated(const xc_csr_matrix *a, const double *b, const double *x,
                                  xc_solution_certificate *out) {
    xc_verify_solution_bounded_validated(a, b, x, xc_bits_double(UINT64_C(0x7ff0000000000000)),
                                         out);
}
int xc_verify_solution_bounded_validated(const xc_csr_matrix *a, const double *b, const double *x,
                                         double tolerance, xc_solution_certificate *out) {
    *out = (xc_solution_certificate){0};
    for (size_t i = 0; i < a->n; ++i) {
        xc_reduction s;
        row_residual(&s, a, b, x, i);
        double lo = absolute(xc_reduction_round(&s, XC_RDN)),
               hi = absolute(xc_reduction_round(&s, XC_RUP));
        double numerator = lo > hi ? lo : hi;
        xc_reduction_begin(&s);
        xc_reduction_product(&s, absolute(b[i]), 1);
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            xc_reduction_product(&s, absolute(a->value[k]), absolute(x[a->column[k]]));
        double denominator = xc_reduction_round(&s, XC_RDN);
        double bound = numerator == 0     ? 0
                       : denominator == 0 ? xc_bits_double(UINT64_C(0x7ff0000000000000))
                                          : up(numerator / denominator);
        /* max(row bounds) <= tolerance requires every row to pass. One
         * failing row rejects this iterate without examining the rest. */
        if (bound > tolerance) {
            out->residual_inf_upper = xc_bits_double(UINT64_C(0x7ff0000000000000));
            out->componentwise_backward_error_upper = out->residual_inf_upper;
            out->worst_row = i;
            return 0;
        }
        if (numerator > out->residual_inf_upper)
            out->residual_inf_upper = numerator;
        if (bound > out->componentwise_backward_error_upper) {
            out->componentwise_backward_error_upper = bound;
            out->worst_row = i;
        }
    }
    return 1;
}
