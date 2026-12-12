/* SPDX-License-Identifier: MIT
 * Exercise public failure contracts that a successful solve alone cannot test.
 */
#include "xc_verify.h"
#include <assert.h>
#include <stdio.h>
static void shared_jacobi_core(void) {
    enum { N = 33, NNZ = N * (N + 1) };
    size_t row[N + 1], column[NNZ], at = 0;
    double value[NNZ], b[N], x[N] = {0}, other[N] = {0}, work[6 * N + NNZ];
    /* Dense SPD matrix: diagonal 40, off-diagonal 1. Reverse column order
     * and split diagonals into duplicate entries, as Jacobi permits. Each
     * row exceeds the old 32-product intermediate-rounding boundary. */
    for (size_t i = 0; i < N; ++i) {
        row[i] = at;
        b[i] = 40 + N - 1;
        for (size_t j = N; j-- > 0;) {
            column[at] = j;
            value[at++] = i == j ? 20 : 1;
            if (i == j) {
                column[at] = j;
                value[at++] = 20;
            }
        }
    }
    row[N] = at;
    xc_csr_matrix matrix = {N, NNZ, row, column, value};
    xc_solver_result legacy, current;
    assert(xc_pcg(&matrix, b, x, 1e-12, 1e-12, 4, work, 6 * N, &legacy) == XC_OK);
    assert(xc_sparse_pcg(&matrix, b, other, XC_JACOBI, 1e-12, 1e-12, 4, work, 6 * N, &current) ==
           XC_OK);
    assert(legacy.iterations == current.iterations);
    for (size_t i = 0; i < N; ++i)
        assert(x[i] == other[i] && xc_fabs(x[i] - 1) < 1e-12);
    /* The public certified Jacobi API needs no IC(0) factors or correction
     * vectors when refinement is disabled. Poison the workspace to expose
     * any dependence on caller zero-initialization. */
    for (size_t i = 0; i < 6 * N; ++i)
        work[i] = xc_bits_double(UINT64_C(0x7ff8000000000000));
    for (size_t i = 0; i < N; ++i)
        other[i] = 0;
    xc_certified_result certified;
    assert(xc_sparse_solve_certified(&matrix, b, other, XC_JACOBI, 1e-12, 4, 0, work, 6 * N - 1,
                                     &certified) == XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&matrix, b, other, XC_JACOBI, 1e-12, 4, 0, work, 6 * N,
                                     &certified) == XC_OK);
    for (size_t i = 0; i < N; ++i)
        assert(xc_fabs(other[i] - 1) < 1e-12);
    assert(xc_sparse_pcg(&matrix, b, other, XC_IC0, 1e-12, 1e-12, 4, work, 6 * N + NNZ, &current) ==
           XC_BAD_ARGUMENT);
}
static void attainable_certificate(void) {
    enum { N = 127, NNZ = 3 * N - 2 };
    size_t row[N + 1], column[NNZ], at = 0;
    double value[NNZ], b[N], x[N] = {0}, work[8 * N + NNZ];
    for (size_t i = 0; i < N; ++i) {
        row[i] = at;
        if (i) {
            column[at] = i - 1;
            value[at++] = -1;
        }
        column[at] = i;
        value[at++] = 2;
        if (i + 1 < N) {
            column[at] = i + 1;
            value[at++] = -1;
        }
        double j = (double)i + 1;
        b[i] = (12 * j * j + 1) * 0x1p-28 / 12;
    }
    row[N] = at;
    xc_csr_matrix matrix = {N, NNZ, row, column, value};
    xc_certified_result result;
    /* The previous implementation exhausted 508 iterations because it tried
     * to meet ||r||/||b|| before checking its promised backward error. */
    assert(xc_sparse_solve_certified(&matrix, b, x, XC_IC0, 1e-14, 8, 3, work, 8 * N + NNZ,
                                     &result) == XC_OK);
    assert(result.iterations <= 3);
    assert(result.certificate.componentwise_backward_error_upper <= 1e-14);
    assert(xc_sparse_solve_certified(&matrix, b, x, XC_IC0, 1e-14, 8, 3, work, 8 * N + NNZ,
                                     &result) == XC_OK);
    assert(result.iterations == 0);
}
static void late_row_failure(void) {
    size_t row[] = {0, 1, 2, 3}, column[] = {0, 1, 2};
    double value[] = {1, 1, 1}, b[] = {0, 1, 2}, x[] = {0, 1, 0}, work[18];
    xc_csr_matrix a = {3, 3, row, column, value};
    xc_certified_result result;
    /* Two rows already satisfy the equation. The final row must prevent
     * acceptance of the initial guess, and all rows must pass on return. */
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-12, 1, 0, work, 18, &result) == XC_OK);
    assert(result.iterations == 1 && x[0] == 0 && x[1] == 1 && x[2] == 2);
    xc_solution_certificate complete;
    assert(xc_verify_solution(&a, b, x, &complete) == XC_OK);
    assert(result.certificate.residual_inf_upper == complete.residual_inf_upper);
    assert(result.certificate.componentwise_backward_error_upper ==
           complete.componentwise_backward_error_upper);
    assert(result.certificate.worst_row == complete.worst_row);
}
int main(void) {
    shared_jacobi_core();
    attainable_certificate();
    late_row_failure();
    size_t row[] = {0, 1}, column[] = {0};
    double value[] = {0x1.0000000000001p0};
    double b[] = {1}, x[] = {0x1.ffffffffffffep-1}, work[9];
    xc_csr_matrix a = {1, 1, row, column, value};
    xc_certified_result result;
    /* Ordinary b-round(A*x) is zero. No binary64 correction can represent
     * the much smaller error; a certificate must prevent false success. */
    assert(1 - value[0] * x[0] == 0);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-33, 20, 0, work, 9, &result) ==
           XC_CAPACITY);
    assert(result.certificate.residual_inf_upper == 0x1p-104);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-33, 20, 4, work, 9, &result) ==
           XC_PRECISION);
    assert(result.refinement_steps == 1);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-8, 20, 4, work, 7, &result) ==
           XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 0, 20, 4, work, 9, &result) ==
           XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-8, 0, 4, work, 9, &result) ==
           XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(0, b, x, XC_JACOBI, 1e-8, 20, 4, work, 9, &result) ==
           XC_BAD_ARGUMENT);
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-8, 20, 4, work, 9, 0) ==
           XC_BAD_ARGUMENT);
    value[0] = -1;
    x[0] = 0;
    assert(xc_sparse_solve_certified(&a, b, x, XC_JACOBI, 1e-8, 20, 4, work, 9, &result) ==
           XC_DOMAIN);
    puts("CERTIFIED_SOLVER_FAILURE_CONTRACTS_PASS");
    return 0;
}
