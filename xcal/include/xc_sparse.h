/* SPDX-License-Identifier: MIT */
#ifndef XC_SPARSE_H
#define XC_SPARSE_H
#include "xc_vector.h"

enum xc_preconditioner { XC_JACOBI = 0, XC_IC0 = 1 };
/* All sparse row products are accumulated exactly before one RNE rounding.
 * IC(0) requires strictly increasing columns and one diagonal per row.
 * Jacobi accepts arbitrary column order and rounds duplicate diagonal sums once. Input must
 * be symmetric positive definite; detected nonpositive pivots are rejected.
 * IC(0) is a standard zero-fill incomplete Cholesky preconditioner, not a new
 * factorization algorithm. A failed factorization is never silently shifted.
 * Supply 6*n doubles for Jacobi or 6*n+nnz for IC(0), without overlap
 * with matrix, b or x. No allocation.
 * Scalar CG updates, triangular solves and square roots use binary64 rounding.
 * Native XACC builds use the same custom instructions for the whole sparse
 * row, factorization inner products, and CG dot products.
 */
enum xc_status xc_sparse_pcg(const xc_csr_matrix *a, const double *b, double *x,
                             enum xc_preconditioner preconditioner, double abs_tol, double rel_tol,
                             size_t max_iterations, double *work, size_t work_count,
                             xc_solver_result *result);
/* Validate CSR shape/indices; support arbitrary row order for standalone SpMV.
 * x and y must not overlap. Empty rows produce +0. */
enum xc_status xc_spmv_exact(const xc_csr_matrix *a, const double *x, double *y);
#endif
