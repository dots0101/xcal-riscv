/* SPDX-License-Identifier: MIT
 * A stronger counter-design: two ordinary FMA passes plus a conservative
 * roundoff bound. It certifies the requested tolerance, not exact residual
 * bits. Unsupported range or an inconclusive bound falls back to exact work.
 */
#include "xc_verify_adaptive.h"
#include "xc_acc.h"
#if defined(XCAL_CVFPU_STREAM)
#include "xc_fma.h"
#endif
static int finite_value(double x) {
    return (xc_double_bits(x) & UINT64_C(0x7ff0000000000000)) !=
           UINT64_C(0x7ff0000000000000);
}
static double absolute_value(double x) {
    return xc_bits_double(xc_double_bits(x) & UINT64_C(0x7fffffffffffffff));
}
static int zero_value(double x) {
#if defined(XCAL_CVFPU_STREAM)
    return (xc_double_bits(x) & UINT64_C(0x7fffffffffffffff)) == 0;
#else
    return x == 0;
#endif
}
/* Positive binary64 encodings have the same order as their values. These
 * comparisons apply only to nonnegative bounds (never NaNs), and avoid a
 * scalar floating-point transaction on the integer-ABI accelerator target. */
static int greater_bound(double x, double y) {
#if defined(XCAL_CVFPU_STREAM)
    return xc_double_bits(x) > xc_double_bits(y);
#else
    /* Ordinary FP instruction targets need no peripheral transaction. */
    return x > y;
#endif
}
static double upward(double x) {
    uint64_t u = xc_double_bits(x);
    return xc_bits_double(u + 1);
}
static double row_sum(const xc_csr_matrix *a, const double *b, const double *x,
                      size_t i, int positive) {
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
enum xc_status xc_verify_solution_adaptive(const xc_csr_matrix *a, const double *b,
                                           const double *x, double threshold,
                                           xc_solution_certificate *out,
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
        /* A rounded zero denominator alone is insufficient: tiny nonzero
         * products may underflow. Check the original operands before declaring
         * a truly zero equation. This avoids a whole-matrix fallback for the
         * fixed zero boundary equations in the thermal FEM problem. */
        if (zero_value(denominator) && zero_value(b[i])) {
            int exact_zero = 1;
            for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
                if (!zero_value(a->value[k]) && !zero_value(x[a->column[k]])) {
                    exact_zero = 0;
                    break;
                }
            if (exact_zero)
                continue;
        }
        if (!finite_value(residual) || exponent < 2 || exponent > 2045)
            goto fallback;
        /* Let u=2^-53 and eta=2^-1074. n<2^32 gives gamma_n<2*n*u.
         * Gradual-underflow errors are <2*n*eta. With Dhat>=2^-1021,
         * Dhat/2 <= exact D <= 2*Dhat, and u*Dhat>=eta. Therefore
         * |rhat-r| <= 4*n*u*Dhat+2*n*eta <= 6*n*u*Dhat.
         * (n+1)*2^-51*(2*Dhat)=8*(n+1)*u*Dhat safely exceeds it.
         * The factor-two enclosure trades tightness for three scalar ops.
         * If needed, reuse this error bound to tighten the denominator before
         * selecting the exact fallback. The same bound applies to both sums.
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
        if (greater_bound(bound, threshold)) {
#if defined(XCAL_DISABLE_TIGHTER_BOUND)
            goto fallback;
#else
            /* |Dhat-D| <= error, so round(Dhat-error) downward is a valid
             * tighter lower bound. No new dot product or storage is needed. */
            double tighter = denominator - error;
            if (!(tighter > 0))
                goto fallback;
            tighter = xc_bits_double(xc_double_bits(tighter) - 1);
            bound = numerator / tighter;
            if (!finite_value(bound))
                goto fallback;
            bound = upward(bound);
            if (greater_bound(bound, threshold))
                goto fallback;
#endif
        }
        if (greater_bound(numerator, out->residual_inf_upper))
            out->residual_inf_upper = numerator;
        if (greater_bound(bound, out->componentwise_backward_error_upper)) {
            out->componentwise_backward_error_upper = bound;
            out->worst_row = i;
        }
    }
    return XC_OK;
fallback:
    *exact_fallback = 1;
    return xc_verify_solution(a, b, x, out);
}
