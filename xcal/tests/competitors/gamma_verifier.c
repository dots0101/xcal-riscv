/* SPDX-License-Identifier: MIT
 * A stronger counter-design: two ordinary FMA passes plus a conservative
 * roundoff bound. It certifies the requested tolerance, not exact residual
 * bits. Unsupported range or an inconclusive bound falls back to exact work.
 */
#include "xc_verify.h"
#include "xc_acc.h"
#if defined(XCAL_CVFPU_STREAM)
#include "xc_fma.h"
#endif
static int finite_value(double x) {
    return (xc_double_bits(x) & UINT64_C(0x7ff0000000000000)) != UINT64_C(0x7ff0000000000000);
}
static double absolute_value(double x) {
    return xc_bits_double(xc_double_bits(x) & UINT64_C(0x7fffffffffffffff));
}
static double upward(double x) {
    uint64_t u = xc_double_bits(x);
    return xc_bits_double(u + 1);
}
static double row_sum(const xc_csr_matrix *a, const double *b, const double *x, size_t i,
                      int positive) {
    double sum = positive ? absolute_value(b[i]) : b[i];
#if defined(XCAL_CVFPU_STREAM)
    xc_fma_set(xc_double_bits(sum));
#endif
    for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
        double v = positive ? absolute_value(a->value[k]) : -a->value[k];
        double y = positive ? absolute_value(x[a->column[k]]) : x[a->column[k]];
#if defined(XCAL_CVFPU_STREAM)
        xc_fma_product(xc_double_bits(v), xc_double_bits(y));
#else
        sum = __builtin_fma(v, y, sum);
#endif
    }
#if defined(XCAL_CVFPU_STREAM)
    return xc_bits_double(xc_fma_read());
#else
    return sum;
#endif
}
enum xc_status xc_verify_gamma(const xc_csr_matrix *a, const double *b, const double *x,
                               double threshold, xc_solution_certificate *out,
                               unsigned *exact_fallback) {
    if (!out || !exact_fallback)
        return XC_BAD_ARGUMENT;
    *out = (xc_solution_certificate){0};
    *exact_fallback = 0;
    if (!a || !a->n || !a->row || !a->column || !a->value || !b || !x || a->row[0] ||
        a->row[a->n] != a->nnz || !finite_value(threshold) || !(threshold > 0))
        return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < a->n; ++i)
        if (!finite_value(b[i]) || !finite_value(x[i]))
            return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < a->n; ++i) {
        if (a->row[i] > a->row[i + 1] || a->row[i + 1] > a->nnz ||
            a->row[i + 1] - a->row[i] >= UINT32_MAX)
            return XC_BAD_ARGUMENT;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            if (a->column[k] >= a->n || !finite_value(a->value[k]))
                return XC_BAD_ARGUMENT;
    }
    for (size_t i = 0; i < a->n; ++i) {
        double residual = row_sum(a, b, x, i, 0), denominator = row_sum(a, b, x, i, 1);
        uint64_t dbits = xc_double_bits(denominator);
        unsigned exponent = (unsigned)(dbits >> 52) & 2047u;
        if (!finite_value(residual) || exponent < 2 || exponent > 2045)
            goto fallback;
        /* Let u=2^-53 and eta=2^-1074. n<2^32 gives gamma_n<2*n*u.
         * Gradual-underflow errors are <2*n*eta. With Dhat>=2^-1021,
         * Dhat/2 <= exact D <= 2*Dhat, and u*Dhat>=eta. Therefore
         * |rhat-r| <= 4*n*u*Dhat+2*n*eta <= 6*n*u*Dhat.
         * (n+1)*2^-51*(2*Dhat)=8*(n+1)*u*Dhat safely exceeds it.
         * The factor-two enclosure trades tightness for three scalar ops;
         * a tight tolerance automatically selects the exact fallback.
         */
        double lower = xc_bits_double(dbits - (UINT64_C(1) << 52));
        double upper = xc_bits_double(dbits + (UINT64_C(1) << 52));
        double gamma = (double)(a->row[i + 1] - a->row[i] + 1) * 0x1p-51;
        double error = gamma * upper;
        if (!finite_value(error))
            goto fallback;
        error = upward(error);
        double numerator = absolute_value(residual) + error;
        if (!finite_value(numerator))
            goto fallback;
        numerator = upward(numerator);
        double bound = numerator / lower;
        if (!finite_value(bound))
            goto fallback;
        bound = upward(bound);
        if (!finite_value(bound) || bound > threshold)
            goto fallback;
        if (numerator > out->residual_inf_upper)
            out->residual_inf_upper = numerator;
        if (bound > out->componentwise_backward_error_upper) {
            out->componentwise_backward_error_upper = bound;
            out->worst_row = i;
        }
    }
    return XC_OK;
fallback:
    *exact_fallback = 1;
    return xc_verify_solution(a, b, x, out);
}
