/* SPDX-License-Identifier: MIT */
#include "xc_verify_adaptive.h"
#include "xc_acc.h"
#include "xc_math.h"

int main(void) {
    /* Separate multiply/add loses the complete product residual here. */
    if (xc_fma(1 + 0x1p-27, 1 - 0x1p-27, -1) != -0x1p-54 ||
        xc_fma(0x1p-1022, 0.5, 0x1p-1074) != 0x0.8000000000001p-1022 ||
        xc_double_bits(xc_fma(-0x1p-1022, 0x1p-1022, 0)) != UINT64_C(0x8000000000000000))
        return 11;
    size_t row[] = {0, 1}, column[] = {0};
    double value[] = {1}, rhs[] = {1}, x[] = {1};
    xc_csr_matrix a = {1, 1, row, column, value};
    xc_solution_certificate out;
    unsigned used_exact;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-8, &out, &used_exact) != XC_OK || used_exact ||
        out.componentwise_backward_error_upper > 1e-8)
        return 1;
    /* The coarse factor-two denominator is inconclusive, but the same FMA
     * error allowance gives a tighter bound without exact accumulation. */
    rhs[0] = 1 + 1.5e-8;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-8, &out, &used_exact) != XC_OK || used_exact ||
        out.componentwise_backward_error_upper > 1e-8)
        return 10;
    rhs[0] = x[0] = 0;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-8, &out, &used_exact) != XC_OK || used_exact ||
        out.residual_inf_upper != 0 || out.componentwise_backward_error_upper != 0)
        return 2;
    /* A nonzero product that underflows is not an exact zero equation. */
    value[0] = xc_bits_double(1);
    x[0] = 0.5;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-8, &out, &used_exact) != XC_OK || !used_exact ||
        !(out.residual_inf_upper > 0) || !(out.componentwise_backward_error_upper >= 1))
        return 3;
    value[0] = 1 + 0x1p-52;
    x[0] = 1 - 0x1p-52;
    rhs[0] = 1;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-33, &out, &used_exact) != XC_OK || !used_exact ||
        out.residual_inf_upper < 0x1p-104 || !(out.componentwise_backward_error_upper > 1e-33))
        return 4;
    if (xc_verify_solution_adaptive(&a, rhs, x, 0, &out, &used_exact) != XC_BAD_ARGUMENT)
        return 5;
    value[0] = xc_bits_double(UINT64_C(0x7ff0000000000000));
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-8, &out, &used_exact) != XC_BAD_ARGUMENT)
        return 6;
    return 0;
}
