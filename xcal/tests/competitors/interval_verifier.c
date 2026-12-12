/* SPDX-License-Identifier: MIT
 * Counter-design: certify with outward scalar intervals, using the exact
 * implementation only if the inexpensive enclosure cannot meet the threshold.
 * Every rounded operation is enclosed by its two adjacent binary64 numbers.
 * Requires IEEE RNE arithmetic, gradual underflow and no fast-math.
 */
#include "xc_verify.h"
#include "xc_acc.h"

static int finite_value(double x) {
    return (xc_double_bits(x) & UINT64_C(0x7ff0000000000000)) != UINT64_C(0x7ff0000000000000);
}
static double absolute_value(double x) {
    return xc_bits_double(xc_double_bits(x) & UINT64_C(0x7fffffffffffffff));
}
static double next_up(double x) {
    uint64_t u = xc_double_bits(x);
    if (!(u & UINT64_C(0x7fffffffffffffff)))
        return xc_bits_double(1);
    return xc_bits_double((u >> 63) ? u - 1 : u + 1);
}
static double next_down(double x) { return -next_up(-x); }

enum xc_status xc_verify_interval(const xc_csr_matrix *a, const double *b, const double *x,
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
        double lower = b[i], upper = b[i], denominator = absolute_value(b[i]);
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
            double v = a->value[k], y = x[a->column[k]];
            if (v == 0 || y == 0)
                continue;
            double p = v * y;
            if (!finite_value(p))
                goto fallback;
            double pl = next_down(p), pu = next_up(p);
            if (!finite_value(pl) || !finite_value(pu))
                goto fallback;
            lower = lower - pu;
            upper = upper - pl;
            if (!finite_value(lower) || !finite_value(upper))
                goto fallback;
            lower = next_down(lower);
            upper = next_up(upper);
            double magnitude = next_down(absolute_value(p));
            if (magnitude < 0)
                magnitude = 0;
            denominator = denominator + magnitude;
            if (!finite_value(denominator))
                goto fallback;
            denominator = next_down(denominator);
            if (denominator < 0)
                denominator = 0;
            if (!finite_value(lower) || !finite_value(upper))
                goto fallback;
        }
        double l = absolute_value(lower), u = absolute_value(upper), numerator = l > u ? l : u;
        if (numerator > out->residual_inf_upper)
            out->residual_inf_upper = numerator;
        double bound = numerator == 0     ? 0
                       : denominator == 0 ? xc_bits_double(UINT64_C(0x7ff0000000000000))
                                          : numerator / denominator;
        if (!finite_value(bound))
            goto fallback;
        if (bound != 0)
            bound = next_up(bound);
        else if (numerator != 0)
            bound = xc_bits_double(1);
        if (!finite_value(bound) || bound > threshold)
            goto fallback;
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
