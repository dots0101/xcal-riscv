/* SPDX-License-Identifier: MIT */
#ifndef XC_VECTOR_H
#define XC_VECTOR_H
#include "xcalculus.h"
#include "xc_acc.h"

/* Row-major matrices; leading dimensions are measured in doubles. Outputs
 * must not overlap inputs. A dot is exact until its one final RNE rounding. */
enum xc_status xc_gemv(size_t rows, size_t cols, const double *a, size_t lda, const double *x,
                       double *y);
enum xc_status xc_gemm(size_t rows, size_t cols, size_t inner, const double *a, size_t lda,
                       const double *b, size_t ldb, double *c, size_t ldc);

/* A vector or matrix-valued expression is flattened to m outputs. These
 * callbacks use forward AD, not finite differences. Branches must follow
 * the value; derivatives at discontinuities are the caller's responsibility. */
typedef enum xc_status (*xc_ad_function)(const xc_dual *x, size_t n, xc_dual *y, size_t m,
                                         void *context);
enum xc_status xc_jvp(xc_ad_function f, void *context, const double *x, const double *direction,
                      size_t n, size_t m, double *value, double *jvp, xc_dual *work,
                      size_t work_count);
enum xc_status xc_jacobian(xc_ad_function f, void *context, const double *x, size_t n, size_t m,
                           double *value, double *jacobian, xc_dual *work, size_t work_count);
double xc_divergence(const double *jacobian, size_t n);
void xc_curl3(const double jacobian[9], double curl[3]);

typedef enum xc_status (*xc_vector_function)(double x, double *y, size_t m, void *context);
typedef struct {
    double a, b;
} xc_vector_interval;
/* Supply capacity interval records and (2*capacity+15)*m doubles. No malloc,
 * hidden dimension limit or global state. All component tolerances must pass.
 * Error estimates are heuristic GK estimates, not certified enclosures. */
typedef struct {
    xc_vector_interval *interval;
    double *data;
    size_t capacity, data_count;
} xc_vector_workspace;
typedef struct {
    size_t evaluations, intervals;
    enum xc_status status;
} xc_vector_result;
enum xc_status xc_integrate_vector(xc_vector_function f, void *context, size_t m, double a,
                                   double b, const double *abs_tol, double rel_tol,
                                   size_t max_evaluations, xc_vector_workspace *workspace,
                                   double *value, double *error, xc_vector_result *result);
/* ±infinity is specified using -1/0/+1 flags, as in xc_integrate_improper.
 * Both tails must converge separately for an ordinary whole-line integral. */
enum xc_status xc_integrate_vector_improper(xc_vector_function f, void *context, size_t m, double a,
                                            int a_infinite, double b, int b_infinite,
                                            const double *abs_tol, double rel_tol,
                                            size_t max_evaluations, xc_vector_workspace *workspace,
                                            double *value, double *error, xc_vector_result *result,
                                            double *tail_work, size_t tail_work_count);
/* Cauchy PV of regular(x) + sum_i residues[i*m+j]/(x-poles[i]). Supply a
 * stable regular part, not subtraction of nearly equal singular values.
 * No hidden pole detection. Nonzero even-order poles are not Cauchy PVs. */
enum xc_status xc_integrate_vector_pv(xc_vector_function regular, void *context, size_t m, double a,
                                      double b, const double *poles, const double *residues,
                                      size_t pole_count, const double *abs_tol, double rel_tol,
                                      size_t max_evaluations, xc_vector_workspace *workspace,
                                      double *value, double *error, xc_vector_result *result);

typedef struct {
    size_t n, nnz;
    const size_t *row, *column;
    const double *value;
} xc_csr_matrix;
typedef struct {
    size_t iterations;
    double residual;
    enum xc_status status;
} xc_solver_result;
/* Jacobi-preconditioned CG for symmetric positive-definite CSR matrices.
 * Uses the same exact-row core as xc_sparse_pcg with XC_JACOBI.
 * x is an initial guess and receives the solution. Supply 6*n doubles;
 * arrays must not overlap. True residual is checked at convergence and at
 * periodic restarts. A detected nonpositive curvature/diagonal is rejected. */
enum xc_status xc_pcg(const xc_csr_matrix *a, const double *b, double *x, double abs_tol,
                      double rel_tol, size_t max_iterations, double *work, size_t work_count,
                      xc_solver_result *result);

/* Endpoint-aware tanh-sinh for finite intervals. da and db retain distances
 * even when x rounds to an endpoint; use them for singular expressions.
 * Accuracy/convergence is estimated by successive meshes; no proof of
 * convergence or automatic detection of arbitrary singularities is claimed. */
typedef double (*xc_endpoint_function)(double x, double da, double db, void *context);
enum xc_status xc_integrate_tanh_sinh(xc_endpoint_function f, void *context, double a, double b,
                                      double abs_tol, double rel_tol, unsigned max_level,
                                      size_t max_evaluations, xc_integral_result *result);
#endif
