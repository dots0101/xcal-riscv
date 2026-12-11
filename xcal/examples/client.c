/* SPDX-License-Identifier: MIT
 * A complete library client: solve and certify two coupled equations.
 */
#include <xc_verify.h>
#include <xc_verify_adaptive.h>
#include <stdio.h>
int main(void) {
    const size_t row[] = {0, 2, 4}, column[] = {0, 1, 0, 1};
    const double value[] = {2, -1, -1, 2}, rhs[] = {1, 0};
    const xc_csr_matrix a = {2, 4, row, column, value};
    double x[2] = {0, 0}, work[20];
    xc_certified_result result;
    enum xc_status status =
        xc_sparse_solve_certified(&a, rhs, x, XC_IC0, 1e-12, 100, 4, work, 20, &result);
    if (status != XC_OK)
        return 1;
    xc_solution_certificate fast;
    unsigned used_exact;
    if (xc_verify_solution_adaptive(&a, rhs, x, 1e-12, &fast, &used_exact) != XC_OK ||
        fast.componentwise_backward_error_upper > 1e-12 || used_exact)
        return 2;
    printf("x = [%.17g, %.17g], backward-error upper bound = %.17g\n", x[0], x[1],
           result.certificate.componentwise_backward_error_upper);
    return !(x[0] > .66 && x[0] < .67 && x[1] > .33 && x[1] < .34);
}
