/* SPDX-License-Identifier: MIT */
#ifndef XC_VERIFY_H
#define XC_VERIFY_H
#include "xc_sparse.h"

/* These functions accept general finite square CSR matrices: symmetry,
 * definiteness, sorted columns and unique entries are not required.
 * Inputs and outputs must not overlap. All arrays remain caller owned.
 * Each row may contain at most UINT32_MAX-1 entries (one extra term for b).
 */
enum xc_status xc_residual_exact(const xc_csr_matrix *a, const double *b, const double *x,
                                 double *residual);

typedef struct {
    /* Bounds include cancellation and the final binary64 rounding. */
    double residual_inf_upper;
    double componentwise_backward_error_upper;
    size_t worst_row;
} xc_solution_certificate;

/* Bound max_i |b_i - sum_j a_ij*x_j|/(|b_i|+sum_j |a_ij*x_j|).
 * Numerators and denominators are exact sums of exact products, rounded in
 * opposite directions. Only the final quotient uses scalar division, then
 * one step toward +infinity. Requires ordinary IEEE binary64 round-to-nearest
 * arithmetic, no fast-math and no flush-to-zero. Subnormal/overflow cases
 * return conservative bounds, possibly infinity. 0/0 for an all-zero row
 * is defined as zero. A small backward error is NOT a forward-error bound.
 * This certifies the supplied binary64 A,b,x; it cannot certify measurement
 * error in the original data or whether the chosen physical model is valid.
 */
enum xc_status xc_verify_solution(const xc_csr_matrix *a, const double *b, const double *x,
                                  xc_solution_certificate *out);

typedef struct {
    size_t iterations;
    enum xc_status status;
    xc_solution_certificate certificate;
    size_t refinement_steps;
} xc_certified_result;

/* PCG for SPD matrices, followed by exact-residual iterative refinement.
 * Success means the componentwise backward-error bound <= tolerance.
 * Uses caller-owned workspace: 6*n doubles, plus nnz for IC(0), plus 2*n
 * when max_refinements is nonzero. Workspace need not be initialized.
 * No allocation; x supplies the initial guess and receives the solution.
 * The original solve checks this certificate after every iterate, so it can
 * accept a valid result even when a normwise residual target is unattainable.
 * max_iterations limits the total across the original and correction solves.
 * Up to max_refinements corrections solve A*delta=(exact b-A*x), with relative
 * tolerance 0.1, before x+=delta. This is standard iterative refinement, not
 * a new solver algorithm. A representational floor or exhausted limit returns
 * an explicit non-success status, never a falsely certified solution.
 */
enum xc_status xc_sparse_solve_certified(const xc_csr_matrix *a, const double *b, double *x,
                                         enum xc_preconditioner preconditioner, double tolerance,
                                         size_t max_iterations, size_t max_refinements,
                                         double *work, size_t work_count,
                                         xc_certified_result *result);
#endif
